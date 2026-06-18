# Limitations

This project uses public data sources and transparent calculations. It is
designed for analyst screening and workflow support, not for automated trading.

## Source Limitations

- AGSI/ALSI data depends on GIE endpoint availability, coverage, and reporting
  conventions.
- Country-level AGSI rows may be unavailable even when provider metadata exists.
- ENTSOG flow data is a proxy for external EU pipeline flows, not a fully
  reconciled EU gas balance.
- JODI China data is monthly and national, not hub-level or daily.
- GEM data is infrastructure capacity/status reference data, not live terminal
  operations.
- Public price marks are sparse and should be replaced with licensed marks for
  production trading workflows.

## Methodology Limitations

- Low/base/high scenarios are sensitivity cases, not confidence intervals unless
  explicitly documented otherwise.
- Target miss fields are rule-based flags, not calibrated probabilities.
- Balance residuals can reflect missing sources and timing mismatch.
- Demand proxy fields are simplified and should be improved with weather,
  power-sector, industrial, and residential/commercial demand drivers.
- Storage-pressure labels are directional market-risk language, not price
  forecasts.

## Recommended Enhancements

- Replace low/high seasonal storage paths with p10/p90 percentile paths or show
  both sensitivity and percentile cases.
- Add licensed or more complete price data for TTF, JKM, Henry Hub, spreads,
  freight, and carbon/power context.
- Add richer demand modeling with weather normal/forecast cases.
- Add country coverage audit outputs per refresh run.
- Add scheduled data refresh and artifact publishing.

