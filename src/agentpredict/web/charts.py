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
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from markupsafe import Markup, escape

from .fmt import pct

__all__ = ["prob_bar", "prob_block", "factor_bar", "rating_chart", "calibration_chart",
           "RatingMark"]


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
           f'aria-label="Rating after each bout, {first.year} to {last.year}">']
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
