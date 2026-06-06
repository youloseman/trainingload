"""trainingload — training-load metrics and Strava archive parsing.

A small, zero-dependency Python toolkit for endurance-training analytics,
extracted from the production codebase of Motus (https://getmotus.fit), an
AI triathlon coach.

Three independent modules:

- :mod:`trainingload.tss`    — Training Stress Score for swim / bike / run / strength
- :mod:`trainingload.pmc`    — CTL / ATL / TSB (the Performance Management Chart)
- :mod:`trainingload.strava` — parse a Strava bulk-export ZIP into typed records

Quick start::

    from datetime import date
    from trainingload import calculate_pmc

    series = calculate_pmc({date(2026, 1, 1): 100.0})
    print(series[-1].ctl, series[-1].atl, series[-1].tsb)
"""

from trainingload.pmc import (
    ATL_TIME_CONSTANT,
    CTL_TIME_CONSTANT,
    FitnessSummary,
    PMCCalculator,
    PMCMetrics,
    aggregate_daily_tss,
    calculate_pmc,
    fitness_summary,
    interpret_tsb,
    recommend_training,
)
from trainingload.strava import (
    STRAVA_TYPE_MAPPING,
    ArchiveMetadata,
    RawActivity,
    SportType,
    StravaArchiveParser,
    map_sport_type,
)
from trainingload.tss import (
    TrainingZones,
    TSSCalculator,
    format_pace,
    parse_pace,
    tss_calculator,
)

__version__ = "0.1.0"

__all__ = [
    "__version__",
    # tss
    "TSSCalculator",
    "TrainingZones",
    "parse_pace",
    "format_pace",
    "tss_calculator",
    # pmc
    "PMCCalculator",
    "PMCMetrics",
    "FitnessSummary",
    "calculate_pmc",
    "fitness_summary",
    "aggregate_daily_tss",
    "interpret_tsb",
    "recommend_training",
    "CTL_TIME_CONSTANT",
    "ATL_TIME_CONSTANT",
    # strava
    "StravaArchiveParser",
    "RawActivity",
    "ArchiveMetadata",
    "SportType",
    "STRAVA_TYPE_MAPPING",
    "map_sport_type",
]
