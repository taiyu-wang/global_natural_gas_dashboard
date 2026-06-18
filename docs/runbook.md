# Runbook

Run commands from `quant_analysis/europe_gas_pipeline`.

## Local Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Set secrets in the shell or `.streamlit/secrets.toml`.

```bash
export GIE_API_KEY="your_gie_key"
export EIA_API_KEY="your_eia_key"
```

## Start Dashboard

```bash
.venv/bin/streamlit run app.py --server.port 8502
```

Open:

```text
http://localhost:8502
```

## Normal Refresh Sequence

Use this sequence when refreshing the main dashboard data.

```bash
PYTHONPATH=src python3 -m europe_gas_pipeline.cli pull-storage --type eu --from 2021-05-12 --to 2026-06-09
PYTHONPATH=src python3 -m europe_gas_pipeline.cli pull-lng --type eu --from 2021-05-12 --to 2026-06-09
PYTHONPATH=src python3 -m europe_gas_pipeline.cli pull-storage-countries --from 2021-05-12 --to 2026-06-09
PYTHONPATH=src python3 -m europe_gas_pipeline.cli pull-agsi-unavailability --from 2021-05-12 --to 2026-06-09
PYTHONPATH=src python3 -m europe_gas_pipeline.cli pull-entsog-flows --from 2026-04-01 --to 2026-06-09
PYTHONPATH=src python3 -m europe_gas_pipeline.cli pull-weather-forecast
PYTHONPATH=src python3 -m europe_gas_pipeline.cli pull-eia-gas-storage-weekly --from 2021-05-12 --to 2026-06-09
PYTHONPATH=src python3 -m europe_gas_pipeline.cli refresh-dag --target all
```

Adjust dates as needed. For deployment, prefer a scheduled pipeline that writes
CSV or Parquet artifacts rather than relying on Streamlit session-local writes.
The refresh DAG resolves dependencies, records `refresh_runs.csv` and
`refresh_node_runs.csv`, and restores prior processed outputs if a node fails.

## Infrastructure and China Refresh

```bash
PYTHONPATH=src python3 -m europe_gas_pipeline.cli pull-global-lng-terminals
PYTHONPATH=src python3 -m europe_gas_pipeline.cli build-global-lng-terminals
PYTHONPATH=src python3 -m europe_gas_pipeline.cli pull-china-gas-infrastructure
PYTHONPATH=src python3 -m europe_gas_pipeline.cli build-china-gas-infrastructure
PYTHONPATH=src python3 -m europe_gas_pipeline.cli pull-china-gas-flows
PYTHONPATH=src python3 -m europe_gas_pipeline.cli build-china-gas-flows
PYTHONPATH=src python3 -m europe_gas_pipeline.cli build-china-gas-hubs
```

## Verification

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
python3 -m py_compile app.py src/europe_gas_pipeline/*.py
.venv/bin/python -c "from streamlit.testing.v1 import AppTest; app=AppTest.from_file('app.py'); app.run(timeout=30); print(len(app.exception))"
```

## Troubleshooting

### Port 8502 is occupied

```bash
pkill -f 'streamlit run app.py'
.venv/bin/streamlit run app.py --server.port 8502
```

### Missing countries

Run an explicit country pull:

```bash
PYTHONPATH=src python3 -m europe_gas_pipeline.cli pull-storage-countries --countries NL,PL,SK --from 2026-05-01 --to 2026-06-09
PYTHONPATH=src python3 -m europe_gas_pipeline.cli build-country-storage-targets
```

If the API returns zero rows, document it as a source coverage gap rather than
filling zeros.

### Missing price spreads

Check `data/raw/global_gas_prices.csv` and rebuild:

```bash
PYTHONPATH=src python3 -m europe_gas_pipeline.cli build-price-context
```

Spreads are shown only when the needed marker rows exist.
