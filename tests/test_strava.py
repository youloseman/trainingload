"""Tests for the Strava bulk-export archive parser."""

import csv
import io
import zipfile
from datetime import datetime

import pytest

from trainingload.strava import (
    SportType,
    StravaArchiveParser,
    map_sport_type,
)

COLUMNS = [
    "Activity ID", "Activity Date", "Activity Name", "Activity Type",
    "Elapsed Time", "Distance", "Moving Time", "Average Heart Rate",
    "Max Heart Rate", "Average Watts", "Weighted Average Watts",
    "Elevation Gain", "Average Speed",
]


def _csv(rows: list[list]) -> str:
    """Build activities.csv text from a list of row value-lists."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(COLUMNS)
    for row in rows:
        writer.writerow(row)
    return out.getvalue()


def _zip(csv_text: str, name: str = "activities.csv") -> io.BytesIO:
    """Build an in-memory ZIP containing a single CSV entry."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(name, csv_text)
    buf.seek(0)
    return buf


def test_parse_basic_run_row():
    csv_text = _csv([
        [123, "Oct 1, 2023, 7:30:00 AM", "Morning Run", "Run",
         3600, 10000, 3600, 150, 170, "", "", 50, 2.78],
    ])
    parser = StravaArchiveParser()
    activities = parser.parse_activities_csv(csv_text)
    assert len(activities) == 1
    a = activities[0]
    assert a.strava_id == 123
    assert a.sport_type == SportType.RUN
    assert a.sport_type == "run"
    assert a.original_sport_type == "Run"
    assert a.distance_km == 10.0  # 10000 m -> 10 km
    assert a.duration_seconds == 3600
    assert a.avg_hr == 150
    assert a.max_hr == 170
    assert isinstance(a.date, datetime)
    assert a.date.year == 2023


def test_parse_zip_from_stream():
    csv_text = _csv([
        [456, "2023-10-02 06:00:00", "Pool Swim", "Pool Swimming",
         1800, 2000, 1800, "", "", "", "", "", 1.11],
    ])
    parser = StravaArchiveParser()
    meta = parser.parse_zip(_zip(csv_text))
    assert meta.total_activities == 1
    assert meta.sports_breakdown == {"swim": 1}
    assert meta.date_range is not None


def test_parse_zip_activities_returns_records():
    csv_text = _csv([
        [456, "2023-10-02 06:00:00", "Pool Swim", "Pool Swimming",
         1800, 2000, 1800, "", "", "", "", "", 1.11],
    ])
    parser = StravaArchiveParser()
    activities = parser.parse_zip_activities(_zip(csv_text))
    assert len(activities) == 1
    assert activities[0].sport_type == SportType.SWIM


def test_duration_hms_parsing():
    csv_text = _csv([
        [789, "2023-10-03 06:00:00", "Long Ride", "Ride",
         "1:02:03", 30000, "1:02:03", "", "", 180, 190, 300, 29.0],
    ])
    parser = StravaArchiveParser()
    a = parser.parse_activities_csv(csv_text)[0]
    assert a.duration_seconds == 3723  # 1h 2m 3s
    assert a.sport_type == SportType.BIKE
    assert a.avg_watts == 180


def test_rows_with_bad_data_are_skipped():
    csv_text = _csv([
        ["", "", "", "", "", "", "", "", "", "", "", "", ""],  # empty id -> skip
        [999, "2023-10-04 06:00:00", "Walk", "Walk",
         0, 0, 0, "", "", "", "", "", ""],                      # zero duration -> skip
        [1000, "2023-10-05 06:00:00", "Good Run", "Run",
         1800, 5000, 1800, "", "", "", "", "", ""],             # valid
    ])
    parser = StravaArchiveParser()
    activities = parser.parse_activities_csv(csv_text)
    assert len(activities) == 1
    assert activities[0].strava_id == 1000


def test_missing_activities_csv_raises():
    parser = StravaArchiveParser()
    with pytest.raises(ValueError):
        parser.parse_zip(_zip("irrelevant", name="other.csv"))


def test_invalid_zip_raises():
    parser = StravaArchiveParser()
    with pytest.raises(ValueError):
        parser.parse_zip(io.BytesIO(b"not a zip file"))


def test_map_sport_type_fallback():
    assert map_sport_type("Run") == SportType.RUN
    assert map_sport_type("Trail Running") == SportType.RUN
    assert map_sport_type("Kitesurf") == SportType.OTHER
