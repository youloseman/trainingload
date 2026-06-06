"""Performance Management Chart (PMC) — CTL / ATL / TSB from daily training load.

A pure, dependency-free implementation of the exponentially-weighted training-load
model popularised by the TrainingPeaks Performance Management Chart and by
Allen & Coggan's *Training and Racing with a Power Meter*:

- **CTL** (Chronic Training Load)  — 42-day EMA of daily TSS -> "fitness"
- **ATL** (Acute Training Load)     — 7-day EMA of daily TSS  -> "fatigue"
- **TSB** (Training Stress Balance) — CTL - ATL               -> "form"

EMA recurrence::

    value_today = value_yesterday + (tss_today - value_yesterday) / time_constant

Trademark note: "TSS", "CTL", "ATL" and "TSB" are used here descriptively to
refer to widely-documented training-load concepts. They are trademarks of
Peaksware, LLC (TrainingPeaks); this project is not affiliated with, nor
endorsed by, TrainingPeaks.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

CTL_TIME_CONSTANT = 42  # days — "fitness"
ATL_TIME_CONSTANT = 7   # days — "fatigue"


@dataclass
class PMCMetrics:
    """PMC values for a single day."""

    date: date
    tss: float
    ctl: float  # Chronic Training Load (fitness)
    atl: float  # Acute Training Load (fatigue)
    tsb: float  # Training Stress Balance (form)


@dataclass
class FitnessSummary:
    """Snapshot of current fitness / fatigue / form."""

    ctl: float
    atl: float
    tsb: float
    ramp_rate: float  # CTL change over the trailing 7 days
    date: date


def interpret_tsb(tsb: float) -> str:
    """Classify a TSB value into a coarse readiness bucket.

    - below -30 : ``very_fatigued`` (overtraining risk)
    - -30..-20  : ``fatigued`` (heavy block)
    - -20..-10  : ``slightly_fatigued`` (productive training)
    - -10..+5   : ``neutral`` (good for racing)
    - +5..+15   : ``fresh`` (peak form)
    - +15..+25  : ``very_fresh`` (may be losing fitness)
    - above +25 : ``detraining``
    """
    if tsb < -30:
        return "very_fatigued"
    elif tsb < -20:
        return "fatigued"
    elif tsb < -10:
        return "slightly_fatigued"
    elif tsb < 5:
        return "neutral"
    elif tsb < 15:
        return "fresh"
    elif tsb < 25:
        return "very_fresh"
    else:
        return "detraining"


def recommend_training(tsb: float, target_event_days: int | None = None) -> str:
    """Return a plain-language training recommendation for a TSB value.

    If ``target_event_days`` is set and within two weeks, taper-oriented advice
    is returned instead of the general training guidance.
    """
    status = interpret_tsb(tsb)

    if target_event_days is not None and target_event_days <= 14:
        if status in ("very_fatigued", "fatigued"):
            return "Reduce volume significantly. You need rest before your event."
        elif status == "slightly_fatigued":
            return "Reduce volume but maintain intensity. Good taper progress."
        elif status == "neutral":
            return "Perfect form for racing. Maintain light training."
        else:
            return "You're fresh and ready. Light training to stay sharp."

    recommendations = {
        "very_fatigued": "Take a rest day or easy recovery session. Risk of overtraining.",
        "fatigued": "Consider a recovery week or reduce intensity.",
        "slightly_fatigued": "Good training stimulus. Monitor for signs of excessive fatigue.",
        "neutral": "Balanced state. Good time for quality sessions.",
        "fresh": "Well rested. Can handle harder training or racing.",
        "very_fresh": "May need to increase training load to maintain fitness.",
        "detraining": "Training load too low. Increase volume or intensity.",
    }
    return recommendations.get(status, "Monitor your training load.")


def aggregate_daily_tss(
    entries: Iterable[tuple[date, float | None]],
) -> dict[date, float]:
    """Sum per-activity ``(date, tss)`` pairs into a ``{date: total_tss}`` map.

    ``None`` TSS values are ignored. Handy for turning parsed activities into the
    input expected by :func:`calculate_pmc`.
    """
    daily: dict[date, float] = {}
    for day, tss in entries:
        if tss is None:
            continue
        daily[day] = daily.get(day, 0.0) + float(tss)
    return daily


class PMCCalculator:
    """Computes PMC metrics from a map of daily TSS totals.

    The default time constants (42-day CTL, 7-day ATL) match the classic PMC.
    Pass different values to experiment with alternative load models.
    """

    def __init__(
        self,
        ctl_time_constant: int = CTL_TIME_CONSTANT,
        atl_time_constant: int = ATL_TIME_CONSTANT,
    ) -> None:
        self.ctl_time_constant = ctl_time_constant
        self.atl_time_constant = atl_time_constant
        self.ctl_decay = 1 / ctl_time_constant
        self.atl_decay = 1 / atl_time_constant

    def calculate_pmc(
        self,
        daily_tss: dict[date, float],
        start_date: date,
        end_date: date,
        initial_ctl: float = 0.0,
        initial_atl: float = 0.0,
    ) -> list[PMCMetrics]:
        """Walk every day from ``start_date`` to ``end_date`` (inclusive).

        Days with no entry in ``daily_tss`` are treated as rest (TSS = 0). Seed
        ``initial_ctl`` / ``initial_atl`` to continue from a previous window.

        For accurate CTL, include roughly 3x the CTL time constant (~126 days)
        of history before the period you actually care about — CTL needs that
        long to converge from a cold start.
        """
        results: list[PMCMetrics] = []
        ctl = initial_ctl
        atl = initial_atl

        current = start_date
        while current <= end_date:
            tss = daily_tss.get(current, 0.0)
            ctl = ctl + (tss - ctl) * self.ctl_decay
            atl = atl + (tss - atl) * self.atl_decay
            results.append(
                PMCMetrics(
                    date=current,
                    tss=tss,
                    ctl=round(ctl, 1),
                    atl=round(atl, 1),
                    tsb=round(ctl - atl, 1),
                )
            )
            current += timedelta(days=1)

        return results

    @staticmethod
    def interpret_tsb(tsb: float) -> str:
        """Alias of :func:`trainingload.pmc.interpret_tsb`."""
        return interpret_tsb(tsb)

    @staticmethod
    def recommend_training(tsb: float, target_event_days: int | None = None) -> str:
        """Alias of :func:`trainingload.pmc.recommend_training`."""
        return recommend_training(tsb, target_event_days)


_DEFAULT = PMCCalculator()


def calculate_pmc(
    daily_tss: dict[date, float],
    start_date: date | None = None,
    end_date: date | None = None,
    initial_ctl: float = 0.0,
    initial_atl: float = 0.0,
) -> list[PMCMetrics]:
    """Convenience wrapper around :meth:`PMCCalculator.calculate_pmc`.

    ``start_date`` / ``end_date`` default to the first / last day present in
    ``daily_tss``.
    """
    if not daily_tss and (start_date is None or end_date is None):
        raise ValueError("daily_tss is empty; pass start_date and end_date explicitly.")
    if start_date is None:
        start_date = min(daily_tss)
    if end_date is None:
        end_date = max(daily_tss)
    return _DEFAULT.calculate_pmc(daily_tss, start_date, end_date, initial_ctl, initial_atl)


def fitness_summary(
    daily_tss: dict[date, float],
    as_of: date | None = None,
) -> FitnessSummary:
    """Current CTL/ATL/TSB (plus 7-day CTL ramp rate) as of a given day.

    ``as_of`` defaults to the latest day in ``daily_tss``. The series is computed
    from the earliest available day, so pass enough history for CTL to be
    meaningful (see :meth:`PMCCalculator.calculate_pmc`).
    """
    if as_of is None:
        if not daily_tss:
            raise ValueError("daily_tss is empty; pass as_of explicitly.")
        as_of = max(daily_tss)
    start = min(daily_tss) if daily_tss else as_of
    series = _DEFAULT.calculate_pmc(daily_tss, start, as_of)
    if not series:
        return FitnessSummary(0.0, 0.0, 0.0, 0.0, as_of)

    current = series[-1]
    ramp_rate = 0.0
    if len(series) >= 8:
        ramp_rate = round(current.ctl - series[-8].ctl, 1)
    return FitnessSummary(
        ctl=current.ctl,
        atl=current.atl,
        tsb=current.tsb,
        ramp_rate=ramp_rate,
        date=current.date,
    )
