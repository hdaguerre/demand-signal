"""TimeGPT calls. The only module that talks to Nixtla."""
import pandas as pd
from nixtla import NixtlaClient


class Forecaster:
    def __init__(self, api_key: str):
        self._client = NixtlaClient(api_key=api_key)

    def forecast(self, history: pd.DataFrame, horizon: int) -> pd.DataFrame:
        """One row per library and future day: unique_id, ds, TimeGPT."""
        return self._client.forecast(df=history, h=horizon, freq="D")

    def backtest(self, history: pd.DataFrame, horizon: int, windows: int) -> pd.DataFrame:
        """Forecasts of the last `windows` past `horizon`-day stretches, next to what happened: unique_id, ds, cutoff, y, TimeGPT."""
        return self._client.cross_validation(df=history, h=horizon, n_windows=windows, freq="D")

    def anomalies(self, history: pd.DataFrame, level: int, days: int) -> pd.DataFrame:
        """The last `days` rows per library with the model's band and an `anomaly` flag at `level` percent.

        Online detection: each day is judged against a forecast made from the days before it.
        """
        return self._client.detect_anomalies_online(
            df=history, freq="D", h=days, detection_size=days, level=level
        )
