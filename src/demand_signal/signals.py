"""Turns model output into the two things a person acts on. No network here."""
from dataclasses import dataclass
from datetime import date

import pandas as pd

# A band that flags most days is broken, not informative: refuse it rather than write a task per day.
MAX_FLAGGED_SHARE = 0.8


@dataclass(frozen=True)
class Anomaly:
    library: str
    day: date
    kind: str  # "spike" or "drop"
    actual: int
    low: int
    high: int


@dataclass(frozen=True)
class Outlook:
    library: str
    horizon: int
    trailing: int  # downloads in the last `horizon` days
    forecast: int  # point forecast for the next `horizon` days
    backtest_error_pct: float | None = None  # average miss on past `horizon`-day totals

    @property
    def change_pct(self) -> float:
        return (self.forecast - self.trailing) / self.trailing * 100


def _band_columns(frame: pd.DataFrame) -> tuple[str, str]:
    low = [c for c in frame.columns if "-lo-" in c]
    high = [c for c in frame.columns if "-hi-" in c]
    if len(low) != 1 or len(high) != 1:
        raise ValueError(f"expected one low and one high band column, got {list(frame.columns)}")
    return low[0], high[0]


def recent_anomalies(flagged: pd.DataFrame, lookback_days: int) -> list[Anomaly]:
    low, high = _band_columns(flagged)
    cutoff = flagged["ds"].max() - pd.Timedelta(days=lookback_days - 1)
    window = flagged[flagged["ds"] >= cutoff]
    share = window["anomaly"].astype(bool).mean()
    if share > MAX_FLAGGED_SHARE:
        raise ValueError(
            f"{share:.0%} of days in the window are flagged; the model's band is not tracking the series"
        )
    rows = window[window["anomaly"].astype(bool)]
    return [
        Anomaly(
            library=r["unique_id"],
            day=r["ds"].date(),
            kind="spike" if r["y"] > r[high] else "drop",
            actual=int(r["y"]),
            low=int(r[low]),
            high=int(r[high]),
        )
        for _, r in rows.sort_values(["unique_id", "ds"]).iterrows()
    ]


def backtest_errors(cv: pd.DataFrame) -> dict[str, float]:
    """Per library: how far the forecast's window total was from the real total, in percent, averaged over windows."""
    totals = cv.groupby(["unique_id", "cutoff"])[["y", "TimeGPT"]].sum()
    miss = (totals["TimeGPT"] - totals["y"]).abs() / totals["y"] * 100
    return miss.groupby("unique_id").mean().to_dict()


def outlooks(
    history: pd.DataFrame, forecast: pd.DataFrame, horizon: int, errors: dict[str, float] | None = None
) -> list[Outlook]:
    errors = errors or {}
    result = []
    for library, future in forecast.groupby("unique_id"):
        past = history[history["unique_id"] == library].sort_values("ds")
        result.append(
            Outlook(
                library=library,
                horizon=horizon,
                trailing=int(past["y"].tail(horizon).sum()),
                forecast=int(future["TimeGPT"].sum()),
                backtest_error_pct=errors.get(library),
            )
        )
    return result
