"""Tests for the PMC (CTL / ATL / TSB) calculator."""

from datetime import date, timedelta

import pytest

from trainingload.pmc import (
    PMCCalculator,
    aggregate_daily_tss,
    calculate_pmc,
    fitness_summary,
    interpret_tsb,
    recommend_training,
)


def test_single_day_from_cold_start():
    # One day of TSS=100 from zero:
    # ctl = 0 + (100-0)/42 = 2.38 -> 2.4
    # atl = 0 + (100-0)/7  = 14.29 -> 14.3
    # tsb = ctl - atl = -11.9
    d = date(2026, 1, 1)
    series = calculate_pmc({d: 100.0}, d, d)
    assert len(series) == 1
    assert series[0].ctl == 2.4
    assert series[0].atl == 14.3
    assert series[0].tsb == -11.9


def test_rest_days_filled_with_zero():
    start = date(2026, 1, 1)
    end = date(2026, 1, 5)
    series = calculate_pmc({start: 100.0}, start, end)
    assert [m.date for m in series] == [start + timedelta(days=i) for i in range(5)]
    # Both fitness and fatigue decay over the rest days; fatigue decays faster.
    assert series[-1].atl < series[0].atl
    assert series[-1].ctl < series[0].ctl


def test_steady_state_converges_to_load():
    # A constant daily TSS for a year: CTL and ATL both approach it, TSB -> 0.
    start = date(2025, 1, 1)
    end = date(2025, 12, 31)
    daily = {start + timedelta(days=i): 60.0 for i in range((end - start).days + 1)}
    series = calculate_pmc(daily, start, end)
    last = series[-1]
    assert abs(last.ctl - 60.0) < 1.0
    assert abs(last.atl - 60.0) < 0.5
    assert abs(last.tsb) < 1.0


def test_calculate_pmc_infers_range_from_keys():
    daily = {date(2026, 1, 1): 50.0, date(2026, 1, 3): 80.0}
    series = calculate_pmc(daily)
    assert series[0].date == date(2026, 1, 1)
    assert series[-1].date == date(2026, 1, 3)
    assert len(series) == 3  # 1st, 2nd (rest day), 3rd


def test_calculate_pmc_empty_requires_range():
    with pytest.raises(ValueError):
        calculate_pmc({})


def test_custom_time_constants():
    d = date(2026, 1, 1)
    calc = PMCCalculator(ctl_time_constant=10, atl_time_constant=3)
    series = calc.calculate_pmc({d: 30.0}, d, d)
    assert series[0].ctl == round(30.0 / 10, 1)
    assert series[0].atl == round(30.0 / 3, 1)


def test_continuity_via_initial_values():
    d = date(2026, 1, 1)
    # Seeding initial CTL/ATL continues a previous window.
    series = calculate_pmc({d: 0.0}, d, d, initial_ctl=50.0, initial_atl=50.0)
    # A rest day from 50/50: ctl = 50 - 50/42, atl = 50 - 50/7
    assert series[0].ctl == round(50.0 - 50.0 / 42, 1)
    assert series[0].atl == round(50.0 - 50.0 / 7, 1)


def test_aggregate_daily_tss_sums_and_skips_none():
    d1 = date(2026, 1, 1)
    d2 = date(2026, 1, 2)
    daily = aggregate_daily_tss([(d1, 40.0), (d1, 20.0), (d1, None), (d2, 10.0)])
    assert daily[d1] == 60.0
    assert daily[d2] == 10.0


def test_fitness_summary_basic():
    start = date(2025, 1, 1)
    end = date(2025, 6, 1)
    daily = {start + timedelta(days=i): 50.0 for i in range((end - start).days + 1)}
    summary = fitness_summary(daily)
    assert summary.date == end
    assert summary.ctl > 0
    # After months of steady 50 TSS/day the ramp rate is near zero.
    assert abs(summary.ramp_rate) < 2.0


def test_fitness_summary_empty_requires_as_of():
    with pytest.raises(ValueError):
        fitness_summary({})


def test_interpret_tsb_buckets():
    assert interpret_tsb(-40) == "very_fatigued"
    assert interpret_tsb(-25) == "fatigued"
    assert interpret_tsb(-15) == "slightly_fatigued"
    assert interpret_tsb(0) == "neutral"
    assert interpret_tsb(10) == "fresh"
    assert interpret_tsb(20) == "very_fresh"
    assert interpret_tsb(30) == "detraining"


def test_recommend_training_taper_vs_general():
    taper = recommend_training(-25, target_event_days=7)
    general = recommend_training(-25)
    assert taper != general
    assert "rest" in taper.lower() or "reduce" in taper.lower()


def test_calculator_static_aliases_match_module_functions():
    assert PMCCalculator.interpret_tsb(0) == interpret_tsb(0)
    assert PMCCalculator.recommend_training(10) == recommend_training(10)
