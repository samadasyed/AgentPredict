"""Source-neutral records that every adapter produces and the loader consumes.

An adapter (a scraper, an API client, a CSV reader) is responsible for turning
its source's format into these typed records and nothing else. The loader
(:mod:`agentpredict.ingest.load`) is the only code that writes the normalized
tables. Entities refer to each other by ``(source, key)`` — the source's own
identifier — and the loader resolves those to our canonical ids via the
``*_xref`` tables.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

__all__ = ["FighterRecord", "EventRecord", "RoundStats", "FightRecord"]


@dataclass(frozen=True)
class FighterRecord:
    source: str
    key: str
    name: str
    nickname: str | None = None
    date_of_birth: date | None = None
    height_in: float | None = None
    reach_in: float | None = None
    weight_lb: float | None = None
    stance: str | None = None
    doc_id: int | None = None


@dataclass(frozen=True)
class EventRecord:
    source: str
    key: str
    name: str
    event_date: date
    location: str | None = None
    status: str = "completed"  # 'scheduled' | 'completed' | 'cancelled'
    doc_id: int | None = None


@dataclass(frozen=True)
class RoundStats:
    fighter_key: str
    round: int
    knockdowns: int
    sig_landed: int
    sig_attempted: int
    total_landed: int
    total_attempted: int
    td_landed: int
    td_attempted: int
    sub_attempts: int
    reversals: int
    control_s: int | None
    head_landed: int
    head_attempted: int
    body_landed: int
    body_attempted: int
    leg_landed: int
    leg_attempted: int
    distance_landed: int
    distance_attempted: int
    clinch_landed: int
    clinch_attempted: int
    ground_landed: int
    ground_attempted: int


@dataclass(frozen=True)
class FightRecord:
    source: str
    key: str
    event_key: str
    fighter_a_key: str
    fighter_b_key: str
    status: str = "completed"
    card_position: int | None = None
    bout_label: str | None = None
    time_format: str | None = None
    outcome: str | None = None        # 'a' | 'b' | 'draw' | 'nc'
    method: str | None = None         # normalized code, see normalize.normalize_method
    method_detail: str | None = None
    end_round: int | None = None
    end_time_s: int | None = None
    referee: str | None = None
    round_stats: tuple[RoundStats, ...] = ()
    doc_id: int | None = None
