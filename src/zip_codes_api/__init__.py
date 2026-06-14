"""zip-codes-api — Python client for the ZIP Codes API.

US ZIP and Canadian postal data with 14 years of US Census ACS demographics,
radius search (centroid + spatial coverage-weighting), address validation,
distance, and autocomplete.

    from zip_codes_api import ZipCodesClient

    client = ZipCodesClient("zc_live_...")
    bh = client.zip("90210", include=["acs_demographic", "timezone"])
    print(bh["city"], bh["acs"]["current"]["demographic"]["sex_and_age"]["median_age"])

Docs: https://www.zip-codes.com/api/docs
"""
from ._version import __version__
from .client import ZipCodesClient
from .errors import (
    APIError,
    AuthenticationError,
    InsufficientCreditsError,
    NotFoundError,
    RateLimitError,
    ValidationError,
    ZipCodesError,
)

__all__ = [
    "__version__",
    "ZipCodesClient",
    "ZipCodesError",
    "AuthenticationError",
    "InsufficientCreditsError",
    "ValidationError",
    "NotFoundError",
    "RateLimitError",
    "APIError",
]
