# Global Natural Gas Storage Monitor

Professional gas storage intelligence dashboard and data pipeline for global
natural gas storage, LNG infrastructure, US production/storage, China gas
fundamentals, and storage-linked market signals.

The project is designed for commodity analysts and gas/LNG/power traders who
need to understand:

- storage levels and fullness,
- injection and withdrawal pace,
- seasonal deviation and percentile risk,
- country refill gaps to the November 1 90% target,
- regional supply-demand-storage balance,
- LNG infrastructure capability,
- price and spread context.

## Documentation

Start here:

- [Analyst guide](docs/analyst_guide.md): how to use the dashboard for market questions.
- [Data sources](docs/data_sources.md): source systems, local files, refresh commands, secrets.
- [Data dictionary](docs/data_dictionary.md): table and field definitions.
- [Methodology](docs/methodology.md): formulas, scenarios, target logic, and interpretation rules.
- [Data quality and coverage](docs/data_quality_coverage.md): freshness checks, missing country handling, known gaps.
- [Runbook](docs/runbook.md): local setup, refresh sequence, verification, troubleshooting.
- [Deployment](docs/deployment.md): Streamlit deployment notes and required runtime files.
- [Limitations](docs/limitations.md): source and methodology caveats.

## Local Setup

From this directory:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Set API keys in your shell or in the ignored `.streamlit/secrets.toml`. Do not
commit real secrets.

```bash
export GIE_API_KEY="your_gie_key"
export EIA_API_KEY="your_eia_key"
```

Alternatively:

```bash
cp .streamlit/secrets.toml.example .streamlit/secrets.toml
chmod 600 .streamlit/secrets.toml
```

Fill the local copy only. `GIE_API_KEY`, `EIA_API_KEY`, and the optional
`ENTSOE_API_KEY` are excluded by `.gitignore`. See [SECURITY.md](SECURITY.md)
before publishing or rotating credentials.

## Run the Dashboard

```bash
.venv/bin/streamlit run app.py --server.port 8502
```

Open:

```text
http://localhost:8502
```

## Common Commands

Refresh core source files:

```bash
PYTHONPATH=src python3 -m europe_gas_pipeline.cli pull-storage --type eu --from 2024-01-01 --to 2024-01-31
PYTHONPATH=src python3 -m europe_gas_pipeline.cli pull-storage-countries --from 2024-01-01 --to 2024-01-31
PYTHONPATH=src python3 -m europe_gas_pipeline.cli pull-lng --type eu --from 2024-01-01 --to 2024-01-31
PYTHONPATH=src python3 -m europe_gas_pipeline.cli pull-entsog-flows --from 2026-04-01 --to 2026-06-05
PYTHONPATH=src python3 -m europe_gas_pipeline.cli pull-weather-forecast
PYTHONPATH=src python3 -m europe_gas_pipeline.cli pull-eia-gas-storage-weekly --from 2024-01-01 --to 2024-01-31
```

Build processed dashboard tables through the dependency-aware refresh DAG:

```bash
PYTHONPATH=src python3 -m europe_gas_pipeline.cli refresh-dag --target all
PYTHONPATH=src python3 -m europe_gas_pipeline.cli refresh-dag --target eu_storage
PYTHONPATH=src python3 -m europe_gas_pipeline.cli refresh-dag --target price_context
PYTHONPATH=src python3 -m europe_gas_pipeline.cli refresh-dag --target data_quality --list
```

Each DAG run writes `data/processed/refresh_runs.csv` and
`data/processed/refresh_node_runs.csv`. Processed outputs are backed up before
each node and restored if the node fails, so the dashboard keeps the last good
table instead of a partial failed rebuild.

For a full operating sequence, see the [runbook](docs/runbook.md).

## Project Layout

```text
app.py                         Streamlit dashboard
src/europe_gas_pipeline/       Data clients, normalization, transformations, analytics
data/raw/                      Normalized raw extracts and source snapshots
data/processed/                Dashboard-ready analytics tables
docs/                          Analyst, methodology, data, deployment, and runbook docs
tests/                         Unit and Streamlit-oriented checks
```

## Verification

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
python3 -m py_compile app.py src/europe_gas_pipeline/*.py
.venv/bin/python -c "from streamlit.testing.v1 import AppTest; app=AppTest.from_file('app.py'); app.run(timeout=30); print(len(app.exception))"
```

## Deployment

The Streamlit entrypoint is `app.py`.

See [deployment notes](docs/deployment.md) for Streamlit Cloud setup, data
persistence, and required runtime files.

## Important Caveat

This is a market-intelligence dashboard, not an automated trading model.
Storage-pressure labels, target-risk flags, and price-spread context are
analyst screening tools. They should be checked against weather, outages,
nominations, cargo tracking, freight, and live market color before forming a
trading view.
