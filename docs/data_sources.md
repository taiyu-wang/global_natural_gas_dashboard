# Data Sources

This dashboard combines live or periodically refreshed gas market data with
public infrastructure reference data. Treat each source according to its update
frequency and purpose: some tables are daily operational data, while others are
strategic context.

## Source Inventory

| Source | Local files | Frequency | Use in dashboard | Notes |
| --- | --- | --- | --- | --- |
| GIE AGSI storage API | `data/raw/agsi_storage_daily.csv`, `data/raw/agsi_storage_country_daily.csv` | Daily when available | EU storage, country storage, refill pace, storage outlook, analytics | Country coverage depends on AGSI endpoint availability. Missing country rows are not backfilled unless GIE returns them. |
| GIE ALSI LNG API | `data/raw/alsi_lng_daily.csv` | Daily when available | EU LNG inventory, sendout, EU balance | Used as LNG sendout and inventory proxy, not a full cargo-flow model. |
| GIE AGSI unavailability API | `data/raw/agsi_unavailability.csv` | Event based | AGSI unavailability page, consolidated database | Outage data is event-style and may not align to daily storage rows without further allocation. |
| GIE metadata/about listing | `data/raw/agsi_about_listing.csv`, `data/processed/gie_providers.csv` | Reference | Provider/facility audit, coverage diagnostics | Useful for checking whether a country has listed providers even when data rows are absent. |
| ENTSOG Transparency Platform | `data/raw/eu_pipeline_flow_daily.csv` | Daily pull | EU and regional balance | External EU import/export proxy from cross-border physical flow observations. Not a fully reconciled EU physical balance. |
| Open-Meteo ECMWF IFS | `data/processed/eu_weather_forecast_daily.csv` | Daily/forecast | EU operational forecast, demand proxy | Weighted representative weather proxy, not a load-zone weather model. |
| EIA API v2 | `data/raw/eia_natural_gas_*.csv` | Weekly/monthly depending on route | US storage, US production, price context, consolidated database | EIA data is official/public but may lag market marks. |
| Global Energy Monitor GGIT | `data/raw/gem_*`, `data/processed/global_lng_terminal_country_summary.csv` | Public release snapshots | Global LNG terminals, China infrastructure | Country-level capacity and project status; not live terminal operations. |
| EIA China Country Analysis Brief | `data/raw/china_eia_gas_reference.csv` | Annual/reference | China storage and LNG benchmark context | Strategic capacity references, not live Chinese storage inventory. |
| JODI-Gas | `data/raw/jodi_china_gas_monthly.csv`, `data/processed/china_gas_flows_monthly.csv` | Monthly | China production/import/export/demand/stock flows | Public monthly national data; not hub-level nominations. |
| Public price marks | `data/raw/global_gas_prices.csv`, `data/processed/gas_price_context_daily.csv` | Manual/public pull | Price context, spread monitor | Current public marks are sparse; replace with licensed market data for production trading use. |

## Refresh Commands

Run commands from `quant_analysis/europe_gas_pipeline`.

```bash
PYTHONPATH=src python3 -m europe_gas_pipeline.cli pull-storage --type eu --from 2024-01-01 --to 2024-01-31
PYTHONPATH=src python3 -m europe_gas_pipeline.cli pull-storage-countries --from 2024-01-01 --to 2024-01-31
PYTHONPATH=src python3 -m europe_gas_pipeline.cli pull-lng --type eu --from 2024-01-01 --to 2024-01-31
PYTHONPATH=src python3 -m europe_gas_pipeline.cli pull-entsog-flows --from 2026-04-01 --to 2026-06-05
PYTHONPATH=src python3 -m europe_gas_pipeline.cli pull-weather-forecast
PYTHONPATH=src python3 -m europe_gas_pipeline.cli pull-eia-gas-storage-weekly --from 2024-01-01 --to 2024-01-31
PYTHONPATH=src python3 -m europe_gas_pipeline.cli pull-global-lng-terminals
PYTHONPATH=src python3 -m europe_gas_pipeline.cli pull-china-gas-infrastructure
PYTHONPATH=src python3 -m europe_gas_pipeline.cli pull-china-gas-flows
```

Pull commands merge rows into existing raw CSVs by stable business keys. Use
`--replace` only when intentionally rebuilding a raw file from the current API
response.

## Secrets

Do not commit API keys. For local shells:

```bash
export GIE_API_KEY="your_key"
export EIA_API_KEY="your_key"
```

For Streamlit, put keys in `.streamlit/secrets.toml` locally or Streamlit Cloud
secrets in this format:

```toml
GIE_API_KEY = "your_gie_key"
EIA_API_KEY = "your_eia_key"
```

