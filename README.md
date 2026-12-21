# demand-signal

A small proof of concept built for my application to Nixtla's GTM Engineer role.

It treats daily PyPI downloads of Nixtla's open-source libraries (StatsForecast, MLForecast, NeuralForecast,
HierarchicalForecast) as a demand signal, runs them through TimeGPT, and turns the output into HubSpot tasks a
GTM team can act on:

- **Outlook:** the next 14 days of downloads per library against the last 14, with how far TimeGPT missed the
  14-day total in a backtest over the last 4 windows. A change smaller than that miss is called flat.
- **Anomalies:** days in the last week that fell outside TimeGPT's 99% band, as a spike or a drop, with a prompt to
  check what shipped or was published that day.

The outlook tasks from a live run on data to 2026-12-20, due two working days out, assigned and prioritised (no day
broke the 99% band that week, so no anomaly tasks):

![Four outlook tasks in HubSpot](docs/hubspot-tasks.png)

A task body reads: *Last 14 days: 94,209 downloads. TimeGPT point forecast for the next 14: 102,156 (+8%). In
backtests it missed the 14-day total by 23% on average, so treat it as flat.*

## What it is not

Downloads are not accounts, and a forecast of downloads is not a pipeline forecast. CI runs and mirrors inflate the
counts (mirrors are excluded). This shows the plumbing: a public data source, the Nixtla API and HubSpot, wired end
to end, tested, and safe to rerun. The backtest says how far to trust each outlook; it is a check, not a tuned
model.

## Run it

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env          # add NIXTLA_API_KEY, and HUBSPOT_TOKEN for a real write
PYTHONPATH=src .venv/bin/python -m demand_signal --dry-run      # print the tasks, write nothing
PYTHONPATH=src .venv/bin/python -m demand_signal                 # create them in HubSpot
.venv/bin/python -m pytest -q
```

`HUBSPOT_TOKEN` is a HubSpot service key (or a legacy private app token) with the `crm.objects.contacts.read` and
`crm.objects.contacts.write` scopes, which also cover tasks (the free CRM is enough). Set `HUBSPOT_OWNER_ID` to
assign the tasks to someone. To look the number up, add `crm.objects.owners.read` too.

Tasks are due two working days after the run. Anomalies are high priority, outlooks medium. A rerun on the same day creates nothing new: each task is looked up by subject before it is written.

## Layout

| Module | Does one thing |
|---|---|
| `downloads.py` | fetches and validates the daily series from pypistats.org (refuses gaps instead of filling them) |
| `forecast.py` | the only module that calls TimeGPT |
| `signals.py` | turns model output into outlooks and anomalies, no network |
| `hubspot.py` | the only module that calls HubSpot, idempotent writes |
