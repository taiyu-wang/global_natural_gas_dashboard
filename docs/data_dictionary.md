# Data Dictionary

This dictionary covers the dashboard's main raw and processed tables. Units are
normalized for analyst use whenever possible: storage in TWh, LNG terminal
capacity in mtpa, US storage in Bcf and TWh, China flows in bcm, and prices in
USD/MMBtu.

## Core Raw Tables

### `data/raw/agsi_storage_daily.csv`

EU aggregate AGSI storage extract.

| Field | Meaning | Unit / type |
| --- | --- | --- |
| `gas_day_start` | Gas day for the observation | Date |
| `gas_in_storage_twh` | Working gas in storage | TWh |
| `working_gas_volume_twh` | Reported working gas capacity | TWh |
| `full_pct` | Storage fullness | Percent |
| `injection_gwh_d` | Daily injection flow | GWh/d |
| `withdrawal_gwh_d` | Daily withdrawal flow | GWh/d |
| `net_withdrawal_gwh_d` | Reported net withdrawal when available | GWh/d |
| `covered_capacity_pct` | Capacity coverage reported by AGSI | Percent |
| `status`, `trend` | AGSI source status fields | Text |

### `data/raw/agsi_storage_country_daily.csv`

Country-level AGSI storage rows. Same normalized fields as aggregate storage,
with `country` and `name` used for country code and country name. This file is
coverage-sensitive: countries with no returned AGSI rows are not plotted.

### `data/raw/alsi_lng_daily.csv`

EU ALSI LNG inventory and sendout rows.

| Field | Meaning | Unit / type |
| --- | --- | --- |
| `gas_day_start` | Gas day | Date |
| `inventory_gwh` | LNG inventory energy equivalent | GWh |
| `sendout_gwh_d` | LNG sendout | GWh/d |
| `dtmi_gwh` | Days to minimum inventory equivalent | GWh |
| `dtrs_gwh_d` | Days to reference sendout equivalent | GWh/d |
| `covered_capacity_pct` | Reported terminal capacity coverage | Percent |

### `data/raw/eu_pipeline_flow_daily.csv`

Public ENTSOG external-flow proxy.

| Field | Meaning | Unit / type |
| --- | --- | --- |
| `period` | Flow date | Date |
| `flow_group` | Import, export, or production classification | Text |
| `value_twh_d` | Daily flow | TWh/d |
| `point_count` | Number of points contributing | Count |
| `coverage_status` | Source coverage label | Text |

## Core Processed Tables

### `data/processed/agsi_storage_analytics.csv`

EU storage analytics and market interpretation table.

| Field | Meaning |
| --- | --- |
| `gas_in_storage_yoy_delta_twh` | Current storage minus same calendar day prior year |
| `gas_in_storage_seasonal_avg_twh` | Same-calendar-day historical average over configured seasonal window |
| `gas_in_storage_p10_twh`, `gas_in_storage_p90_twh` | Same-calendar-day historical range markers |
| `gas_in_storage_vs_seasonal_twh` | Storage minus seasonal average |
| `storage_percentile_rank`, `full_percentile_rank` | Rank versus same-calendar-day history, 0-100 |
| `net_injection_twh_d` | `(injection_gwh_d - withdrawal_gwh_d) / 1000` |
| `trailing_7d_net_injection_twh_d` | Recent 7-day average net injection |
| `days_to_90pct_at_7d_rate` | Days to 90% if 7-day injection rate persists |
| `storage_signal` | Derived seasonal storage label |
| `market_bias` | Interpretation of storage pressure for market risk |
| `trading_implication` | Analyst-facing interpretation text |

### `data/processed/country_storage_ytd_targets.csv`

Country-level target and risk table.

| Field | Meaning |
| --- | --- |
| `target_storage_twh` | `working_gas_volume_twh * target_full_pct / 100` |
| `target_gap_twh` | Target storage minus actual storage |
| `target_gap_pct` | Target fullness minus actual fullness |
| `country_5y_avg_twh`, `country_5y_p10_twh`, `country_5y_p90_twh` | Same-calendar-day country range |
| `country_vs_5y_avg_twh` | Country storage minus 5-year average |
| `country_storage_percentile_rank` | Percentile versus country same-day history |
| `country_seasonal_signal` | Seasonal range label |
| `days_to_target` | Days from observation date to target date |
| `required_refill_twh_d` | Positive target gap divided by days to target |
| `required_refill_pct_d` | Percentage-point target gap divided by days to target |
| `country_refill_status` | Target/risk label |
| `country_risk_score` | Composite ranking score for gap, pace, and seasonal weakness |

### `data/processed/eu_gas_balance_daily.csv`

EU daily supply, demand, LNG, and storage balance scaffold.

| Field | Meaning |
| --- | --- |
| `storage_change_twh` | Day-over-day AGSI inventory change |
| `injection_twh_d`, `withdrawal_twh_d` | AGSI flow fields converted to TWh/d |
| `net_storage_injection_twh_d` | Positive means net gas injected into storage |
| `lng_inventory_change_twh` | ALSI LNG stock change |
| `lng_sendout_twh_d` | ALSI sendout converted to TWh/d |
| `pipeline_imports_twh_d`, `pipeline_exports_twh_d` | Optional ENTSOG external-flow proxy |
| `domestic_production_twh_d` | Optional production proxy |
| `eurostat_demand_twh_d` | Optional demand anchor |
| `total_observed_supply_twh_d` | Observed production/import/LNG supply sum |
| `supply_available_to_market_twh_d` | LNG sendout less net storage injection proxy |
| `apparent_market_balance_twh_d` | Residual balance proxy |

### `data/processed/eu_refill_pace_daily.csv`

EU refill trajectory table.

| Field | Meaning |
| --- | --- |
| `net_injection_7d_twh_d`, `net_injection_14d_twh_d`, `net_injection_30d_twh_d` | Trailing net injection rates |
| `normal_net_injection_twh_d` | Same-calendar-day normal seasonal injection pace |
| `target_90_storage_twh`, `target_95_storage_twh` | Capacity-based targets |
| `target_90_gap_twh`, `target_95_gap_twh` | Positive gaps to targets |
| `required_90_twh_d`, `required_95_twh_d` | Required pace to reach targets by Nov 1 |
| `days_to_90_at_30d_rate`, `days_to_95_at_30d_rate` | Days to target at latest 30-day rate |
| `baseline_target_miss_probability` | Simple scenario flag, not statistical probability |

### `data/processed/eu_operational_storage_forecast_daily.csv`

Short-term EU storage forecast table.

| Field | Meaning |
| --- | --- |
| `baseline_recent_injection_twh_d` | Recent AGSI net injection baseline |
| `forecast_hdd18`, `weather_hdd_reference` | Weather demand proxy inputs |
| `weather_adjustment_twh_d` | HDD adjustment to injection |
| `pipeline_adjustment_twh_d` | Decaying pipeline flow deviation adjustment |
| `lng_adjustment_twh_d` | Decaying LNG sendout deviation adjustment |
| `baseline_net_injection_twh_d` | Baseline daily injection forecast |
| `low_net_injection_twh_d`, `high_net_injection_twh_d` | Sensitivity cases |
| `baseline_storage_twh`, `low_storage_twh`, `high_storage_twh` | Projected storage paths |
| `input_coverage_status` | Completeness label for optional drivers |
| `method` | Row-level methodology description |

### Other Processed Tables

| File | Purpose |
| --- | --- |
| `storage_outlook_daily.csv` | Seasonal storage path to target using historical same-day average changes and low/high sensitivity shifts |
| `regional_gas_balance_monthly.csv` | Regional monthly supply, demand, storage, and residual balance table for EU, US, China where available |
| `us_storage_weekly.csv` | EIA Lower 48 and regional weekly working gas normalized into Bcf/TWh |
| `us_production_projection_monthly.csv` | EIA US production actuals and low/base/high projection scenarios |
| `global_lng_terminal_country_summary.csv` | GEM LNG import/export capacity by country and status |
| `china_gas_infrastructure_summary.csv` | China storage, LNG, pipeline benchmark/reference rows |
| `china_gas_flows_monthly.csv` | JODI China monthly gas production/import/export/demand/stock flows |
| `china_gas_hub_summary.csv` | Contextual China import, LNG, and storage hub reference table |
| `gas_price_context_daily.csv` | Price markers and spreads in USD/MMBtu |
| `data_quality_report.csv` | Freshness, row counts, missing periods, duplicate-key diagnostics |

