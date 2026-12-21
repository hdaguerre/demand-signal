import argparse
import os
import sys

from dotenv import load_dotenv

from . import downloads, hubspot, signals
from .forecast import Forecaster

LIBRARIES = ["statsforecast", "mlforecast", "neuralforecast", "hierarchicalforecast"]
MAX_TASKS = 50


def main() -> int:
    parser = argparse.ArgumentParser(prog="demand_signal")
    parser.add_argument("--libraries", nargs="+", default=LIBRARIES)
    parser.add_argument("--horizon", type=int, default=14, help="days to forecast")
    parser.add_argument("--lookback", type=int, default=7, help="report anomalies from the last N days")
    parser.add_argument("--windows", type=int, default=4, help="past windows to backtest the outlook on")
    parser.add_argument("--level", type=int, default=99, help="anomaly band, percent")
    parser.add_argument("--dry-run", action="store_true", help="print the tasks, write nothing")
    args = parser.parse_args()

    load_dotenv()
    nixtla_key = os.environ.get("NIXTLA_API_KEY")
    hubspot_token = os.environ.get("HUBSPOT_TOKEN")
    if not nixtla_key:
        sys.exit("NIXTLA_API_KEY is not set (see .env.example)")
    if not args.dry_run and not hubspot_token:
        sys.exit("HUBSPOT_TOKEN is not set; use --dry-run to skip HubSpot")

    history = downloads.fetch_all(args.libraries)
    model = Forecaster(nixtla_key)
    as_of = history["ds"].max().date().isoformat()

    errors = signals.backtest_errors(model.backtest(history, args.horizon, args.windows))
    tasks = [
        hubspot.outlook_task(o, as_of)
        for o in signals.outlooks(history, model.forecast(history, args.horizon), args.horizon, errors)
    ] + [
        hubspot.anomaly_task(a)
        for a in signals.recent_anomalies(model.anomalies(history, args.level, args.lookback), args.lookback)
    ]
    if len(tasks) > MAX_TASKS:
        sys.exit(f"{len(tasks)} tasks is more than {MAX_TASKS}; narrow --lookback or --libraries")

    for task in tasks:
        print(task["properties"]["hs_task_subject"])
        print("  " + task["properties"]["hs_task_body"])
    if args.dry_run:
        print(f"dry run: {len(tasks)} tasks, nothing written")
    else:
        owner = os.environ.get("HUBSPOT_OWNER_ID") or None
        print(f"{hubspot.HubSpot(hubspot_token, owner_id=owner).write(tasks)} new tasks in HubSpot, of {len(tasks)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
