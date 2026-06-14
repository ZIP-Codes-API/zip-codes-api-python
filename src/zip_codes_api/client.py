"""Synchronous client for the ZIP Codes API (https://www.zip-codes.com/api/)."""
from __future__ import annotations

import time
from typing import Any, Dict, Iterable, List, Optional, Sequence, Union

import requests

from ._version import __version__
from .errors import APIError, error_from_response

DEFAULT_BASE_URL = "https://api.zip-codes.com"
_RETRY_STATUS = {429, 500, 502, 503, 504}
_INCLUDE = Union[str, Sequence[str], None]


def _csv(include: _INCLUDE) -> Optional[str]:
    """Normalize an include argument (list or string) to a comma-separated string."""
    if include is None:
        return None
    if isinstance(include, str):
        return include
    return ",".join(str(x) for x in include)


def _clean(params: Dict[str, Any]) -> Dict[str, Any]:
    """Drop keys whose value is None."""
    return {k: v for k, v in params.items() if v is not None}


class ZipCodesClient:
    """Client for the ZIP Codes API.

    Args:
        api_key: Your API key (``zc_live_...`` or the public demo key
            ``zc_test_DEMOAPIKEY000000000000`` for demo codes only).
        base_url: API host. Defaults to ``https://api.zip-codes.com``.
        timeout: Per-request timeout in seconds.
        max_retries: Retries on 429 / 5xx (honors ``Retry-After``).
        session: Optional pre-configured ``requests.Session``.

    Single-target methods (``zip``, ``quick_zip``, ``radius``, ``distance``,
    ``address``, ``suggest``) return the first result object. Batch methods
    return the list of per-item results. Pass ``raw=True`` to get the full
    response envelope (including ``meta.credits``). ``client.last_meta`` always
    holds the most recent response's ``meta``.
    """

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 30.0,
        max_retries: int = 2,
        session: Optional[requests.Session] = None,
        user_agent: Optional[str] = None,
    ) -> None:
        if not api_key:
            raise ValueError("api_key is required")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries
        self._session = session or requests.Session()
        self._user_agent = user_agent or f"zip-codes-api-python/{__version__}"
        self.last_meta: Optional[Dict[str, Any]] = None

    # ------------------------------------------------------------------ #
    # transport
    # ------------------------------------------------------------------ #
    def _request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        json_body: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        url = self.base_url + path
        headers = {
            "X-Api-Key": self.api_key,
            "User-Agent": self._user_agent,
            "Accept": "application/json",
        }
        attempt = 0
        while True:
            try:
                resp = self._session.request(
                    method, url, params=params, json=json_body,
                    headers=headers, timeout=self.timeout,
                )
            except requests.RequestException as exc:
                if attempt < self.max_retries:
                    time.sleep(self._backoff(attempt))
                    attempt += 1
                    continue
                raise APIError(f"request failed: {exc}", retryable=True) from exc

            try:
                body = resp.json()
            except ValueError:
                body = {}

            ok = resp.status_code < 400 and isinstance(body, dict) and body.get("success", True)
            if ok:
                self.last_meta = body.get("meta")
                return body

            if resp.status_code in _RETRY_STATUS and attempt < self.max_retries:
                time.sleep(self._retry_sleep(resp, attempt))
                attempt += 1
                continue

            raise error_from_response(
                resp.status_code, body if isinstance(body, dict) else {}, resp.headers
            )

    def _backoff(self, attempt: int) -> float:
        return min(0.5 * (2 ** attempt), 8.0)

    def _retry_sleep(self, resp: requests.Response, attempt: int) -> float:
        if resp.status_code == 429:
            ra = resp.headers.get("Retry-After")
            if ra:
                try:
                    return min(float(ra), 30.0)
                except ValueError:
                    pass
        return self._backoff(attempt)

    @staticmethod
    def _one(body: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        results = body.get("results") or []
        return results[0] if results else None

    @staticmethod
    def _results(body: Dict[str, Any]) -> List[Dict[str, Any]]:
        return body.get("results") or []

    # ------------------------------------------------------------------ #
    # single-target endpoints
    # ------------------------------------------------------------------ #
    def zip(self, code: str, *, include: _INCLUDE = None, raw: bool = False):
        """Full ZIP/postal lookup with optional enrichments (ACS, districts, timezone...)."""
        body = self._request("GET", "/v2/zip", params=_clean({"code": code, "include": _csv(include)}))
        return body if raw else self._one(body)

    def quick_zip(self, code: str, *, include: _INCLUDE = None, raw: bool = False):
        """Lightweight lookup: city, state, county, coordinates, type."""
        body = self._request("GET", "/v2/quick-zip", params=_clean({"code": code, "include": _csv(include)}))
        return body if raw else self._one(body)

    def radius(
        self,
        code: str,
        *,
        max_radius: Union[int, float, str, None] = None,
        min_radius: Union[int, float, None] = None,
        mode: Optional[str] = None,
        include: _INCLUDE = None,
        limit: Optional[int] = None,
        raw: bool = False,
    ):
        """Postal codes within a radius. ``mode='spatial'`` weights ACS aggregates by
        each ZIP's ``pct_inside``; ``max_radius`` accepts miles or ``'auto'`` / ``'auto-commute'``.
        The result object carries ``matches`` and (for ACS) coverage-weighted aggregates in ``stats``."""
        params = _clean({
            "code": code, "max": max_radius, "min": min_radius,
            "mode": mode, "include": _csv(include), "limit": limit,
        })
        body = self._request("GET", "/v2/radius", params=params)
        return body if raw else self._one(body)

    def distance(self, from_code: str, to_code: str, *, raw: bool = False):
        """Great-circle distance between two ZIP/ZIP+4/FSA/postal codes or ``lat,lon`` points."""
        body = self._request("GET", "/v2/distance", params={"from": from_code, "to": to_code})
        return body if raw else self._one(body)

    def address(self, address: str, *, include: _INCLUDE = None, raw: bool = False):
        """US address validation and standardization with ZIP+4. The result object's
        ``matches`` holds candidate standardizations (multiple if ambiguous)."""
        body = self._request("GET", "/v2/address", params=_clean({"address": address, "include": _csv(include)}))
        return body if raw else self._one(body)

    def suggest(
        self,
        q: str,
        *,
        limit: Optional[int] = None,
        include: _INCLUDE = None,
        state: Optional[str] = None,
        country: Optional[str] = None,
        proximity: Optional[str] = None,
        raw: bool = False,
    ):
        """Typo-tolerant autocomplete. The result object's ``matches`` holds suggestions."""
        params = _clean({
            "q": q, "limit": limit, "include": _csv(include),
            "state": state, "country": country, "proximity": proximity,
        })
        body = self._request("GET", "/v2/suggest", params=params)
        return body if raw else self._one(body)

    # ------------------------------------------------------------------ #
    # batch endpoints (require a paid subscription key)
    # ------------------------------------------------------------------ #
    def _batch(self, path: str, items: Iterable[Any], include: _INCLUDE, raw: bool):
        norm = [{"code": it} if isinstance(it, str) else it for it in items]
        payload: Dict[str, Any] = {"items": norm}
        csv = _csv(include)
        if csv:
            payload["include"] = csv
        body = self._request("POST", path, json_body=payload)
        return body if raw else self._results(body)

    def zip_batch(self, items: Iterable[Any], *, include: _INCLUDE = None, raw: bool = False):
        """Batch ZIP lookups (up to 100). Items are codes or dicts. Paid key required."""
        return self._batch("/v2/zip/batch", items, include, raw)

    def quick_zip_batch(self, items: Iterable[Any], *, include: _INCLUDE = None, raw: bool = False):
        """Batch quick lookups (up to 100). Paid key required."""
        return self._batch("/v2/quick-zip/batch", items, include, raw)

    def radius_batch(self, items: Iterable[Any], *, include: _INCLUDE = None, raw: bool = False):
        """Batch radius searches (centroid mode, up to 100). Paid key required."""
        return self._batch("/v2/radius/batch", items, include, raw)

    def distance_batch(self, items: Iterable[Any], *, raw: bool = False):
        """Batch distance pairs (up to 100). Items are ``{"from": ..., "to": ...}`` dicts. Paid key required."""
        return self._batch("/v2/distance/batch", items, None, raw)

    # ------------------------------------------------------------------ #
    # pandas conveniences (optional dependency)
    # ------------------------------------------------------------------ #
    def acs_timeseries(
        self,
        code: str,
        *,
        profile: str = "demographic",
        years: Optional[Iterable[int]] = None,
    ):
        """Return a tidy ``pandas.DataFrame`` indexed by year for one ZIP, with one
        column per ACS leaf field (e.g. ``sex_and_age.median_age``). One API call.

        ``profile`` is one of ``demographic`` (DP05), ``social`` (DP02),
        ``economic`` (DP03), ``housing`` (DP04). Requires ``pip install zip-codes-api[pandas]``.
        """
        pd = _require_pandas()
        year_list = list(years) if years is not None else list(range(2011, 2025))
        include = [f"acs_{profile}_{y}" for y in year_list]
        record = self.zip(code, include=include) or {}
        acs = record.get("acs") or {}
        rows: Dict[int, Dict[str, Any]] = {}
        for entry in acs.values():
            if not isinstance(entry, dict):
                continue
            yr = entry.get("year")
            block = entry.get(profile)
            if yr is None or not isinstance(block, dict):
                continue
            rows[yr] = _flatten_acs(block)
        df = pd.DataFrame.from_dict(rows, orient="index").sort_index()
        df.index.name = "year"
        return df

    def radius_dataframe(self, code: str, **kwargs: Any):
        """Run a radius search and return the matches as a ``pandas.DataFrame``.

        Accepts the same keyword arguments as :meth:`radius`. Requires the
        ``[pandas]`` extra.
        """
        pd = _require_pandas()
        kwargs.pop("raw", None)
        record = self.radius(code, **kwargs) or {}
        return pd.DataFrame(record.get("matches") or [])


def _flatten_acs(block: Dict[str, Any], prefix: str = "") -> Dict[str, Any]:
    """Flatten a nested ACS profile block to ``{dotted.key: est}`` for leaf fields."""
    out: Dict[str, Any] = {}
    for key, value in block.items():
        dotted = f"{prefix}{key}"
        if isinstance(value, dict) and "est" in value:
            out[dotted] = value.get("est")
        elif isinstance(value, dict):
            out.update(_flatten_acs(value, dotted + "."))
    return out


def _require_pandas():
    try:
        import pandas as pd  # noqa: WPS433 (runtime optional import)
    except ImportError as exc:  # pragma: no cover
        raise ImportError(
            "pandas is required for this helper. Install it with: "
            "pip install 'zip-codes-api[pandas]'"
        ) from exc
    return pd
