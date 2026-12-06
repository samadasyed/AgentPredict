"""Server-rendered SVG. No chart library, no client-side rendering.

One visual grammar, used everywhere a probability appears: a horizontal bar
that is the whole of the outcome, split between fighter A (left, the page's
"A" colour) and fighter B (right, the "B" colour). Colours identify the two
fighters of the bout and mean nothing else.

Charts are laid out in CSS pixels with percentage x-coordinates rather than a
scaled viewBox, so text stays the same size on a phone as on a desktop.
"""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from markupsafe import Markup, escape

from .fmt import pct

__all__ = ["prob_bar", "prob_block", "factor_bar", "rating_chart", "calibration_chart",
           "price_chart", "sparkline", "hourly", "RatingMark"]


def _share(prob_a: float) -> float:
    return round(min(99.0, max(1.0, prob_a * 100)), 1)


def prob_bar(prob_a: float | None, name_a: str, name_b: str, *, muted: bool = False) -> Markup:
    """Thin split bar for table cells. ``muted`` greys a number we do not vouch for."""
    if prob_a is None:
        return Markup('<span class="pbar-none" aria-hidden="true"></span>')
    a = _share(prob_a)
    label = f"{name_a} {pct(prob_a)}, {name_b} {pct(1 - prob_a)}"
    return Markup(
        f'<svg class="pbar{" muted" if muted else ""}" role="img" width="100%" height="10" '
        f'aria-label="{escape(label)}"><title>{escape(label)}</title>'
        f'<rect class="fa" x="0" y="0" width="{a}%" height="10" rx="5"/>'
        f'<rect class="fb" x="{a}%" y="0" width="{round(100 - a, 1)}%" height="10" rx="5"/></svg>')


def prob_block(prob_a: float | None, name_a: str, name_b: str, *, muted: bool = False) -> Markup:
    """Tall split bar with each side's share printed inside it."""
    if prob_a is None:
        return Markup("")
    a = _share(prob_a)
    label = f"{name_a} {pct(prob_a)}, {name_b} {pct(1 - prob_a)}"
    parts = [
        f'<svg class="pblock{" muted" if muted else ""}" role="img" width="100%" height="30" '
        f'aria-label="{escape(label)}"><title>{escape(label)}</title>'
        f'<rect class="fa" x="0" y="0" width="{a}%" height="30" rx="5"/>'
        f'<rect class="fb" x="{a}%" y="0" width="{round(100 - a, 1)}%" height="30" rx="5"/>']
    if a >= 14:
        parts.append(f'<text x="11" y="20">{pct(prob_a)}</text>')
    if a <= 86:
        parts.append(f'<text x="100%" dx="-11" y="20" text-anchor="end">{pct(1 - prob_a)}</text>')
    parts.append("</svg>")
    return Markup("".join(parts))


def factor_bar(log_odds: float, scale: float, name_a: str, name_b: str) -> Markup:
    """A bar growing from the centre line toward the fighter a factor favours.

    Fighter A is on the left everywhere on the site, so a push toward A grows
    left. ``scale`` is the log-odds that fills half the width; every bar on a
    page shares it, so lengths compare across rows.
    """
    half = round(min(1.0, abs(log_odds) / scale) * 50, 1) if scale > 0 else 0.0
    toward = name_a if log_odds > 0 else name_b
    label = f"toward {toward}" if half >= 0.5 else "no lean"
    parts = [f'<svg class="fbar" role="img" width="100%" height="14" aria-label="{escape(label)}">'
             f'<title>{escape(label)}</title>']
    if half >= 0.5:
        x = 50 - half if log_odds > 0 else 50
        parts.append(f'<rect class="{"fa" if log_odds > 0 else "fb"}" x="{round(x, 1)}%" y="2" '
                     f'width="{half}%" height="10" rx="3"/>')
    parts.append('<line class="axis" x1="50%" x2="50%" y1="0" y2="14"/></svg>')
    return Markup("".join(parts))


# ── rating history ───────────────────────────────────────────────────────────


@dataclass(frozen=True)
class RatingMark:
    day: date
    rating: float      # rating after the bout
    caption: str       # e.g. "W · Diego Lopes · KO/TKO"


def _nice_step(span: float) -> int:
    for step in (25, 50, 100, 200, 400):
        if span / step <= 4:
            return step
    return 500


def rating_chart(marks: Sequence[RatingMark], *, start: float, today: date) -> Markup:
    """Step line of a fighter's rating after each bout (the rating holds between bouts)."""
    if len(marks) < 2:
        return Markup("")
    height, top, bottom, plot_w = 220, 14, 26, 94.0     # px, px, px, % of width
    plot_h = height - top - bottom
    first, last = marks[0].day, max(today, marks[-1].day)
    days = max(1, (last - first).days)
    values = [start] + [m.rating for m in marks]
    step = _nice_step(max(values) - min(values))
    low = (min(values) // step) * step
    high = -(-max(values) // step) * step
    if high == low:
        high = low + step

    def x(day: date) -> float:
        return round((day - first).days / days * 1000, 1)          # plot units, 0..1000

    def y(value: float) -> float:
        return round((1 - (value - low) / (high - low)) * 100, 2)  # plot units, 0..100

    def y_px(value: float) -> float:
        return round(top + (1 - (value - low) / (high - low)) * plot_h, 1)

    points, previous = [f"{x(first)},{y(start)}"], start
    for mark in marks:
        points.append(f"{x(mark.day)},{y(previous)}")
        points.append(f"{x(mark.day)},{y(mark.rating)}")
        previous = mark.rating
    points.append(f"1000,{y(previous)}")

    out = [f'<svg class="chart rating-chart" role="img" width="100%" height="{height}" '
           f'aria-label="Rating after each fight, {first.year} to {last.year}">']
    value = low
    while value <= high:
        out.append(f'<line class="grid" x1="0" x2="100%" y1="{y_px(value)}" y2="{y_px(value)}"/>'
                   f'<text class="tick" x="-8" y="{y_px(value) + 4}" text-anchor="end">{int(value):,}</text>')
        value += step
    span_years = last.year - first.year
    every = 1 if span_years <= 8 else 2 if span_years <= 16 else 5
    for year in range(first.year + 1, last.year + 1):
        if year % every:
            continue
        at = (date(year, 1, 1) - first).days / days
        if 0.04 < at < 0.97:
            out.append(f'<text class="tick" x="{round(at * plot_w, 2)}%" y="{height - 6}" '
                       f'text-anchor="middle">{year}</text>')
    out.append(f'<svg x="0" y="{top}" width="{plot_w}%" height="{plot_h}" viewBox="0 0 1000 100" '
               f'preserveAspectRatio="none" overflow="visible">'
               f'<polyline class="series" points="{" ".join(points)}"/></svg>')
    end_x, end_y = plot_w, y_px(previous)
    out.append(f'<circle class="end" cx="{end_x}%" cy="{end_y}" r="4"/>'
               f'<text class="end-label" x="{end_x}%" dx="-9" y="{end_y - 9}" '
               f'text-anchor="end">{round(previous):,}</text>')
    hover = [{"x": round(x(m.day) / 1000 * plot_w, 2), "y": y_px(m.rating),
              "v": f"{round(m.rating):,}", "t": f"{m.day:%b} {m.day.day}, {m.day.year} · {m.caption}"}
             for m in marks]
    out.append(f'<line class="crosshair" y1="{top}" y2="{top + plot_h}" x1="0" x2="0"/>'
               f'<circle class="focus" r="4" cx="0" cy="0"/></svg>')
    data = escape(json.dumps(hover, ensure_ascii=False))
    return Markup(f'<div class="chart-wrap" data-hover="{data}" tabindex="0">{"".join(out)}'
                  '<div class="tooltip" hidden></div></div>')


# ── market price over time ───────────────────────────────────────────────────


def hourly(points: Sequence[tuple[datetime, float]]) -> list[tuple[datetime, float]]:
    """The last point of each hour: enough for a line a few hundred pixels wide."""
    kept: dict[datetime, tuple[datetime, float]] = {}
    for at, value in points:
        kept[at.replace(minute=0, second=0, microsecond=0)] = (at, value)
    return [kept[hour] for hour in sorted(kept)]


def _when(at: datetime) -> str:
    return f"{at:%b} {at.day}, {at:%H:%M} UTC"


def price_chart(market: Sequence[tuple[datetime, float]], model: Sequence[tuple[datetime, float]],
                *, name_a: str, market_label: str = "Polymarket", model_label: str = "Model",
                end: datetime | None = None) -> Markup:
    """Fighter A's chance over time: the market's price as a line, the model's forecast as
    dashed steps (it holds until it is re-issued). Both are read off the same axis."""
    market = hourly(market)
    if len(market) < 2:
        return Markup("")
    height, top, bottom, plot_w = 230, 12, 26, 97.0     # px, px, px, % of width
    plot_h = height - top - bottom
    first = market[0][0]
    last = max(end or market[-1][0], market[-1][0])
    span = max(1.0, (last - first).total_seconds())
    model = [(max(at, first), value) for at, value in model if at <= last]

    values = [v for _, v in market] + [v for _, v in model] + [0.5]
    low = max(0.0, math.floor(min(values) * 10 - 0.5) / 10)
    high = min(1.0, math.ceil(max(values) * 10 + 0.5) / 10)

    def x(at: datetime) -> float:
        return round((at - first).total_seconds() / span * 1000, 1)        # plot units, 0..1000

    def y(value: float) -> float:
        return round((1 - (value - low) / (high - low)) * 100, 2)          # plot units, 0..100

    def y_px(value: float) -> float:
        return round(top + (1 - (value - low) / (high - low)) * plot_h, 1)

    out = [f'<svg class="chart price-chart" role="img" width="100%" height="{height}" '
           f'aria-label="{escape(market_label)} price for {escape(name_a)}, '
           f'{_when(first)} to {_when(market[-1][0])}: {pct(market[0][1])} to {pct(market[-1][1])}">']
    for tenth in range(round(low * 10), round(high * 10) + 1):
        value = tenth / 10
        out.append(f'<line class="grid{" even" if tenth == 5 else ""}" x1="0" x2="100%" '
                   f'y1="{y_px(value)}" y2="{y_px(value)}"/>'
                   f'<text class="tick" x="-8" y="{y_px(value) + 4}" text-anchor="end">{tenth * 10}%</text>')
    days = max(1, (last.date() - first.date()).days)
    every = 1 if days <= 8 else 2 if days <= 16 else 7
    day = first.date() + timedelta(days=1)
    while day <= last.date():
        at = (datetime(day.year, day.month, day.day, tzinfo=UTC) - first).total_seconds() / span
        if (day - first.date()).days % every == 0 and 0.03 < at < 0.97:
            out.append(f'<text class="tick" x="{round(at * plot_w, 2)}%" y="{height - 6}" '
                       f'text-anchor="middle">{day:%b} {day.day}</text>')
        day += timedelta(days=1)

    lines = []
    if model:
        steps, previous = [], None
        for at, value in model:
            if previous is not None:
                steps.append(f"{x(at)},{y(previous)}")
            steps.append(f"{x(at)},{y(value)}")
            previous = value
        steps.append(f"1000,{y(previous)}")
        lines.append(f'<polyline class="series model" points="{" ".join(steps)}"/>')
    path = " ".join(f"{x(at)},{y(value)}" for at, value in market)
    lines.insert(0, f'<polygon class="area" points="{x(market[0][0])},100 {path} '
                    f'{x(market[-1][0])},100"/>')
    lines.append(f'<polyline class="series" points="{path}"/>')
    out.append(f'<svg x="0" y="{top}" width="{plot_w}%" height="{plot_h}" viewBox="0 0 1000 100" '
               f'preserveAspectRatio="none" overflow="visible">{"".join(lines)}</svg>')
    end_at, end_value = market[-1]
    out.append(f'<circle class="end" cx="{round(x(end_at) / 1000 * plot_w, 2)}%" '
               f'cy="{y_px(end_value)}" r="4"/>')

    def model_at(at: datetime) -> float | None:
        current = None
        for issued, value in model:
            if issued > at:
                break
            current = value
        return current

    hover = []
    for at, value in market:
        beside = model_at(at)
        hover.append({"x": round(x(at) / 1000 * plot_w, 2), "y": y_px(value), "v": pct(value),
                      "t": _when(at) + (f" · {model_label} {pct(beside)}" if beside is not None else "")})
    out.append(f'<line class="crosshair" y1="{top}" y2="{top + plot_h}" x1="0" x2="0"/>'
               f'<circle class="focus" r="4" cx="0" cy="0"/></svg>')
    key = (f'<p class="chart-key"><span class="k"><i class="swatch line"></i>{escape(market_label)} '
           f'<b>{pct(end_value)}</b></span>')
    if model:
        key += (f'<span class="k"><i class="swatch dash"></i>{escape(model_label)} '
                f'<b>{pct(model[-1][1])}</b></span>')
    key += f'<span class="k dim">chance for {escape(name_a)}</span></p>'
    data = escape(json.dumps(hover, ensure_ascii=False))
    return Markup(f'{key}<div class="chart-wrap" data-hover="{data}" tabindex="0">{"".join(out)}'
                  '<div class="tooltip" hidden></div></div>')


def sparkline(points: Sequence[tuple[datetime, float]], *, name_a: str, width: int = 88,
              height: int = 22) -> Markup:
    """A fighter's market price over the period given, with no axes: shape only."""
    points = hourly(points)
    if len(points) < 2:
        return Markup("")
    first, last = points[0][0], points[-1][0]
    span = max(1.0, (last - first).total_seconds())
    values = [v for _, v in points]
    low, high = min(values), max(values)
    if high - low < 0.10:                      # a quiet market should look quiet
        middle = (high + low) / 2
        low, high = middle - 0.05, middle + 0.05
    pad = 2.0
    path = " ".join(
        f"{round(pad + (at - first).total_seconds() / span * (width - 2 * pad - 3), 1)},"
        f"{round(pad + (1 - (v - low) / (high - low)) * (height - 2 * pad), 1)}" for at, v in points)
    end_x, end_y = path.rsplit(" ", 1)[-1].split(",")
    change = round(values[-1] * 100) - round(values[0] * 100)
    moved = "unchanged" if change == 0 else f"{'up' if change > 0 else 'down'} {abs(change)} points"
    label = (f"Market price for {name_a} since {first:%b} {first.day}: {pct(values[0])} to "
             f"{pct(values[-1])}, {moved}")
    return Markup(f'<svg class="spark" role="img" width="{width}" height="{height}" '
                  f'viewBox="0 0 {width} {height}" aria-label="{escape(label)}"><title>{escape(label)}</title>'
                  f'<polyline points="{path}"/><circle cx="{end_x}" cy="{end_y}" r="2"/></svg>')


# ── calibration ──────────────────────────────────────────────────────────────


def calibration_chart(bins: Sequence, *, size: int = 280) -> Markup:
    """Observed win rate against forecast probability, favourite's side, with the diagonal.

    ``bins`` are ``evaluation.metrics.CalibrationBin`` (mean_forecast, observed_rate, count).
    """
    pad_l, pad_b, pad_t, pad_r = 34, 28, 8, 8
    w, h = size - pad_l - pad_r, size - pad_t - pad_b

    def px(p: float) -> float:        # favourite view: axes run 50%..100%
        return round(pad_l + (p - 0.5) / 0.5 * w, 1)

    def py(p: float) -> float:
        return round(pad_t + (1 - (p - 0.5) / 0.5) * h, 1)

    out = [f'<svg class="chart calibration" role="img" width="{size}" height="{size}" '
           'aria-label="Calibration: observed win rate against forecast probability">']
    for tick in (0.5, 0.6, 0.7, 0.8, 0.9, 1.0):
        out.append(f'<line class="grid" x1="{pad_l}" x2="{pad_l + w}" y1="{py(tick)}" y2="{py(tick)}"/>'
                   f'<text class="tick" x="{pad_l - 6}" y="{py(tick) + 4}" text-anchor="end">'
                   f'{round(tick * 100)}</text>'
                   f'<text class="tick" x="{px(tick)}" y="{size - 8}" text-anchor="middle">'
                   f'{round(tick * 100)}</text>')
    out.append(f'<line class="diagonal" x1="{px(0.5)}" y1="{py(0.5)}" x2="{px(1.0)}" y2="{py(1.0)}"/>')
    for b in bins:
        if not b.count:
            continue
        observed = min(1.0, max(0.5, b.observed_rate))
        title = (f"Forecast {b.mean_forecast:.0%}: won {b.observed_rate:.0%} of {b.count} bouts")
        out.append(f'<circle class="dot{" faint" if b.count < 20 else ""}" '
                   f'cx="{px(b.mean_forecast)}" cy="{py(observed)}" r="5">'
                   f'<title>{escape(title)}</title></circle>')
    out.append("</svg>")
    return Markup("".join(out))
