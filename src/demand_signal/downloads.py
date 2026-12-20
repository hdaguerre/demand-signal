"""Daily PyPI download counts per package, from the public pypistats API."""
import re

import pandas as pd
import requests

API = "https://pypistats.org/api/packages/{package}/overall"
PACKAGE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def parse(package: str, payload: dict) -> pd.DataFrame:
    rows = payload.get("data")
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"{package}: no download rows in the response")
    frame = pd.DataFrame(rows)
    frame = frame[frame["category"] == "without_mirrors"]
    series = pd.DataFrame(
        {
            "unique_id": package,
            "ds": pd.to_datetime(frame["date"]),
            "y": pd.to_numeric(frame["downloads"]),
        }
    ).sort_values("ds", ignore_index=True)
    expected = pd.date_range(series["ds"].min(), series["ds"].max(), freq="D")
    if len(series) != len(expected):
        raise ValueError(f"{package}: the daily series has gaps; refusing to fill them")
    return series


def fetch(package: str, session: requests.Session | None = None) -> pd.DataFrame:
    if not PACKAGE_NAME.match(package):
        raise ValueError(f"not a PyPI package name: {package!r}")
    http = session or requests
    response = http.get(API.format(package=package), params={"mirrors": "false"}, timeout=30)
    response.raise_for_status()
    return parse(package, response.json())


def fetch_all(packages: list[str]) -> pd.DataFrame:
    with requests.Session() as session:
        return pd.concat([fetch(p, session) for p in packages], ignore_index=True)
