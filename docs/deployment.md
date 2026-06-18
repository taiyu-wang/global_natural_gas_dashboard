# Deployment

The Streamlit entrypoint is `app.py`.

## Streamlit Community Cloud

1. Push the repository to GitHub.
2. Create a new Streamlit app from the repo.
3. Set main file path to `app.py`.
4. Add secrets:

```toml
GIE_API_KEY = "your_gie_key"
EIA_API_KEY = "your_eia_key"
ENTSOE_API_KEY = "your_entsoe_key_if_used"
```

Add these values through Streamlit Community Cloud secrets or GitHub Actions
secrets. Do not add a real `.streamlit/secrets.toml` file to the repository.

## Data Persistence

Streamlit Cloud storage is ephemeral. Sidebar refresh buttons can update files
for the current session, but those outputs are not durable unless committed or
written by an external scheduled job.

Recommended deployment pattern:

1. Refresh raw data in a scheduled job.
2. Build processed files.
3. Commit or upload processed artifacts.
4. Let Streamlit read processed artifacts at startup.

Current deployment format is CSV. For larger scale, use:

- raw CSV snapshots for auditability,
- processed Parquet tables for compact analytical reads,
- DuckDB for page-scoped dashboard queries,
- SQLite only as a portable consolidated artifact.

## Required Runtime Files

The app can load pages partially, but these files support the core experience:

- `data/raw/agsi_storage_daily.csv`
- `data/raw/agsi_storage_country_daily.csv`
- `data/raw/alsi_lng_daily.csv`
- `data/processed/agsi_storage_analytics.csv`
- `data/processed/country_storage_ytd_targets.csv`
- `data/processed/eu_gas_balance_daily.csv`
- `data/processed/eu_refill_pace_daily.csv`
- `data/processed/eu_operational_storage_forecast_daily.csv`
- `data/processed/regional_gas_balance_monthly.csv`
- `data/processed/us_storage_weekly.csv`
- `data/processed/us_production_projection_monthly.csv`
- `data/processed/global_lng_terminal_country_summary.csv`
- `data/processed/china_gas_infrastructure_summary.csv`
- `data/processed/china_gas_flows_monthly.csv`
- `data/processed/china_gas_hub_summary.csv`
- `data/processed/gas_price_context_daily.csv`
- `data/processed/data_quality_report.csv`

## Startup and Performance Notes

- Avoid loading very large consolidated files on every page.
- Prefer page-specific processed files.
- Keep source refreshes behind explicit controls or scheduled jobs.
- Add graceful warnings when optional sources are missing.
