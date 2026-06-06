"""Parse Strava bulk-export ZIP archives — the ``activities.csv`` index.

Strava's "Download Request" (Settings -> My Account -> Download or Delete Your
Account -> Request Your Archive) produces a ZIP whose root contains
``activities.csv``: a row-per-activity summary. This module turns that file into
typed :class:`RawActivity` records using nothing beyond the standard library.

Extracted from the production codebase of Motus (https://getmotus.fit).
"""

from __future__ import annotations

import csv
import io
import logging
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from enum import Enum
from pathlib import Path
from typing import BinaryIO

logger = logging.getLogger(__name__)

# A filesystem path or an already-open binary stream (e.g. an in-memory upload).
# ``zipfile`` accepts either.
ZipSource = str | Path | BinaryIO


class SportType(str, Enum):
    """Coarse sport bucket used across the parser."""

    SWIM = "swim"
    BIKE = "bike"
    RUN = "run"
    STRENGTH = "strength"
    OTHER = "other"


# Strava activity-type label -> SportType. Covers both the API-style names
# ("Ride", "VirtualRun") and the human labels seen in the CSV export
# ("Cycling", "Trail Running").
STRAVA_TYPE_MAPPING: dict[str, SportType] = {
    # Swim
    "Swim": SportType.SWIM,
    "Swimming": SportType.SWIM,
    "Pool Swim": SportType.SWIM,
    "Pool Swimming": SportType.SWIM,
    "Open Water Swim": SportType.SWIM,
    "Open Water Swimming": SportType.SWIM,
    # Bike
    "Ride": SportType.BIKE,
    "Cycling": SportType.BIKE,
    "VirtualRide": SportType.BIKE,
    "Virtual Ride": SportType.BIKE,
    "MountainBikeRide": SportType.BIKE,
    "Mountain Bike": SportType.BIKE,
    "GravelRide": SportType.BIKE,
    "Gravel Ride": SportType.BIKE,
    "EBikeRide": SportType.BIKE,
    "E-Bike Ride": SportType.BIKE,
    "Indoor Cycling": SportType.BIKE,
    # Run
    "Run": SportType.RUN,
    "Running": SportType.RUN,
    "VirtualRun": SportType.RUN,
    "Virtual Run": SportType.RUN,
    "TrailRun": SportType.RUN,
    "Trail Running": SportType.RUN,
    "Treadmill Running": SportType.RUN,
    # Strength
    "WeightTraining": SportType.STRENGTH,
    "Weight Training": SportType.STRENGTH,
    "Strength Training": SportType.STRENGTH,
    "Workout": SportType.STRENGTH,
    # Other
    "Yoga": SportType.OTHER,
    "Walk": SportType.OTHER,
    "Hike": SportType.OTHER,
}


def map_sport_type(strava_type: str) -> SportType:
    """Map a Strava activity-type label to a :class:`SportType` (default OTHER)."""
    return STRAVA_TYPE_MAPPING.get(strava_type, SportType.OTHER)


@dataclass
class RawActivity:
    """A single activity parsed from ``activities.csv``."""

    strava_id: int
    date: datetime
    name: str
    sport_type: str  # SportType value: swim / bike / run / strength / other
    original_sport_type: str  # the raw Strava label, kept for reference
    distance_km: float
    duration_seconds: int
    elapsed_seconds: int
    avg_hr: int | None = None
    max_hr: int | None = None
    avg_watts: float | None = None
    weighted_avg_watts: float | None = None
    elevation_m: float | None = None
    avg_speed_kmh: float | None = None
    tss: float | None = None  # not provided by Strava; compute separately


@dataclass
class ArchiveMetadata:
    """High-level summary of a parsed Strava archive."""

    total_activities: int
    date_range: tuple[date, date] | None
    sports_breakdown: dict[str, int] = field(default_factory=dict)


class StravaArchiveParser:
    """Parses Strava bulk-export ZIP archives (``activities.csv``)."""

    # ------------------------------------------------------------------ #
    #  CSV column names Strava uses (English export)                      #
    # ------------------------------------------------------------------ #
    COL_ID = "Activity ID"
    COL_DATE = "Activity Date"
    COL_NAME = "Activity Name"
    COL_TYPE = "Activity Type"
    COL_DISTANCE = "Distance"  # metres in Strava CSV export
    COL_MOVING_TIME = "Moving Time"
    COL_ELAPSED_TIME = "Elapsed Time"
    COL_AVG_SPEED = "Average Speed"
    COL_AVG_HR = "Average Heart Rate"
    COL_MAX_HR = "Max Heart Rate"
    COL_AVG_WATTS = "Average Watts"
    COL_WEIGHTED_AVG_WATTS = "Weighted Average Watts"
    COL_ELEVATION = "Elevation Gain"

    # Alternate column names seen in some exports
    _COL_ALIASES: dict[str, list[str]] = {
        COL_ID: ["Activity ID", "id"],
        COL_DATE: ["Activity Date", "Date"],
        COL_NAME: ["Activity Name", "Name"],
        COL_TYPE: ["Activity Type", "Type"],
        COL_DISTANCE: ["Distance", "Distance.1"],
        COL_MOVING_TIME: ["Moving Time", "Moving Time.1"],
        COL_ELAPSED_TIME: ["Elapsed Time", "Elapsed Time.1"],
        COL_AVG_HR: ["Average Heart Rate", "Avg HR"],
        COL_MAX_HR: ["Max Heart Rate", "Max HR"],
        COL_AVG_WATTS: ["Average Watts", "Avg Watts"],
        COL_WEIGHTED_AVG_WATTS: ["Weighted Average Watts"],
        COL_ELEVATION: ["Elevation Gain", "Elev Gain"],
        COL_AVG_SPEED: ["Average Speed"],
    }

    # ------------------------------------------------------------------ #
    #  Public API                                                         #
    # ------------------------------------------------------------------ #

    def parse_zip(self, source: ZipSource) -> ArchiveMetadata:
        """Analyse a Strava export ZIP without returning every row.

        Returns high-level stats: total activities, date range, sport breakdown.
        Raises ``ValueError`` if the ZIP is invalid or ``activities.csv`` is
        missing.
        """
        activities = self.parse_zip_activities(source)
        if not activities:
            return ArchiveMetadata(total_activities=0, date_range=None)

        dates = [a.date.date() for a in activities]
        breakdown: dict[str, int] = {}
        for a in activities:
            breakdown[a.sport_type] = breakdown.get(a.sport_type, 0) + 1

        return ArchiveMetadata(
            total_activities=len(activities),
            date_range=(min(dates), max(dates)),
            sports_breakdown=breakdown,
        )

    def parse_zip_activities(self, source: ZipSource) -> list[RawActivity]:
        """Extract ``activities.csv`` from the ZIP and parse every row."""
        return self.parse_activities_csv(self._extract_activities_csv(source))

    def parse_activities_csv(self, csv_content: str) -> list[RawActivity]:
        """Parse ``activities.csv`` content into a list of :class:`RawActivity`.

        Rows that fail to parse are skipped (a warning is logged for each).
        """
        reader = csv.DictReader(io.StringIO(csv_content))
        if reader.fieldnames is None:
            logger.warning("activities.csv has no header row")
            return []

        # Build a normalised column map so we can handle column-name variants
        col_map = self._build_column_map(list(reader.fieldnames))

        activities: list[RawActivity] = []
        for row_num, row in enumerate(reader, start=2):  # row 1 = header
            try:
                activity = self._parse_row(row, col_map, row_num)
                if activity is not None:
                    activities.append(activity)
            except Exception as e:  # noqa: BLE001 - skip & log any bad row
                logger.warning("Skipping CSV row %s due to parse error: %s", row_num, e)

        logger.info("Parsed activities.csv (%s rows)", len(activities))
        return activities

    # ------------------------------------------------------------------ #
    #  Internal helpers                                                   #
    # ------------------------------------------------------------------ #

    @staticmethod
    def _extract_activities_csv(source: ZipSource) -> str:
        """Open the ZIP and return the text content of ``activities.csv``."""
        try:
            zf = zipfile.ZipFile(source, "r")
        except zipfile.BadZipFile as exc:
            raise ValueError("File is not a valid ZIP archive.") from exc

        with zf:
            # Strava puts activities.csv at the root of the archive
            candidates = [
                n for n in zf.namelist()
                if Path(n).name.lower() == "activities.csv"
            ]
            if not candidates:
                raise ValueError(
                    "activities.csv not found in the archive. Make sure you "
                    "uploaded the original Strava bulk-export ZIP."
                )
            csv_bytes = zf.read(candidates[0])

        # Strava exports UTF-8 (sometimes with a BOM)
        return csv_bytes.decode("utf-8-sig")

    def _build_column_map(self, fieldnames: list[str]) -> dict[str, str]:
        """Map our canonical column names to the actual CSV header names."""
        col_map: dict[str, str] = {}
        for canonical, aliases in self._COL_ALIASES.items():
            for alias in aliases:
                if alias in fieldnames:
                    col_map[canonical] = alias
                    break
        return col_map

    def _get(self, row: dict, col_map: dict[str, str], canonical: str) -> str:
        """Get a value from a CSV row using the column map."""
        actual = col_map.get(canonical)
        if actual is None:
            return ""
        return (row.get(actual) or "").strip()

    def _parse_row(
        self, row: dict, col_map: dict[str, str], row_num: int
    ) -> RawActivity | None:
        """Parse a single CSV row into a :class:`RawActivity` (or None to skip)."""
        raw_id = self._get(row, col_map, self.COL_ID)
        if not raw_id:
            return None

        strava_id = int(raw_id)
        name = self._get(row, col_map, self.COL_NAME) or "Activity"
        raw_type = self._get(row, col_map, self.COL_TYPE) or "Other"
        sport_type = map_sport_type(raw_type).value

        # Date — Strava uses multiple formats
        raw_date = self._get(row, col_map, self.COL_DATE)
        if not raw_date:
            logger.warning("Row %s missing date, skipping", row_num)
            return None
        activity_dt = self._parse_date(raw_date)

        # Duration
        moving_time = self._parse_duration(
            self._get(row, col_map, self.COL_MOVING_TIME)
        )
        elapsed_time = self._parse_duration(
            self._get(row, col_map, self.COL_ELAPSED_TIME)
        )
        duration_seconds = moving_time or elapsed_time
        if not duration_seconds:
            logger.warning("Row %s has zero duration, skipping", row_num)
            return None

        # Numeric fields (all optional)
        # Strava CSV exports distance in metres — convert to km
        distance_raw = self._safe_float(self._get(row, col_map, self.COL_DISTANCE)) or 0.0
        distance_km = distance_raw / 1000.0
        avg_hr = self._safe_int(self._get(row, col_map, self.COL_AVG_HR))
        max_hr = self._safe_int(self._get(row, col_map, self.COL_MAX_HR))
        avg_watts = self._safe_float(self._get(row, col_map, self.COL_AVG_WATTS))
        weighted_watts = self._safe_float(
            self._get(row, col_map, self.COL_WEIGHTED_AVG_WATTS)
        )
        elevation = self._safe_float(self._get(row, col_map, self.COL_ELEVATION))
        avg_speed = self._safe_float(self._get(row, col_map, self.COL_AVG_SPEED))

        return RawActivity(
            strava_id=strava_id,
            date=activity_dt,
            name=name,
            sport_type=sport_type,
            original_sport_type=raw_type,
            distance_km=distance_km,
            duration_seconds=duration_seconds,
            elapsed_seconds=elapsed_time or duration_seconds,
            avg_hr=avg_hr,
            max_hr=max_hr,
            avg_watts=avg_watts,
            weighted_avg_watts=weighted_watts,
            elevation_m=elevation,
            avg_speed_kmh=avg_speed,
        )

    # ------------------------------------------------------------------ #
    #  Date parsing                                                       #
    # ------------------------------------------------------------------ #

    # Strava date formats seen in the wild:
    #   "Oct 1, 2023, 7:30:00 AM"          (US-style)
    #   "1 Oct 2023, 07:30:00"             (day-first)
    #   "2023-10-01 07:30:00"              (ISO-ish)
    #   "2023-10-01 07:30:00 UTC"          (ISO + tz)
    _DATE_FORMATS = [
        "%b %d, %Y, %I:%M:%S %p",   # Oct 1, 2023, 7:30:00 AM
        "%d %b %Y, %H:%M:%S",       # 1 Oct 2023, 07:30:00
        "%Y-%m-%d %H:%M:%S",        # 2023-10-01 07:30:00
    ]

    @classmethod
    def _parse_date(cls, raw: str) -> datetime:
        """Parse a Strava CSV date string into a timezone-aware datetime."""
        cleaned = raw.strip()
        # Strip trailing timezone indicator (we treat everything as UTC)
        cleaned = re.sub(r"\s*UTC\s*$", "", cleaned, flags=re.IGNORECASE)

        for fmt in cls._DATE_FORMATS:
            try:
                dt = datetime.strptime(cleaned, fmt)
                return dt.replace(tzinfo=timezone.utc)
            except ValueError:
                continue

        raise ValueError(f"Cannot parse date: '{raw}'")

    # ------------------------------------------------------------------ #
    #  Numeric helpers                                                    #
    # ------------------------------------------------------------------ #

    @staticmethod
    def _parse_duration(raw: str) -> int:
        """Parse a duration string into total seconds.

        Supports::

            "3723"        -> 3723 (plain seconds)
            "1:02:03"     -> 3723 (H:MM:SS)
            "62:03"       -> 3723 (MM:SS)
        """
        if not raw:
            return 0

        # Plain integer (seconds)
        if raw.isdigit():
            return int(raw)

        # Colon-separated
        parts = raw.split(":")
        try:
            if len(parts) == 3:
                h, m, s = int(parts[0]), int(parts[1]), int(parts[2])
                return h * 3600 + m * 60 + s
            if len(parts) == 2:
                m, s = int(parts[0]), int(parts[1])
                return m * 60 + s
        except ValueError:
            pass

        # Try as float seconds
        try:
            return int(float(raw))
        except ValueError:
            return 0

    @staticmethod
    def _safe_float(raw: str) -> float | None:
        if not raw:
            return None
        try:
            val = float(raw.replace(",", ""))
            return val if val != 0 else None
        except ValueError:
            return None

    @staticmethod
    def _safe_int(raw: str) -> int | None:
        f = StravaArchiveParser._safe_float(raw)
        return int(f) if f is not None else None
