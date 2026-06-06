"""End-to-end example: a Strava bulk-export ZIP -> a CTL/ATL/TSB fitness summary.

Usage::

    python examples/strava_to_pmc.py path/to/strava_export.zip

Request your archive from Strava: Settings -> My Account -> "Download or Delete
Your Account" -> "Request Your Archive". You'll receive a ZIP by email.
"""

from __future__ import annotations

import sys

from trainingload import (
    StravaArchiveParser,
    TrainingZones,
    TSSCalculator,
    aggregate_daily_tss,
    fitness_summary,
)

# Your personal thresholds. TSS is only meaningful relative to these — edit them
# to match your own FTP / threshold pace / CSS / heart rate.
ZONES = TrainingZones(
    swim_css=95,             # seconds per 100 m
    bike_ftp=250,            # watts
    run_threshold_pace=300,  # seconds per km (5:00/km)
    hr_threshold=165,
    hr_max=185,
)


def main(zip_path: str) -> None:
    parser = StravaArchiveParser()
    activities = parser.parse_zip_activities(zip_path)
    print(f"Parsed {len(activities)} activities")

    # 1) Score each activity, 2) roll up to daily TSS, 3) compute the PMC.
    scored = []
    for a in activities:
        tss = TSSCalculator.estimate_tss(
            sport_type=a.sport_type,  # one of swim / bike / run / strength / other
            duration_seconds=a.duration_seconds,
            distance_meters=a.distance_km * 1000,
            avg_power=int(a.avg_watts) if a.avg_watts else None,
            normalized_power=int(a.weighted_avg_watts) if a.weighted_avg_watts else None,
            avg_hr=a.avg_hr,
            zones=ZONES,
        )
        scored.append((a.date.date(), tss))

    daily = aggregate_daily_tss(scored)
    summary = fitness_summary(daily)
    print(
        f"As of {summary.date}:  "
        f"CTL {summary.ctl} (fitness)  |  "
        f"ATL {summary.atl} (fatigue)  |  "
        f"TSB {summary.tsb} (form)  |  "
        f"7-day ramp {summary.ramp_rate}"
    )


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        raise SystemExit(1)
    main(sys.argv[1])
