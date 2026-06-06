"""TSS (Training Stress Score) calculation service."""

from dataclasses import dataclass
from typing import Literal

# Per-zone TSS rate (TSS earned per 1 hour spent in zone). Mirrors the
# ZONE_TSS_PER_HOUR table used by the plan builder so that planned and
# actual TSS use the same model when zone-distribution data is available.
ZONE_TSS_PER_HOUR = {
    "z1": 30,
    "z2": 50,
    "z3": 70,
    "z4": 85,
    "z5": 100,
}


@dataclass
class TrainingZones:
    """Athlete training zones."""

    # Swimming CSS (Critical Swim Speed) in seconds per 100m
    swim_css: float | None = None

    # Cycling FTP (Functional Threshold Power) in watts
    bike_ftp: int | None = None

    # Running threshold pace in seconds per km
    run_threshold_pace: float | None = None

    # Heart rate zones
    hr_max: int | None = None
    hr_threshold: int | None = None  # LTHR


def parse_pace(pace_str: str) -> float:
    """Parse pace string (mm:ss) to seconds.

    Args:
        pace_str: Pace like "5:30" (5 min 30 sec per km)

    Returns:
        Total seconds
    """
    if not pace_str:
        return 0

    parts = pace_str.split(":")
    if len(parts) == 2:
        return int(parts[0]) * 60 + int(parts[1])
    return 0


def format_pace(seconds: float) -> str:
    """Format seconds to pace string (mm:ss)."""
    if seconds <= 0:
        return "0:00"
    minutes = int(seconds // 60)
    secs = int(seconds % 60)
    return f"{minutes}:{secs:02d}"


class TSSCalculator:
    """Calculator for Training Stress Score across different sports."""

    @staticmethod
    def calculate_bike_tss(
        duration_seconds: int,
        normalized_power: int | None = None,
        average_power: int | None = None,
        ftp: int | None = None,
    ) -> float | None:
        """Calculate cycling TSS using power data.

        TSS = (duration_seconds * NP * IF) / (FTP * 3600) * 100

        Where:
            - NP = Normalized Power
            - IF = Intensity Factor = NP / FTP
            - FTP = Functional Threshold Power

        Args:
            duration_seconds: Activity duration in seconds
            normalized_power: Normalized power (preferred) in watts
            average_power: Average power (fallback) in watts
            ftp: Athlete's FTP in watts

        Returns:
            TSS value or None if cannot calculate
        """
        if ftp is None or ftp <= 0:
            return None

        # Use NP if available, otherwise use average power
        power = normalized_power or average_power
        if power is None or power <= 0:
            return None

        # Calculate Intensity Factor
        intensity_factor = power / ftp

        # Calculate TSS
        tss = (duration_seconds * power * intensity_factor) / (ftp * 3600) * 100

        return round(tss, 1)

    @staticmethod
    def calculate_run_tss(
        duration_seconds: int,
        distance_meters: float | None = None,
        avg_hr: int | None = None,
        threshold_pace_seconds: float | None = None,
        hr_threshold: int | None = None,
        hr_max: int | None = None,
    ) -> float | None:
        """Calculate running TSS using pace or heart rate.

        rTSS (pace-based):
            NGP = Normalized Graded Pace
            IF = threshold_pace / actual_pace (inverted because faster = higher intensity)
            rTSS = (duration * IF^2) / 3600 * 100

        hrTSS (HR-based fallback):
            TRIMP-based calculation using HR reserve
        """
        # Try pace-based calculation first
        if (
            distance_meters
            and distance_meters > 0
            and threshold_pace_seconds
            and threshold_pace_seconds > 0
        ):
            # Calculate actual pace (seconds per km)
            distance_km = distance_meters / 1000
            actual_pace = duration_seconds / distance_km

            if actual_pace > 0:
                # Intensity Factor (threshold/actual - faster pace = higher IF)
                intensity_factor = threshold_pace_seconds / actual_pace

                # Cap IF at reasonable values
                intensity_factor = min(intensity_factor, 1.5)

                # Calculate rTSS
                tss = (duration_seconds * (intensity_factor ** 2)) / 3600 * 100
                return round(tss, 1)

        # Fall back to HR-based calculation
        if avg_hr and hr_threshold and hr_max and hr_max > hr_threshold:
            return TSSCalculator._calculate_hr_tss(
                duration_seconds, avg_hr, hr_threshold, hr_max
            )

        # Last resort: estimate from duration (assuming moderate intensity)
        # Rough estimate: 60 TSS per hour at moderate intensity
        return round((duration_seconds / 3600) * 60, 1)

    @staticmethod
    def calculate_swim_tss_from_zones(
        pace_zones: dict[str, int] | None,
    ) -> float | None:
        """Calculate swim TSS from a Strava pace-zone distribution.

        Uses the same per-zone TSS rate as the plan builder, which makes
        actual TSS directly comparable to planned TSS for swims that have
        a Strava-supplied time-in-zone breakdown.
        """
        if not pace_zones:
            return None
        total_seconds = sum(int(v) for v in pace_zones.values() if v)
        if total_seconds <= 0:
            return None

        total_tss = 0.0
        for key, seconds in pace_zones.items():
            if not seconds:
                continue
            rate = ZONE_TSS_PER_HOUR.get(str(key).lower(), 50)
            total_tss += (int(seconds) / 3600) * rate
        return round(total_tss, 1)

    @staticmethod
    def calculate_swim_tss(
        duration_seconds: int,
        distance_meters: float | None = None,
        css_seconds_per_100m: float | None = None,
        pace_zones: dict[str, int] | None = None,
    ) -> float | None:
        """Calculate swimming TSS.

        Preference order:
            1. Strava pace-zone distribution (if available) — same model as
               planned TSS, immune to CSS calibration drift.
            2. CSS-based cubic formula: sTSS = (duration × IF³) / 3600 × 100
               where IF = CSS / actual_pace per 100m, capped at 1.05.
            3. Duration estimate at ~50 TSS/hr.
        """
        zone_tss = TSSCalculator.calculate_swim_tss_from_zones(pace_zones)
        if zone_tss is not None:
            return zone_tss

        if (
            distance_meters is None
            or distance_meters <= 0
            or css_seconds_per_100m is None
            or css_seconds_per_100m <= 0
        ):
            # Estimate from duration (assuming moderate intensity)
            # Swimming is typically ~50 TSS per hour at moderate pace
            return round((duration_seconds / 3600) * 50, 1)

        # Calculate actual pace (seconds per 100m)
        distance_100m = distance_meters / 100
        actual_pace = duration_seconds / distance_100m

        if actual_pace <= 0:
            return None

        # Intensity Factor — cap at 1.05 for swim (cubic formula amplifies
        # tiny CSS calibration errors; sustained IF > 1.05 over a full session
        # is implausible and almost always a data artefact).
        intensity_factor = css_seconds_per_100m / actual_pace
        intensity_factor = min(intensity_factor, 1.05)

        # Calculate sTSS (using cube for swimming)
        tss = (duration_seconds * (intensity_factor ** 3)) / 3600 * 100
        return round(tss, 1)

    @staticmethod
    def _calculate_hr_tss(
        duration_seconds: int,
        avg_hr: int,
        hr_threshold: int,
        hr_max: int,
    ) -> float:
        """Calculate TSS from heart rate using TRIMP-like method.

        hrTSS = (duration * hrIF^2) / 3600 * 100
        Where hrIF = (avg_hr - hr_rest) / (hr_threshold - hr_rest)

        Simplified version assuming hr_rest = hr_max * 0.5
        """
        # Estimate resting HR
        hr_rest = int(hr_max * 0.4)

        # Heart Rate Reserve for threshold
        hr_reserve_threshold = hr_threshold - hr_rest
        if hr_reserve_threshold <= 0:
            hr_reserve_threshold = 1

        # Heart Rate Reserve for actual
        hr_reserve_actual = avg_hr - hr_rest
        if hr_reserve_actual <= 0:
            hr_reserve_actual = 1

        # HR Intensity Factor
        hr_if = hr_reserve_actual / hr_reserve_threshold
        hr_if = min(hr_if, 1.5)  # Cap at reasonable value

        # Calculate hrTSS
        tss = (duration_seconds * (hr_if ** 2)) / 3600 * 100
        return round(tss, 1)

    @staticmethod
    def calculate_strength_tss(duration_seconds: int, intensity: str = "moderate") -> float:
        """Calculate TSS for strength training.

        Strength training TSS is estimated based on duration and perceived intensity.
        """
        # TSS per hour based on intensity
        tss_per_hour = {
            "easy": 30,
            "moderate": 50,
            "hard": 70,
            "very_hard": 90,
        }

        hourly_tss = tss_per_hour.get(intensity, 50)
        tss = (duration_seconds / 3600) * hourly_tss
        return round(tss, 1)

    @staticmethod
    def estimate_tss(
        sport_type: Literal["swim", "bike", "run", "strength", "other"],
        duration_seconds: int,
        distance_meters: float | None = None,
        avg_power: int | None = None,
        normalized_power: int | None = None,
        avg_hr: int | None = None,
        zones: TrainingZones | None = None,
        pace_zones: dict[str, int] | None = None,
    ) -> float:
        """Estimate TSS for any activity type.

        Uses available data to calculate the most accurate TSS possible.
        Falls back to duration-based estimates when data is missing.
        """
        if zones is None:
            zones = TrainingZones()

        if sport_type == "bike":
            tss = TSSCalculator.calculate_bike_tss(
                duration_seconds=duration_seconds,
                normalized_power=normalized_power,
                average_power=avg_power,
                ftp=zones.bike_ftp,
            )
            if tss is not None:
                return tss
            # Fallback: estimate from HR or duration
            if avg_hr and zones.hr_threshold and zones.hr_max:
                return TSSCalculator._calculate_hr_tss(
                    duration_seconds, avg_hr, zones.hr_threshold, zones.hr_max
                )
            # Duration-based estimate (assuming Z2 riding)
            return round((duration_seconds / 3600) * 55, 1)

        elif sport_type == "run":
            return TSSCalculator.calculate_run_tss(
                duration_seconds=duration_seconds,
                distance_meters=distance_meters,
                avg_hr=avg_hr,
                threshold_pace_seconds=zones.run_threshold_pace,
                hr_threshold=zones.hr_threshold,
                hr_max=zones.hr_max,
            ) or round((duration_seconds / 3600) * 60, 1)

        elif sport_type == "swim":
            return TSSCalculator.calculate_swim_tss(
                duration_seconds=duration_seconds,
                distance_meters=distance_meters,
                css_seconds_per_100m=zones.swim_css,
                pace_zones=pace_zones,
            ) or round((duration_seconds / 3600) * 50, 1)

        elif sport_type == "strength":
            return TSSCalculator.calculate_strength_tss(duration_seconds)

        else:
            # Other activities (ski, hike, rowing, etc.) — use HR if available
            if avg_hr and zones.hr_threshold and zones.hr_max:
                return TSSCalculator._calculate_hr_tss(
                    duration_seconds, avg_hr, zones.hr_threshold, zones.hr_max
                )
            # Duration-based fallback
            return round((duration_seconds / 3600) * 40, 1)


    @staticmethod
    def explain_tss_calculation(
        sport_type: str,
        duration_seconds: int,
        tss: float | None,
        distance_meters: float | None = None,
        avg_power: int | None = None,
        normalized_power: int | None = None,
        avg_hr: int | None = None,
        zones: "TrainingZones | None" = None,
        pace_zones: dict[str, int] | None = None,
    ) -> dict:
        """Explain how TSS was calculated for a given activity.

        Returns a breakdown of the calculation method, inputs, formula, and IF.
        """
        if zones is None:
            zones = TrainingZones()

        result: dict = {
            "method": "duration_estimate",
            "inputs": {},
            "formula": "",
            "intensity_factor": None,
            "result": tss,
        }

        if sport_type == "bike":
            power = normalized_power or avg_power
            if power and zones.bike_ftp and zones.bike_ftp > 0:
                intensity_factor = round(power / zones.bike_ftp, 2)
                result["method"] = "power"
                result["inputs"] = {
                    "ftp": zones.bike_ftp,
                    "normalized_power": normalized_power,
                    "average_power": avg_power,
                    "power_used": power,
                    "duration_seconds": duration_seconds,
                }
                result["formula"] = "TSS = (duration × NP × IF) / (FTP × 3600) × 100"
                result["intensity_factor"] = intensity_factor
            elif avg_hr and zones.hr_threshold and zones.hr_max:
                hr_rest = int(zones.hr_max * 0.4)
                hr_reserve_threshold = max(zones.hr_threshold - hr_rest, 1)
                hr_reserve_actual = max(avg_hr - hr_rest, 1)
                intensity_factor = round(min(hr_reserve_actual / hr_reserve_threshold, 1.5), 2)
                result["method"] = "heart_rate"
                result["inputs"] = {
                    "avg_hr": avg_hr,
                    "hr_threshold": zones.hr_threshold,
                    "hr_max": zones.hr_max,
                    "duration_seconds": duration_seconds,
                }
                result["formula"] = "hrTSS = (duration × hrIF²) / 3600 × 100"
                result["intensity_factor"] = intensity_factor
            else:
                result["method"] = "duration_estimate"
                result["inputs"] = {"duration_seconds": duration_seconds, "tss_per_hour": 55}
                result["formula"] = "TSS ≈ duration_hours × 55 (Z2 estimate)"

        elif sport_type == "run":
            if (
                distance_meters and distance_meters > 0
                and zones.run_threshold_pace and zones.run_threshold_pace > 0
            ):
                distance_km = distance_meters / 1000
                actual_pace = duration_seconds / distance_km
                intensity_factor = round(min(zones.run_threshold_pace / actual_pace, 1.5), 2)
                result["method"] = "pace"
                result["inputs"] = {
                    "threshold_pace_sec_per_km": zones.run_threshold_pace,
                    "actual_pace_sec_per_km": round(actual_pace, 1),
                    "distance_km": round(distance_km, 2),
                    "duration_seconds": duration_seconds,
                }
                result["formula"] = "rTSS = (duration × IF²) / 3600 × 100"
                result["intensity_factor"] = intensity_factor
            elif avg_hr and zones.hr_threshold and zones.hr_max:
                hr_rest = int(zones.hr_max * 0.4)
                hr_reserve_threshold = max(zones.hr_threshold - hr_rest, 1)
                hr_reserve_actual = max(avg_hr - hr_rest, 1)
                intensity_factor = round(min(hr_reserve_actual / hr_reserve_threshold, 1.5), 2)
                result["method"] = "heart_rate"
                result["inputs"] = {
                    "avg_hr": avg_hr,
                    "hr_threshold": zones.hr_threshold,
                    "hr_max": zones.hr_max,
                    "duration_seconds": duration_seconds,
                }
                result["formula"] = "hrTSS = (duration × hrIF²) / 3600 × 100"
                result["intensity_factor"] = intensity_factor
            else:
                result["method"] = "duration_estimate"
                result["inputs"] = {"duration_seconds": duration_seconds, "tss_per_hour": 60}
                result["formula"] = "TSS ≈ duration_hours × 60 (moderate estimate)"

        elif sport_type == "swim":
            if pace_zones and any(int(v or 0) > 0 for v in pace_zones.values()):
                result["method"] = "pace_zones"
                result["inputs"] = {
                    "pace_zones": {k: int(v or 0) for k, v in pace_zones.items()},
                    "zone_tss_per_hour": ZONE_TSS_PER_HOUR,
                    "duration_seconds": duration_seconds,
                }
                result["formula"] = "TSS = Σ (time_in_zone_hours × zone_TSS_per_hour)"
            elif (
                distance_meters and distance_meters > 0
                and zones.swim_css and zones.swim_css > 0
            ):
                distance_100m = distance_meters / 100
                actual_pace = duration_seconds / distance_100m
                intensity_factor = round(min(zones.swim_css / actual_pace, 1.05), 2)
                result["method"] = "css_pace"
                result["inputs"] = {
                    "css_sec_per_100m": zones.swim_css,
                    "actual_pace_sec_per_100m": round(actual_pace, 1),
                    "distance_meters": distance_meters,
                    "duration_seconds": duration_seconds,
                }
                result["formula"] = "sTSS = (duration × IF³) / 3600 × 100"
                result["intensity_factor"] = intensity_factor
            else:
                result["method"] = "duration_estimate"
                result["inputs"] = {"duration_seconds": duration_seconds, "tss_per_hour": 50}
                result["formula"] = "TSS ≈ duration_hours × 50 (moderate estimate)"

        elif sport_type == "strength":
            result["method"] = "duration_estimate"
            result["inputs"] = {"duration_seconds": duration_seconds, "tss_per_hour": 50}
            result["formula"] = "TSS ≈ duration_hours × 50 (moderate intensity)"

        else:
            if avg_hr and zones.hr_threshold and zones.hr_max:
                hr_rest = int(zones.hr_max * 0.4)
                hr_reserve_threshold = max(zones.hr_threshold - hr_rest, 1)
                hr_reserve_actual = max(avg_hr - hr_rest, 1)
                intensity_factor = round(min(hr_reserve_actual / hr_reserve_threshold, 1.5), 2)
                result["method"] = "heart_rate"
                result["inputs"] = {
                    "avg_hr": avg_hr,
                    "hr_threshold": zones.hr_threshold,
                    "hr_max": zones.hr_max,
                    "duration_seconds": duration_seconds,
                }
                result["formula"] = "hrTSS = (duration x hrIF^2) / 3600 x 100"
                result["intensity_factor"] = intensity_factor
            else:
                result["method"] = "duration_estimate"
                result["inputs"] = {"duration_seconds": duration_seconds, "tss_per_hour": 40}
                result["formula"] = "TSS ~ duration_hours x 40 (generic estimate)"

        return result


# Singleton instance
tss_calculator = TSSCalculator()
