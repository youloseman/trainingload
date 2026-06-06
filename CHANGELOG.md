# Changelog

All notable changes to this project are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0]

Initial public release.

### Added
- `trainingload.tss` — Training Stress Score for bike (power), run (pace/HR),
  swim (CSS / pace-zones), and strength, with a `TSSCalculator.estimate_tss`
  entry point and an `explain_tss_calculation` breakdown helper.
- `trainingload.pmc` — Performance Management Chart math: `calculate_pmc`
  (CTL/ATL/TSB time series), `fitness_summary`, `interpret_tsb`,
  `recommend_training`, and `aggregate_daily_tss`.
- `trainingload.strava` — `StravaArchiveParser` for Strava bulk-export ZIPs,
  accepting a file path or an in-memory stream.
- Full type hints (`py.typed`) and a test suite. Zero runtime dependencies.
