"""Offline unit tests — a fake session returns canned envelopes, no network."""
import pytest

from zip_codes_api import (
    ZipCodesClient,
    AuthenticationError,
    RateLimitError,
    NotFoundError,
    ValidationError,
)
from zip_codes_api.client import _csv, _flatten_acs


class FakeResponse:
    def __init__(self, status_code, body, headers=None):
        self.status_code = status_code
        self._body = body
        self.headers = headers or {}

    def json(self):
        return self._body


class FakeSession:
    """Records requests and replays a queue of canned responses."""

    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    def request(self, method, url, params=None, json=None, headers=None, timeout=None):
        self.calls.append({"method": method, "url": url, "params": params,
                           "json": json, "headers": headers})
        return self._responses.pop(0)


def make_client(responses):
    return ZipCodesClient("zc_test_key", session=FakeSession(responses), max_retries=2)


def test_csv_normalization():
    assert _csv(None) is None
    assert _csv("a,b") == "a,b"
    assert _csv(["a", "b", "c"]) == "a,b,c"


def test_zip_returns_first_result_and_sets_meta():
    body = {"success": True, "results": [{"code": "90210", "city": "Beverly Hills"}],
            "meta": {"credits": {"used": 1}, "request_id": "RID"}}
    c = make_client([FakeResponse(200, body)])
    rec = c.zip("90210", include=["acs_demographic", "timezone"])
    assert rec["city"] == "Beverly Hills"
    assert c.last_meta["credits"]["used"] == 1
    # include list was joined to CSV
    assert c._session.calls[0]["params"]["include"] == "acs_demographic,timezone"
    # None params dropped
    assert "min" not in c._session.calls[0]["params"]


def test_raw_returns_full_envelope():
    body = {"success": True, "results": [{"code": "90210"}], "meta": {"credits": {"used": 2}}}
    c = make_client([FakeResponse(200, body)])
    out = c.zip("90210", raw=True)
    assert out["meta"]["credits"]["used"] == 2


def test_validation_error_raised():
    body = {"success": False, "error": {"code": "VALIDATION_MISSING_PARAM", "message": "Missing required parameter: code"},
            "meta": {"request_id": "RID"}}
    c = make_client([FakeResponse(400, body)])
    with pytest.raises(ValidationError) as ei:
        c.zip("")
    assert ei.value.code == "VALIDATION_MISSING_PARAM"
    assert ei.value.status == 400
    assert ei.value.request_id == "RID"


def test_auth_error_raised():
    body = {"success": False, "error": {"code": "AUTH_MISSING_KEY", "message": "key required"}}
    c = make_client([FakeResponse(401, body)])
    with pytest.raises(AuthenticationError):
        c.zip("90210")


def test_not_found_raised():
    body = {"success": False, "error": {"code": "NOT_FOUND", "message": "no match"}}
    c = make_client([FakeResponse(404, body)])
    with pytest.raises(NotFoundError):
        c.zip("00000")


def test_rate_limit_retries_then_succeeds():
    rl = FakeResponse(429, {"success": False, "error": {"code": "RATE_LIMIT_MINUTE", "message": "slow down"}},
                      headers={"Retry-After": "0"})
    ok = FakeResponse(200, {"success": True, "results": [{"code": "90210"}], "meta": {}})
    c = make_client([rl, ok])
    rec = c.zip("90210")
    assert rec["code"] == "90210"
    assert len(c._session.calls) == 2


def test_rate_limit_exhausted_raises_with_retry_after():
    responses = [FakeResponse(429, {"success": False, "error": {"code": "RATE_LIMIT_MINUTE", "message": "x"}},
                              headers={"Retry-After": "0"}) for _ in range(3)]
    c = make_client(responses)
    with pytest.raises(RateLimitError) as ei:
        c.zip("90210")
    assert ei.value.retry_after == 0


def test_batch_payload_shape():
    body = {"success": True, "results": [{"code": "90210"}, {"code": "10001"}], "meta": {}}
    c = make_client([FakeResponse(200, body)])
    out = c.zip_batch(["90210", "10001"], include="timezone")
    assert len(out) == 2
    sent = c._session.calls[0]["json"]
    assert sent["items"] == [{"code": "90210"}, {"code": "10001"}]
    assert sent["include"] == "timezone"


def test_distance_maps_from_to():
    body = {"success": True, "results": [{"distance": {"miles": 2451}}], "meta": {}}
    c = make_client([FakeResponse(200, body)])
    rec = c.distance("90210", "10001")
    assert c._session.calls[0]["params"] == {"from": "90210", "to": "10001"}
    assert rec["distance"]["miles"] == 2451


def test_flatten_acs():
    block = {
        "sex_and_age": {
            "total_population": {"est": 21719, "moe": 100},
            "median_age": {"est": 45.7, "moe": 1.1},
        },
        "race": {"total_population": {"est": 21719}},
    }
    flat = _flatten_acs(block)
    assert flat["sex_and_age.median_age"] == 45.7
    assert flat["sex_and_age.total_population"] == 21719
    assert flat["race.total_population"] == 21719


def test_acs_timeseries_builds_dataframe():
    pd = pytest.importorskip("pandas")
    body = {"success": True, "meta": {}, "results": [{
        "acs": {
            "2011": {"year": 2011, "demographic": {"sex_and_age": {"median_age": {"est": 45.7}}}},
            "current": {"year": 2024, "demographic": {"sex_and_age": {"median_age": {"est": 51.9}}}},
        }
    }]}
    c = make_client([FakeResponse(200, body)])
    df = c.acs_timeseries("90210", profile="demographic", years=[2011, 2024])
    assert list(df.index) == [2011, 2024]
    assert df.loc[2024, "sex_and_age.median_age"] == 51.9
