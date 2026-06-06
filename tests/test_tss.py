"""Tests for TSS (Training Stress Score) calculator."""

import pytest

from trainingload.tss import (
    TrainingZones,
    TSSCalculator,
    format_pace,
    parse_pace,
)


class TestParsePace:
    """Tests for pace string parsing."""

    def test_parse_pace_valid_minutes_seconds(self):
        """Parse standard pace format."""
        assert parse_pace("5:30") == 330  # 5 min 30 sec

    def test_parse_pace_even_minutes(self):
        """Parse pace with zero seconds."""
        assert parse_pace("6:00") == 360

    def test_parse_pace_single_digit_seconds(self):
        """Parse pace with single digit seconds."""
        assert parse_pace("4:05") == 245

    def test_parse_pace_empty_string(self):
        """Return 0 for empty string."""
        assert parse_pace("") == 0

    def test_parse_pace_invalid_format(self):
        """Return 0 for invalid format."""
        assert parse_pace("invalid") == 0

    def test_parse_pace_single_number(self):
        """Return 0 for single number without colon."""
        assert parse_pace("530") == 0


class TestFormatPace:
    """Tests for pace formatting."""

    def test_format_pace_standard(self):
        """Format seconds to pace string."""
        assert format_pace(330) == "5:30"

    def test_format_pace_even_minutes(self):
        """Format pace with zero seconds."""
        assert format_pace(360) == "6:00"

    def test_format_pace_single_digit_seconds(self):
        """Format pace with single digit seconds padded."""
        assert format_pace(245) == "4:05"

    def test_format_pace_zero(self):
        """Return 0:00 for zero."""
        assert format_pace(0) == "0:00"

    def test_format_pace_negative(self):
        """Return 0:00 for negative value."""
        assert format_pace(-100) == "0:00"


class TestBikeTSS:
    """Tests for cycling TSS calculation."""

    def test_calculate_bike_tss_with_normalized_power(self):
        """Calculate TSS using normalized power and FTP."""
        # 1 hour at NP = 200W, FTP = 250W
        # IF = 200/250 = 0.8
        # TSS = (3600 * 200 * 0.8) / (250 * 3600) * 100 = 64
        tss = TSSCalculator.calculate_bike_tss(
            duration_seconds=3600,
            normalized_power=200,
            ftp=250,
        )
        assert tss == 64.0

    def test_calculate_bike_tss_prefers_normalized_over_average(self):
        """Normalized power should be preferred over average power."""
        tss_np = TSSCalculator.calculate_bike_tss(
            duration_seconds=3600,
            normalized_power=220,
            average_power=200,
            ftp=250,
        )
        # Should use NP=220, not avg=200
        # IF = 220/250 = 0.88
        # TSS = (3600 * 220 * 0.88) / (250 * 3600) * 100 = 77.4
        assert tss_np == 77.4

    def test_calculate_bike_tss_with_average_power_fallback(self):
        """Fall back to average power when NP is not available."""
        tss = TSSCalculator.calculate_bike_tss(
            duration_seconds=3600,
            average_power=200,
            ftp=250,
        )
        assert tss == 64.0

    def test_calculate_bike_tss_threshold_ride(self):
        """TSS = 100 for 1 hour at FTP."""
        tss = TSSCalculator.calculate_bike_tss(
            duration_seconds=3600,
            normalized_power=250,
            ftp=250,
        )
        assert tss == 100.0

    def test_calculate_bike_tss_half_hour_threshold(self):
        """TSS = 50 for 30 min at FTP."""
        tss = TSSCalculator.calculate_bike_tss(
            duration_seconds=1800,
            normalized_power=250,
            ftp=250,
        )
        assert tss == 50.0

    def test_calculate_bike_tss_above_threshold(self):
        """Calculate TSS for above threshold effort."""
        # 30 min at 275W, FTP = 250W
        # IF = 275/250 = 1.1
        # TSS = (1800 * 275 * 1.1) / (250 * 3600) * 100 = 60.5
        tss = TSSCalculator.calculate_bike_tss(
            duration_seconds=1800,
            normalized_power=275,
            ftp=250,
        )
        assert tss == 60.5

    def test_calculate_bike_tss_no_ftp_returns_none(self):
        """Return None when FTP is not available."""
        tss = TSSCalculator.calculate_bike_tss(
            duration_seconds=3600,
            normalized_power=200,
            ftp=None,
        )
        assert tss is None

    def test_calculate_bike_tss_zero_ftp_returns_none(self):
        """Return None when FTP is zero."""
        tss = TSSCalculator.calculate_bike_tss(
            duration_seconds=3600,
            normalized_power=200,
            ftp=0,
        )
        assert tss is None

    def test_calculate_bike_tss_no_power_returns_none(self):
        """Return None when no power data is available."""
        tss = TSSCalculator.calculate_bike_tss(
            duration_seconds=3600,
            ftp=250,
        )
        assert tss is None

    def test_calculate_bike_tss_zero_power_returns_none(self):
        """Return None when power is zero."""
        tss = TSSCalculator.calculate_bike_tss(
            duration_seconds=3600,
            normalized_power=0,
            ftp=250,
        )
        assert tss is None


class TestRunTSS:
    """Tests for running TSS calculation."""

    def test_calculate_run_tss_with_pace(self):
        """Calculate TSS using pace data."""
        # 1 hour run, 10km, threshold pace = 5:00/km (300s)
        # Actual pace = 3600 / 10 = 360 s/km (6:00/km)
        # IF = 300/360 = 0.833
        # TSS = (3600 * 0.833^2) / 3600 * 100 = 69.4
        tss = TSSCalculator.calculate_run_tss(
            duration_seconds=3600,
            distance_meters=10000,
            threshold_pace_seconds=300,
        )
        assert tss == 69.4

    def test_calculate_run_tss_at_threshold_pace(self):
        """TSS = 100 for 1 hour at threshold pace."""
        # 1 hour at exactly threshold pace
        # IF = 1.0
        # TSS = (3600 * 1^2) / 3600 * 100 = 100
        tss = TSSCalculator.calculate_run_tss(
            duration_seconds=3600,
            distance_meters=12000,  # 12km at 5:00/km = 1 hour
            threshold_pace_seconds=300,
        )
        assert tss == 100.0

    def test_calculate_run_tss_faster_than_threshold(self):
        """Calculate TSS for faster than threshold pace."""
        # 30 min, 6km = 5:00/km pace, threshold = 6:00/km (360s)
        # IF = 360/300 = 1.2
        # TSS = (1800 * 1.2^2) / 3600 * 100 = 72.0
        tss = TSSCalculator.calculate_run_tss(
            duration_seconds=1800,
            distance_meters=6000,
            threshold_pace_seconds=360,
        )
        assert tss == 72.0

    def test_calculate_run_tss_caps_intensity_factor(self):
        """Intensity factor should be capped at 1.5."""
        # Very fast pace that would give IF > 1.5
        tss = TSSCalculator.calculate_run_tss(
            duration_seconds=1800,
            distance_meters=10000,  # 3:00/km pace - unrealistic
            threshold_pace_seconds=360,
        )
        # Should be capped
        # TSS = (1800 * 1.5^2) / 3600 * 100 = 112.5
        assert tss == 112.5

    def test_calculate_run_tss_with_hr_fallback(self):
        """Fall back to HR-based calculation when pace unavailable."""
        tss = TSSCalculator.calculate_run_tss(
            duration_seconds=3600,
            avg_hr=150,
            hr_threshold=165,
            hr_max=185,
        )
        assert tss is not None
        assert isinstance(tss, float)
        assert tss > 0

    def test_calculate_run_tss_duration_estimate_fallback(self):
        """Fall back to duration estimate when no data available."""
        tss = TSSCalculator.calculate_run_tss(duration_seconds=3600)
        # 1 hour at ~60 TSS/hour
        assert tss == 60.0


class TestSwimTSS:
    """Tests for swimming TSS calculation."""

    def test_calculate_swim_tss_with_css(self):
        """Calculate TSS using CSS and pace."""
        # 1 hour swim, 3000m, CSS = 1:30/100m (90s)
        # Actual pace = 3600 / 30 = 120 s/100m (2:00/100m)
        # IF = 90/120 = 0.75
        # TSS = (3600 * 0.75^3) / 3600 * 100 = 42.2
        tss = TSSCalculator.calculate_swim_tss(
            duration_seconds=3600,
            distance_meters=3000,
            css_seconds_per_100m=90,
        )
        assert tss == 42.2

    def test_calculate_swim_tss_at_css(self):
        """Calculate TSS at CSS pace."""
        # Swimming at exactly CSS: IF = 1.0
        # TSS = (3600 * 1^3) / 3600 * 100 = 100
        tss = TSSCalculator.calculate_swim_tss(
            duration_seconds=3600,
            distance_meters=4000,  # 4km at 1:30/100m = 1 hour
            css_seconds_per_100m=90,
        )
        assert tss == 100.0

    def test_calculate_swim_tss_caps_intensity(self):
        """Intensity factor should be capped at 1.05 to prevent CSS-cube blow-ups."""
        # Very fast recorded pace (often a data artefact: undercounted distance,
        # or moving_time excluding wall rest).
        tss = TSSCalculator.calculate_swim_tss(
            duration_seconds=1800,
            distance_meters=3000,  # 1:00/100m - very fast
            css_seconds_per_100m=120,
        )
        # IF would be 120/60 = 2.0, but capped to 1.05.
        # TSS = (1800 * 1.05^3) / 3600 * 100 = 57.88 -> 57.9
        assert tss == 57.9

    def test_calculate_swim_tss_duration_fallback(self):
        """Fall back to duration estimate when no CSS."""
        tss = TSSCalculator.calculate_swim_tss(duration_seconds=3600)
        # 1 hour at ~50 TSS/hour for swimming
        assert tss == 50.0

    def test_calculate_swim_tss_no_distance(self):
        """Fall back when distance is missing."""
        tss = TSSCalculator.calculate_swim_tss(
            duration_seconds=3600,
            css_seconds_per_100m=90,
        )
        assert tss == 50.0

    def test_calculate_swim_tss_from_zones_basic(self):
        """Zone-based TSS uses the same per-zone rates as the plan builder."""
        # 10 min Z1 (warmup) + 30 min Z2 (steady) + 6 min Z4 (intervals)
        # Expected: (600/3600)*30 + (1800/3600)*50 + (360/3600)*85
        #         = 5.0 + 25.0 + 8.5 = 38.5
        tss = TSSCalculator.calculate_swim_tss_from_zones({
            "z1": 600, "z2": 1800, "z3": 0, "z4": 360, "z5": 0,
        })
        assert tss == 38.5

    def test_calculate_swim_tss_from_zones_empty_returns_none(self):
        """No zone data -> returns None (caller falls back)."""
        assert TSSCalculator.calculate_swim_tss_from_zones(None) is None
        assert TSSCalculator.calculate_swim_tss_from_zones({}) is None
        assert TSSCalculator.calculate_swim_tss_from_zones(
            {"z1": 0, "z2": 0, "z3": 0}
        ) is None

    def test_calculate_swim_tss_prefers_pace_zones_over_css(self):
        """When pace_zones are present, the CSS-cube path is bypassed."""
        tss = TSSCalculator.calculate_swim_tss(
            duration_seconds=2760,    # 46 minutes
            distance_meters=2200,     # would imply IF~0.96 with CSS=120
            css_seconds_per_100m=120,
            pace_zones={"z1": 300, "z2": 2160, "z3": 300, "z4": 0, "z5": 0},
        )
        # Zone-based: (300/3600)*30 + (2160/3600)*50 + (300/3600)*70
        #           = 2.5 + 30 + 5.83 = 38.3
        assert tss == 38.3


class TestStrengthTSS:
    """Tests for strength training TSS calculation."""

    def test_calculate_strength_tss_moderate(self):
        """Calculate TSS for moderate strength session."""
        tss = TSSCalculator.calculate_strength_tss(
            duration_seconds=3600,
            intensity="moderate",
        )
        assert tss == 50.0

    def test_calculate_strength_tss_easy(self):
        """Calculate TSS for easy session."""
        tss = TSSCalculator.calculate_strength_tss(
            duration_seconds=3600,
            intensity="easy",
        )
        assert tss == 30.0

    def test_calculate_strength_tss_hard(self):
        """Calculate TSS for hard session."""
        tss = TSSCalculator.calculate_strength_tss(
            duration_seconds=3600,
            intensity="hard",
        )
        assert tss == 70.0

    def test_calculate_strength_tss_very_hard(self):
        """Calculate TSS for very hard session."""
        tss = TSSCalculator.calculate_strength_tss(
            duration_seconds=3600,
            intensity="very_hard",
        )
        assert tss == 90.0

    def test_calculate_strength_tss_unknown_intensity(self):
        """Default to moderate for unknown intensity."""
        tss = TSSCalculator.calculate_strength_tss(
            duration_seconds=3600,
            intensity="unknown",
        )
        assert tss == 50.0

    def test_calculate_strength_tss_half_hour(self):
        """Calculate TSS for 30 min session."""
        tss = TSSCalculator.calculate_strength_tss(
            duration_seconds=1800,
            intensity="moderate",
        )
        assert tss == 25.0


class TestEstimateTSS:
    """Tests for the main estimate_tss function."""

    @pytest.fixture
    def training_zones(self):
        """Create training zones for testing."""
        return TrainingZones(
            swim_css=90,
            bike_ftp=250,
            run_threshold_pace=300,
            hr_max=185,
            hr_threshold=165,
        )

    def test_estimate_tss_bike_with_power(self, training_zones):
        """Estimate bike TSS using power data."""
        tss = TSSCalculator.estimate_tss(
            sport_type="bike",
            duration_seconds=3600,
            normalized_power=200,
            zones=training_zones,
        )
        assert tss == 64.0

    def test_estimate_tss_bike_with_hr_fallback(self, training_zones):
        """Fall back to HR when power unavailable for bike."""
        tss = TSSCalculator.estimate_tss(
            sport_type="bike",
            duration_seconds=3600,
            avg_hr=150,
            zones=training_zones,
        )
        assert tss is not None
        assert tss > 0

    def test_estimate_tss_bike_duration_fallback(self):
        """Fall back to duration estimate for bike."""
        tss = TSSCalculator.estimate_tss(
            sport_type="bike",
            duration_seconds=3600,
        )
        # ~55 TSS/hour for Z2 riding
        assert tss == 55.0

    def test_estimate_tss_run_with_pace(self, training_zones):
        """Estimate run TSS using pace data."""
        tss = TSSCalculator.estimate_tss(
            sport_type="run",
            duration_seconds=3600,
            distance_meters=10000,
            zones=training_zones,
        )
        assert tss == 69.4

    def test_estimate_tss_swim_with_css(self, training_zones):
        """Estimate swim TSS using CSS."""
        tss = TSSCalculator.estimate_tss(
            sport_type="swim",
            duration_seconds=3600,
            distance_meters=3000,
            zones=training_zones,
        )
        assert tss == 42.2

    def test_estimate_tss_strength(self):
        """Estimate strength TSS."""
        tss = TSSCalculator.estimate_tss(
            sport_type="strength",
            duration_seconds=3600,
        )
        assert tss == 50.0

    def test_estimate_tss_other_sport_no_hr(self):
        """Estimate TSS for other sports without HR data."""
        tss = TSSCalculator.estimate_tss(
            sport_type="other",
            duration_seconds=3600,
        )
        # ~40 TSS/hour for generic activities when no HR available
        assert tss == 40.0

    def test_estimate_tss_other_sport_with_hr(self):
        """Estimate TSS for other sports (e.g. ski) using HR data."""
        zones = TrainingZones(hr_max=190, hr_threshold=170)
        tss = TSSCalculator.estimate_tss(
            sport_type="other",
            duration_seconds=3600,
            avg_hr=156,
            zones=zones,
        )
        # HR-based TSS should be significantly higher than 40
        assert tss > 60
        assert tss < 120

    def test_estimate_tss_without_zones(self):
        """Estimate TSS when no zones provided."""
        tss = TSSCalculator.estimate_tss(
            sport_type="bike",
            duration_seconds=3600,
        )
        assert tss is not None


class TestExplainTSSCalculation:
    """Tests for TSS calculation explanation."""

    @pytest.fixture
    def training_zones(self):
        """Create training zones for testing."""
        return TrainingZones(
            swim_css=90,
            bike_ftp=250,
            run_threshold_pace=300,
            hr_max=185,
            hr_threshold=165,
        )

    def test_explain_bike_power_method(self, training_zones):
        """Explain bike TSS calculated with power."""
        result = TSSCalculator.explain_tss_calculation(
            sport_type="bike",
            duration_seconds=3600,
            tss=64.0,
            normalized_power=200,
            zones=training_zones,
        )
        assert result["method"] == "power"
        assert result["intensity_factor"] == 0.8
        assert "FTP" in result["formula"]
        assert result["inputs"]["ftp"] == 250
        assert result["inputs"]["power_used"] == 200

    def test_explain_bike_hr_method(self, training_zones):
        """Explain bike TSS calculated with heart rate."""
        result = TSSCalculator.explain_tss_calculation(
            sport_type="bike",
            duration_seconds=3600,
            tss=70.0,
            avg_hr=150,
            zones=training_zones,
        )
        assert result["method"] == "heart_rate"
        assert "hrIF" in result["formula"]
        assert result["inputs"]["avg_hr"] == 150

    def test_explain_bike_duration_estimate(self):
        """Explain bike TSS estimated from duration."""
        result = TSSCalculator.explain_tss_calculation(
            sport_type="bike",
            duration_seconds=3600,
            tss=55.0,
        )
        assert result["method"] == "duration_estimate"
        assert result["inputs"]["tss_per_hour"] == 55

    def test_explain_run_pace_method(self, training_zones):
        """Explain run TSS calculated with pace."""
        result = TSSCalculator.explain_tss_calculation(
            sport_type="run",
            duration_seconds=3600,
            tss=69.4,
            distance_meters=10000,
            zones=training_zones,
        )
        assert result["method"] == "pace"
        assert "rTSS" in result["formula"]
        assert result["inputs"]["threshold_pace_sec_per_km"] == 300
        assert result["inputs"]["actual_pace_sec_per_km"] == 360.0

    def test_explain_swim_css_method(self, training_zones):
        """Explain swim TSS calculated with CSS."""
        result = TSSCalculator.explain_tss_calculation(
            sport_type="swim",
            duration_seconds=3600,
            tss=42.2,
            distance_meters=3000,
            zones=training_zones,
        )
        assert result["method"] == "css_pace"
        assert "sTSS" in result["formula"]
        assert "IF³" in result["formula"]  # Swimming uses cube
        assert result["inputs"]["css_sec_per_100m"] == 90

    def test_explain_strength_method(self):
        """Explain strength TSS calculation."""
        result = TSSCalculator.explain_tss_calculation(
            sport_type="strength",
            duration_seconds=3600,
            tss=50.0,
        )
        assert result["method"] == "duration_estimate"
        assert result["inputs"]["tss_per_hour"] == 50

    def test_explain_other_sport_no_hr(self):
        """Explain TSS for other sports without HR."""
        result = TSSCalculator.explain_tss_calculation(
            sport_type="yoga",
            duration_seconds=3600,
            tss=40.0,
        )
        assert result["method"] == "duration_estimate"
        assert result["inputs"]["tss_per_hour"] == 40

    def test_explain_other_sport_with_hr(self):
        """Explain TSS for other sports with HR data."""
        zones = TrainingZones(hr_max=190, hr_threshold=170)
        result = TSSCalculator.explain_tss_calculation(
            sport_type="ski",
            duration_seconds=3600,
            tss=75.0,
            avg_hr=156,
            zones=zones,
        )
        assert result["method"] == "heart_rate"
        assert result["intensity_factor"] is not None
        assert result["inputs"]["avg_hr"] == 156

    def test_explain_includes_result(self, training_zones):
        """Explanation includes the TSS result."""
        result = TSSCalculator.explain_tss_calculation(
            sport_type="bike",
            duration_seconds=3600,
            tss=64.0,
            normalized_power=200,
            zones=training_zones,
        )
        assert result["result"] == 64.0


class TestHRTSS:
    """Tests for heart rate based TSS calculation."""

    def test_hr_tss_at_threshold(self):
        """TSS = 100 for 1 hour at threshold HR."""
        tss = TSSCalculator._calculate_hr_tss(
            duration_seconds=3600,
            avg_hr=165,
            hr_threshold=165,
            hr_max=185,
        )
        assert tss == 100.0

    def test_hr_tss_below_threshold(self):
        """TSS < 100 for 1 hour below threshold HR."""
        tss = TSSCalculator._calculate_hr_tss(
            duration_seconds=3600,
            avg_hr=150,
            hr_threshold=165,
            hr_max=185,
        )
        assert tss < 100.0
        assert tss > 0

    def test_hr_tss_above_threshold(self):
        """TSS > 100 for 1 hour above threshold HR."""
        tss = TSSCalculator._calculate_hr_tss(
            duration_seconds=3600,
            avg_hr=175,
            hr_threshold=165,
            hr_max=185,
        )
        assert tss > 100.0

    def test_hr_tss_caps_at_1_5(self):
        """HR intensity factor should be capped."""
        tss = TSSCalculator._calculate_hr_tss(
            duration_seconds=3600,
            avg_hr=185,  # At max HR
            hr_threshold=130,  # Low threshold
            hr_max=185,
        )
        # Should be capped, not unreasonably high
        assert tss <= 225.0  # 1.5^2 * 100


class TestTrainingZones:
    """Tests for TrainingZones dataclass."""

    def test_training_zones_defaults(self):
        """TrainingZones should have None defaults."""
        zones = TrainingZones()
        assert zones.swim_css is None
        assert zones.bike_ftp is None
        assert zones.run_threshold_pace is None
        assert zones.hr_max is None
        assert zones.hr_threshold is None

    def test_training_zones_with_values(self):
        """TrainingZones accepts values."""
        zones = TrainingZones(
            swim_css=90,
            bike_ftp=250,
            run_threshold_pace=300,
            hr_max=185,
            hr_threshold=165,
        )
        assert zones.swim_css == 90
        assert zones.bike_ftp == 250
        assert zones.run_threshold_pace == 300
        assert zones.hr_max == 185
        assert zones.hr_threshold == 165
