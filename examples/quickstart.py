"""Quickstart — runs against the public demo key (demo ZIPs only, no signup).

    pip install 'zip-codes-api[pandas]'
    python examples/quickstart.py
"""
from zip_codes_api import ZipCodesClient

# Public demo key: works for demo ZIPs (90210, 10001, ...). For any ZIP,
# get a free key at https://www.zip-codes.com/api/signup
client = ZipCodesClient("zc_test_DEMOAPIKEY000000000000")

# 1. A single ZIP with demographics
bh = client.zip("90210", include=["acs_demographic", "timezone"])
print(bh["city"], bh["state"],
      "| median age:", bh["acs"]["current"]["demographic"]["sex_and_age"]["median_age"]["est"])
print("credits used:", client.last_meta["credits"]["used"])

# 2. 14-year demographic series as a DataFrame (needs the [pandas] extra)
df = client.acs_timeseries("90210", profile="demographic", years=range(2011, 2025))
print(df[["sex_and_age.total_population", "sex_and_age.median_age"]])

# 3. Coverage-weighted radius aggregate (spatial mode)
r = client.radius("90210", max_radius=10, mode="spatial", include="acs_demographic")
pop = r["stats"]["acs"]["current"]["demographic"]["sex_and_age"]["total_population"]["est"]
print(f"Population within 10 mi of 90210 (coverage-weighted): {pop:,}")
