# Methodology

This dashboard separates actual source data, derived calculations, and
interpretive market labels. Interpretive labels are designed as trader-facing
screening signals, not deterministic price forecasts.

## Actuals

Actuals are source-reported or directly normalized values:

- AGSI storage inventory, fullness, injection, withdrawal, and working gas capacity.
- ALSI LNG inventory and sendout.
- EIA US storage and production series.
- JODI China monthly flow series.
- GEM infrastructure capacity/status snapshots.
- Public/manual price marks.

## EU Net Storage Injection

Daily net storage injection is calculated from AGSI flow fields:

```text
net_storage_injection_twh_d =
    (injection_gwh_d - withdrawal_gwh_d) / 1000
```

Positive values mean gas is being injected into storage. Negative values mean
net withdrawal. Some balance charts invert this sign when plotting storage as a
market sink/source:

- Injection is a market sink and can plot below zero in balance charts.
- Withdrawal is a market source and can plot above zero.

## Seasonal Storage Analytics

The analytics table groups historical observations by same calendar day. For
each day it calculates:

- same-day historical average storage,
- same-day p10 and p90 storage,
- storage deviation versus seasonal average,
- percentile rank of current storage versus historical same-day values.

Storage signal rules:

- `tight`: storage is below the seasonal lower range or below roughly the 20th percentile.
- `comfortable`: storage is above the seasonal upper range or above roughly the 80th percentile.
- `normal`: storage is inside the seasonal range.
- `not assessed`: insufficient history or missing actual values.

Market bias maps those storage labels into directional storage-pressure
language. It does not forecast TTF, JKM, Henry Hub, or LNG freight.

## Country 90% Target Risk

Country targets are calculated for a 90% fullness target by November 1.

```text
target_storage_twh = working_gas_volume_twh * 0.90
target_gap_twh = target_storage_twh - gas_in_storage_twh
target_gap_pct = 90 - full_pct
required_refill_twh_d = max(target_gap_twh, 0) / days_to_target
required_refill_pct_d = max(target_gap_pct, 0) / days_to_target
```

Country risk combines:

- size of the TWh gap,
- required refill pace,
- whether storage is below seasonal range or in a low percentile.

Countries with no AGSI country rows are excluded from ranking and should be
reported as coverage gaps, not zero-risk countries.

## EU Refill Pace

EU refill pace metrics use trailing AGSI net injection rates:

- 7-day average,
- 14-day average,
- 30-day average,
- normal seasonal pace,
- required pace to 90% and 95% by November 1.

Days-to-target uses the current 30-day rate:

```text
days_to_target = target_gap_twh / net_injection_30d_twh_d
```

Target miss probability fields are simple scenario flags:

- baseline uses current 30-day pace,
- low case subtracts 1 TWh/d,
- high case adds 1 TWh/d.

These are not statistically calibrated probabilities.

## Seasonal Storage Outlook

`storage_outlook_daily.csv` is a deterministic seasonal scenario table.

Method:

1. Start from latest EU AGSI storage.
2. For each future calendar day, calculate historical average same-day storage
   change from prior years.
3. Add the historical average change to the prior projected level.
4. Low/high cases shift daily change by configured sensitivity adjustments.

Current defaults:

```text
baseline_change = historical_avg_change_twh_d
low_change = historical_avg_change_twh_d - 1.0 TWh/d
high_change = historical_avg_change_twh_d + 1.0 TWh/d
```

The file also stores historical p10/p90 daily changes, but current low/high
paths are sensitivity cases rather than percentile paths.

## EU Operational Forecast

The operational forecast is a 30-day path designed for near-term monitoring.

Baseline injection:

```text
baseline_net_injection =
    recent_AGSI_net_injection
    + weather_adjustment
    + decayed_pipeline_adjustment
    + decayed_lng_adjustment
```

Where:

- weather adjustment uses HDD18 deviation from a recent reference level,
- pipeline and LNG adjustments compare latest flows to recent references,
- flow deviations decay over 14 days,
- low/high cases shift daily injection by +/- 1 TWh/d.

Storage paths are bounded by working gas capacity where available.

## Regional Balance Residual

The regional balance table tries to turn storage into a broader supply-demand
frame:

```text
observed_supply = production + pipeline_imports + lng_imports_or_sendout
observed_disposition = demand_proxy + pipeline_exports + lng_exports + storage_injection
balance_residual = observed_supply - observed_disposition
```

The residual is an implied balancing item. It can reflect true unobserved flows,
source timing, coverage gaps, stock-change conventions, and demand proxy error.

## Price and Spread Context

Price context normalizes available marks to USD/MMBtu. Spreads are shown only
when the required marks are present. Current public marks are sparse and should
be replaced or supplemented with a licensed price source for production trading
use.

Useful analyst spreads:

- TTF winter-front spread,
- JKM-TTF spread,
- TTF-Henry Hub spread,
- implied LNG arbitrage after transport/fuel assumptions.

