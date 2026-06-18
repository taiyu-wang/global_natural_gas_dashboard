# Data Quality and Coverage

The dashboard should make missing data visible. A missing country or metric is
not the same as zero storage, zero flow, or zero risk.

## Current Quality Checks

`build-data-quality` writes `data/processed/data_quality_report.csv` with:

- source layer,
- source file,
- row count,
- column count,
- date column,
- minimum period,
- maximum period,
- latest data age,
- missing daily periods,
- duplicate key rows.

Run:

```bash
PYTHONPATH=src python3 -m europe_gas_pipeline.cli build-data-quality
```

## Known Coverage Issues

### AGSI Country Storage

The configured country list includes:

```text
AT, BE, BG, CZ, DE, DK, ES, FR, GB, HR, HU, IE, IT, LV, NL, PL, PT, RO, SE, SK, UA
```

The current local country storage extract contains only the countries for which
AGSI returned rows. At the time of this note, `NL` (Netherlands) did not return
country, company, or facility-level storage rows from the probed AGSI endpoints,
despite Netherlands providers being present in the GIE provider metadata.

Dashboard handling:

- Missing countries are excluded from storage bars and risk rankings.
- The country storage chart displays a coverage note listing missing expected countries.
- Do not treat missing countries as zero storage or zero target gap.

### China Storage

China does not have an AGSI-style public daily storage inventory source in this
project. The China page uses EIA benchmark capacity references, JODI monthly
flows, GEM infrastructure context, and curated hub/corridor references.

### Global LNG Terminals

GEM terminal data is a country-level capacity and project-status snapshot. It
does not provide live terminal utilization, cargo loadings, sendout, or outage
operations. Treat it as infrastructure capability, not current operations.

### Price Context

The current public price context is sparse. Missing spreads usually mean that
one or more required markers are absent from `global_gas_prices.csv` or the
processed price context table. Do not infer market calm from missing price
spreads.

### Regional Balance Residual

Residuals are sensitive to coverage gaps and timing mismatches. A large
residual should trigger source review before being interpreted as a market
signal.

## Analyst Checklist

Before using a signal in a market view:

1. Check the latest date in the source.
2. Check whether the relevant country/region is covered.
3. Check whether the metric is actual, derived, or interpretive.
4. Check whether any optional driver is missing.
5. Use source notes and dashboard captions before drawing a price conclusion.

## Recommended Next Quality Upgrades

- Add source-specific freshness thresholds, for example daily storage is stale
  after 3 days while GEM infrastructure is stale only after a new release.
- Store country coverage by refresh run.
- Add a `coverage_status` column to country targets and risk outputs.
- Add a dashboard coverage panel that distinguishes API returned zero rows,
  source not configured, and local file not refreshed.

