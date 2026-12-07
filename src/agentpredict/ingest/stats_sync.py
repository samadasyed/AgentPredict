"""Attach per-round statistics to bouts we already hold.

Wikipedia gives us who fought and who won; it has no strike, takedown or
control-time counts. Those come from fight-canon-db's per-event files
(:mod:`agentpredict.ingest.fightcanon`, D-014). One pass (:func:`sync_stats`):

1. pick the cards worth asking about: every card of the last few weeks (the
   counts are posted late and corrected for days), any older card of the
   past year that still has a decided bout without statistics, and the last
   card of any booked fighter whose measurements we lack and whom the source
   has not yet been matched to (reading that card is how the match is made);
2. find each card in the source's event list, by date, and read its file;
3. for each bout in the file, find *our* bout on that card whose two fighters
   carry those names, link the source's ids to ours, and hand the record to
   the loader, which adds the statistics, fills missing facts such as the
   referee, and queues any disagreement about the result;
4. read the fighter file of anyone booked or on those cards whose
   measurements we lack, or whose name needed a loose match;
5. look for booked newcomers in the source's name search
   (:func:`_find_newcomers`). Someone who has never fought on a card of ours
   cannot be reached through steps 1 to 4, and the source lists no card
   before it happens.

This pass never creates an event, a bout or a fighter: the schedule has one
owner, and two sources able to create the same bout is how duplicates start.
A bout the source has and we cannot place is reported, not loaded.

Names are compared only within one card on one date, so the loose tiers of
:func:`agentpredict.ingest.identity.match_tier` are safe here in a way they
would not be across the whole database. Every loose link is reported. Step 5
is the one place a name is matched without a card around it, which is why it
asks for more: one candidate only, known to the statistics crew, and active.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date, timedelta

from agentpredict.fetch import Fetcher, FetchError
from agentpredict.ingest import fightcanon, load
from agentpredict.ingest.identity import match_tier, name_key
from agentpredict.ingest.records import FightRecord

__all__ = ["StatsReport", "sync_stats", "apply_card", "RECENT_DAYS", "BACKLOG_DAYS"]

SOURCE = fightcanon.SOURCE

RECENT_DAYS = 21       # cards re-read for late statistics and corrections
BACKLOG_DAYS = 365     # how far back a bout without statistics is still asked about
_SETTLED_MAX_AGE = timedelta(hours=24)    # re-read interval for a card that lacks nothing
_FIGHTER_MAX_AGE = timedelta(days=7)
_MAX_FIGHTER_FILES = 40                   # per pass; the rest are picked up by the next one
_SEARCH_MAX_AGE = timedelta(hours=24)     # search files, and a candidate's file until it is taken
_MAX_NAME_SEARCHES = 12                   # newcomers looked for per pass, nearest card first
_ACTIVE_DAYS = 3 * 365                    # a namesake whose last bout is older is not taken
_NAME_SUFFIXES = frozenset({"jr", "sr", "ii", "iii", "iv"})
_BIO_COLUMNS = ("date_of_birth", "height_in", "reach_in", "stance")


@dataclass
class StatsReport:
    cards_checked: int = 0
    bouts_given_stats: int = 0        # bouts that had none before this pass
    bouts_corrected: int = 0          # bouts whose statistics changed
    fighters_linked: int = 0
    measurements_filled: int = 0      # fighters who gained a birth date, height, reach or stance
    newcomers_found: int = 0          # booked fighters found in the source by name
    newcomers_waiting: list[str] = field(default_factory=list)   # looked for, not taken, and why
    waiting: list[str] = field(default_factory=list)        # decided bouts still without statistics
    unplaced: list[str] = field(default_factory=list)       # source bouts we could not match
    loose_matches: list[str] = field(default_factory=list)  # "their name → our name (tier)"
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return dict(self.__dict__)


# ── which cards ──────────────────────────────────────────────────────────────


_LACKS_MEASUREMENT = ("(f.date_of_birth IS NULL OR f.height_in IS NULL OR f.reach_in IS NULL"
                      " OR f.stance IS NULL)")
_PARTICIPANTS = """(SELECT event_id, status, fighter_a_id AS fighter_id FROM fights
                   UNION ALL SELECT event_id, status, fighter_b_id FROM fights)"""


def _targets(conn: sqlite3.Connection, today: date) -> list[sqlite3.Row]:
    """Cards with a decided bout that are recent, still lack statistics, or are
    where a booked fighter we cannot yet look up was last seen."""
    return conn.execute(
        f"""WITH unlinked AS (     -- booked, lacking a measurement, unknown to the source
                SELECT DISTINCT p.fighter_id FROM {_PARTICIPANTS} p
                JOIN fighters f USING (fighter_id)
                WHERE p.status = 'scheduled' AND {_LACKS_MEASUREMENT}
                  AND NOT EXISTS (SELECT 1 FROM fighter_xref x
                                  WHERE x.fighter_id = p.fighter_id AND x.source = :source)),
            last_seen AS (
                SELECT event_id FROM (
                    SELECT p.event_id, ROW_NUMBER() OVER (
                               PARTITION BY p.fighter_id ORDER BY e.event_date DESC) AS nth
                    FROM {_PARTICIPANTS} p JOIN events e USING (event_id)
                    WHERE p.status = 'completed' AND p.fighter_id IN (SELECT fighter_id FROM unlinked))
                WHERE nth = 1)
            SELECT e.event_id, e.name, e.event_date,
                   SUM(f.status = 'completed' AND NOT EXISTS (
                       SELECT 1 FROM fight_round_stats s WHERE s.fight_id = f.fight_id)) AS lacking
            FROM events e JOIN fights f USING (event_id)
            WHERE e.status <> 'cancelled' AND e.event_date <= :today
            GROUP BY e.event_id
            HAVING SUM(f.status = 'completed') > 0
               AND (e.event_date >= :recent
                    OR (lacking > 0 AND e.event_date >= :backlog)
                    OR e.event_id IN (SELECT event_id FROM last_seen))
            ORDER BY e.event_date""",
        {"today": today.isoformat(), "source": SOURCE,
         "recent": (today - timedelta(days=RECENT_DAYS)).isoformat(),
         "backlog": (today - timedelta(days=BACKLOG_DAYS)).isoformat()},
    ).fetchall()


def _listed_key(listed: list[fightcanon.ListedEvent], name: str, on: date) -> str | None:
    """The source's event for one of ours: same date, or a day either side (time zones)."""
    for tolerance in (0, 1):
        near = [e for e in listed if abs((e.event_date - on).days) <= tolerance]
        if len(near) == 1:
            return near[0].key
        if near:
            wanted = set(name_key(name).split())

            def overlap(event: fightcanon.ListedEvent, wanted=wanted) -> float:
                tokens = set(name_key(event.name).split())
                return len(wanted & tokens) / max(1, len(wanted | tokens))

            best = max(near, key=overlap)
            return best.key if overlap(best) >= 0.5 else None
    return None


# ── one card ─────────────────────────────────────────────────────────────────


def _our_bouts(conn: sqlite3.Connection, event_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        """SELECT f.fight_id, f.fighter_a_id, f.fighter_b_id, a.name AS a_name, b.name AS b_name
           FROM fights f
           JOIN fighters a ON a.fighter_id = f.fighter_a_id
           JOIN fighters b ON b.fighter_id = f.fighter_b_id
           WHERE f.event_id = ? AND f.status <> 'cancelled' ORDER BY f.fight_id""",
        (event_id,),
    ).fetchall()


def _place(bout: fightcanon.Bout, ours: list[sqlite3.Row], known: dict[str, int | None]):
    """Our bout for a source bout: ``(row, {source key: (fighter id, tier)})`` or None.

    A fighter already linked must be in the bout; an unlinked one must match by
    name. Exactly one of our bouts may fit.
    """
    theirs = ((bout.fighter_a_key, name_key(bout.fighter_a_name)),
              (bout.fighter_b_key, name_key(bout.fighter_b_name)))
    fits = []
    for row in ours:
        mine = ((row["fighter_a_id"], name_key(row["a_name"])),
                (row["fighter_b_id"], name_key(row["b_name"])))
        for pairing in (mine, mine[::-1]):
            links = {}
            for (key, their_name), (fighter_id, our_name) in zip(theirs, pairing, strict=True):
                if known[key] is not None:
                    tier = "linked" if known[key] == fighter_id else None
                else:
                    tier = match_tier(their_name, our_name)
                if tier is None:
                    break
                links[key] = (fighter_id, tier)
            else:
                fits.append((row, links))
    return fits[0] if len(fits) == 1 else None


def _stats_rows(conn: sqlite3.Connection, fight_id: int) -> list[tuple]:
    return [tuple(r) for r in conn.execute(
        "SELECT * FROM fight_round_stats WHERE fight_id = ? ORDER BY fighter_id, round", (fight_id,))]


def apply_card(conn: sqlite3.Connection, event_id: int, card: fightcanon.Card, *,
               report: StatsReport, doc_id: int | None = None) -> None:
    """Add one source card's statistics to our bouts on ``event_id``."""
    held = load.resolve(conn, "event", SOURCE, card.key)
    if held is None:
        load.link_event(conn, SOURCE, card.key, event_id)
    elif held != event_id:
        report.warnings.append(f"{card.name}: the source's event {card.key} is already linked "
                               "to a different event of ours; card skipped")
        return

    ours = _our_bouts(conn, event_id)
    our_names = {row["fighter_a_id"]: row["a_name"] for row in ours} | {
        row["fighter_b_id"]: row["b_name"] for row in ours}
    for bout in card.bouts:
        label = f"{card.name}: {bout.fighter_a_name} vs {bout.fighter_b_name}"
        report.warnings.extend(f"{label}: {problem}" for problem in bout.problems)
        if bout.outcome is None:
            continue
        known = {key: load.resolve(conn, "fighter", SOURCE, key)
                 for key in (bout.fighter_a_key, bout.fighter_b_key)}
        placed = _place(bout, ours, known)
        if placed is None:
            report.unplaced.append(label)
            continue
        row, links = placed
        fight_id = row["fight_id"]
        linked_as = load.resolve(conn, "fight", SOURCE, bout.key)
        other_key = conn.execute(
            "SELECT source_key FROM fight_xref WHERE fight_id = ? AND source = ? AND source_key <> ?",
            (fight_id, SOURCE, bout.key)).fetchone()
        if (linked_as is not None and linked_as != fight_id) or other_key is not None:
            report.warnings.append(f"{label}: the source's bout id does not agree with an "
                                   "earlier link; bout skipped")
            continue

        for key, their_name in ((bout.fighter_a_key, bout.fighter_a_name),
                                (bout.fighter_b_key, bout.fighter_b_name)):
            fighter_id, tier = links[key]
            if tier == "linked":
                continue
            load.link_fighter(conn, SOURCE, key, fighter_id, matched_by=tier)
            report.fighters_linked += 1
            if tier != "exact":
                report.loose_matches.append(f"{their_name} → {our_names[fighter_id]} ({tier})")

        before = _stats_rows(conn, fight_id)
        load.upsert_fight(conn, FightRecord(
            source=SOURCE, key=bout.key, event_key=card.key,
            fighter_a_key=bout.fighter_a_key, fighter_b_key=bout.fighter_b_key,
            status="completed", bout_label=bout.bout_label, time_format=bout.time_format,
            outcome=bout.outcome, method=bout.method, method_detail=bout.method_detail,
            end_round=bout.end_round, end_time_s=bout.end_time_s, referee=bout.referee,
            round_stats=bout.round_stats, doc_id=doc_id,
        ))
        after = _stats_rows(conn, fight_id)
        if after != before:
            if before:
                report.bouts_corrected += 1
            else:
                report.bouts_given_stats += 1


# ── fighters' measurements ───────────────────────────────────────────────────


def _fighters_to_read(conn: sqlite3.Connection, event_ids: list[int]) -> list[tuple[int, str]]:
    """(our fighter id, source key) of fighters worth a look at their own file.

    Linked fighters who lack a measurement, if they are booked or were on a
    card read in this pass; and anyone on those cards whose name needed a
    loose match and whose identity has not been cross-checked yet.
    """
    marks = ", ".join("?" * len(event_ids)) or "NULL"
    rows = conn.execute(
        f"""SELECT p.fighter_id, x.source_key
            FROM {_PARTICIPANTS} p
            JOIN fighters f USING (fighter_id)
            JOIN fighter_xref x ON x.fighter_id = p.fighter_id AND x.source = ?
            WHERE p.status <> 'cancelled'
              AND ((p.status = 'scheduled' AND {_LACKS_MEASUREMENT})
                   OR (p.event_id IN ({marks}) AND (
                       {_LACKS_MEASUREMENT}
                       OR (x.matched_by NOT IN ('exact', 'created')
                           AND NOT EXISTS (SELECT 1 FROM fighter_xref u
                                           WHERE u.fighter_id = p.fighter_id AND u.source = ?)))))
            GROUP BY p.fighter_id, x.source_key
            ORDER BY MAX(p.status = 'scheduled') DESC, p.fighter_id""",   # booked fighters first
        (SOURCE, *event_ids, fightcanon.STATS_CREW),
    ).fetchall()
    return [(r[0], r[1]) for r in rows]


def _apply_fighter(conn: sqlite3.Connection, fighter_id: int, file: fightcanon.FighterFile,
                   report: StatsReport) -> None:
    def bio():
        return tuple(conn.execute(
            f"SELECT {', '.join(_BIO_COLUMNS)} FROM fighters WHERE fighter_id = ?", (fighter_id,)
        ).fetchone())

    before = bio()
    load.upsert_fighter(conn, file.record, match_existing=False)
    if bio() != before:
        report.measurements_filled += 1
    # The source's id for the same fighter in the statistics crew's own numbering is the
    # key our historical rows use: an independent check on a link made by name.
    for alias in file.aliases.get(fightcanon.STATS_CREW, ()):
        other = load.resolve(conn, "fighter", fightcanon.STATS_CREW, alias)
        if other is None:
            load.link_fighter(conn, fightcanon.STATS_CREW, alias, fighter_id, matched_by=SOURCE)
        elif other != fighter_id:
            report.warnings.append(
                f"identity conflict: the source's fighter {file.record.key} "
                f"({file.record.name}) is linked to our fighter {fighter_id}, but its "
                f"{fightcanon.STATS_CREW} id belongs to our fighter {other}")


# ── the pass ─────────────────────────────────────────────────────────────────


def sync_stats(conn: sqlite3.Connection, fetcher: Fetcher, *, today: date | None = None,
               max_age: timedelta = timedelta(hours=3)) -> StatsReport:
    """Run one pass. ``max_age`` is how long a file for a card still lacking
    statistics is reused before the source is asked again."""
    today = today or date.today()
    report = StatsReport()
    _read_cards(conn, fetcher, today, max_age, report)
    _find_newcomers(conn, fetcher, today, report)
    return report


def _read_cards(conn: sqlite3.Connection, fetcher: Fetcher, today: date, max_age: timedelta,
                report: StatsReport) -> None:
    targets = _targets(conn, today)
    if not targets:
        return

    keys = {t["event_id"]: conn.execute(
        "SELECT source_key FROM event_xref WHERE event_id = ? AND source = ?",
        (t["event_id"], SOURCE)).fetchone() for t in targets}
    keys = {event_id: row[0] if row else None for event_id, row in keys.items()}
    listed: list[fightcanon.ListedEvent] = []
    if any(key is None for key in keys.values()):
        try:
            doc = fetcher.fetch(fightcanon.event_list_url(), source=SOURCE, kind="event_list",
                                max_age=max_age)
            listed = fightcanon.parse_event_list(doc.text)
        except (FetchError, fightcanon.FormatError) as exc:
            report.warnings.append(f"event list not read: {exc}")

    read: list[int] = []
    for target in targets:
        event_id, on = target["event_id"], date.fromisoformat(target["event_date"])
        key = keys[event_id] or _listed_key(listed, target["name"], on)
        if key is not None:
            try:
                doc = fetcher.fetch(fightcanon.event_url(key), source=SOURCE, kind="event",
                                    max_age=max_age if target["lacking"] else _SETTLED_MAX_AGE)
                card = fightcanon.parse_event(doc.text)
            except (FetchError, fightcanon.FormatError) as exc:
                report.warnings.append(f"{target['name']}: card not read: {exc}")
            else:
                if abs((card.event_date - on).days) > 1:
                    report.warnings.append(f"{target['name']}: the source's card is dated "
                                           f"{card.event_date}; skipped")
                else:
                    with conn:
                        apply_card(conn, event_id, card, report=report, doc_id=doc.doc_id)
                    report.cards_checked += 1
                    read.append(event_id)
        report.waiting.extend(
            f"{target['name']}: {row['a_name']} vs {row['b_name']}"
            for row in conn.execute(
                """SELECT a.name AS a_name, b.name AS b_name FROM fights f
                   JOIN fighters a ON a.fighter_id = f.fighter_a_id
                   JOIN fighters b ON b.fighter_id = f.fighter_b_id
                   WHERE f.event_id = ? AND f.status = 'completed' AND NOT EXISTS (
                       SELECT 1 FROM fight_round_stats s WHERE s.fight_id = f.fight_id)
                   ORDER BY f.fight_id""", (event_id,)))

    for fighter_id, key in _fighters_to_read(conn, read)[:_MAX_FIGHTER_FILES]:
        try:
            doc = fetcher.fetch(fightcanon.fighter_url(key), source=SOURCE, kind="fighter",
                                max_age=_FIGHTER_MAX_AGE)
            file = fightcanon.parse_fighter(doc.text)
        except (FetchError, fightcanon.FormatError) as exc:
            report.warnings.append(f"fighter {key} not read: {exc}")
            continue
        with conn:
            _apply_fighter(conn, fighter_id, file, report)


# ── newcomers ────────────────────────────────────────────────────────────────


def _newcomers(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Booked fighters lacking a measurement whom the source has not been matched
    to and who have no decided bout with us, nearest card first."""
    return conn.execute(
        f"""SELECT f.fighter_id, f.name FROM {_PARTICIPANTS} p
            JOIN fighters f USING (fighter_id) JOIN events e USING (event_id)
            WHERE p.status = 'scheduled' AND {_LACKS_MEASUREMENT}
              AND NOT EXISTS (SELECT 1 FROM fighter_xref x
                              WHERE x.fighter_id = f.fighter_id AND x.source = ?)
              AND NOT EXISTS (SELECT 1 FROM {_PARTICIPANTS} d
                              WHERE d.fighter_id = f.fighter_id AND d.status = 'completed')
            GROUP BY f.fighter_id
            ORDER BY MIN(e.event_date), f.fighter_id LIMIT ?""",
        (SOURCE, _MAX_NAME_SEARCHES),
    ).fetchall()


def _search_words(name: str) -> frozenset[str]:
    return fightcanon.name_words(name) - _NAME_SUFFIXES


def _candidate(conn: sqlite3.Connection, fetcher: Fetcher, name: str, splits: frozenset[str],
               today: date) -> tuple[fightcanon.FighterFile | None, str]:
    """The source's file for the one fighter ``name`` can only mean, or None and why not.

    Taken only if exactly one fighter in the source carries every word of the
    name, the statistics crew lists them too (it lists people the UFC has
    signed, not the thousands of namesakes on regional cards), nobody of ours
    already holds either id, and their last bout is recent.
    """
    wanted = _search_words(name)
    prefixes = (fightcanon.search_prefix(word, splits)
                for word in sorted(wanted, key=lambda w: (-len(w), w)))    # longest word: fewest rows
    prefix = next((p for p in prefixes if p), None)
    if prefix is None:
        return None, "no search file covers the name"
    doc = fetcher.fetch(fightcanon.search_url(prefix), source=SOURCE, kind="search",
                        max_age=_SEARCH_MAX_AGE)
    hits = [hit for hit in fightcanon.parse_search(doc.text) if wanted <= hit.words]
    if not hits:
        return None, "not in the source"
    if len(hits) > 1:
        return None, f"{len(hits)} fighters in the source carry that name"
    hit = hits[0]
    if load.resolve(conn, "fighter", SOURCE, hit.key) is not None:
        return None, f"the source's {hit.name} ({hit.key}) is already linked to another fighter of ours"
    doc = fetcher.fetch(fightcanon.fighter_url(hit.key), source=SOURCE, kind="fighter",
                        max_age=_SEARCH_MAX_AGE)
    file = fightcanon.parse_fighter(doc.text)
    crew_ids = file.aliases.get(fightcanon.STATS_CREW, ())
    if not crew_ids:
        return None, f"the source's {hit.name} ({hit.key}) is not known to {fightcanon.STATS_CREW} yet"
    if any(load.resolve(conn, "fighter", fightcanon.STATS_CREW, alias) is not None for alias in crew_ids):
        return None, (f"the source's {hit.name} ({hit.key}) has a {fightcanon.STATS_CREW} id "
                      "that another fighter of ours holds")
    if file.last_fight is None or (today - file.last_fight).days > _ACTIVE_DAYS:
        return None, f"the source's {hit.name} ({hit.key}) has no bout in the last three years"
    return file, hit.name


def _find_newcomers(conn: sqlite3.Connection, fetcher: Fetcher, today: date,
                    report: StatsReport) -> None:
    newcomers = []
    for row in _newcomers(conn):
        if len(_search_words(row["name"])) < 2:
            report.newcomers_waiting.append(f"{row['name']}: one word is not enough to search on")
        else:
            newcomers.append(row)
    if not newcomers:
        return
    try:
        doc = fetcher.fetch(fightcanon.meta_url(), source=SOURCE, kind="meta", max_age=_SEARCH_MAX_AGE)
        splits = fightcanon.parse_search_splits(doc.text)
    except (FetchError, fightcanon.FormatError) as exc:
        report.warnings.append(f"name search not read: {exc}")
        return
    for row in newcomers:
        try:
            file, detail = _candidate(conn, fetcher, row["name"], splits, today)
        except (FetchError, fightcanon.FormatError) as exc:
            report.warnings.append(f"{row['name']}: name search failed: {exc}")
            continue
        if file is None:
            report.newcomers_waiting.append(f"{row['name']}: {detail}")
            continue
        with conn:
            load.link_fighter(conn, SOURCE, file.record.key, row["fighter_id"], matched_by="name_search")
            _apply_fighter(conn, row["fighter_id"], file, report)
        report.fighters_linked += 1
        report.newcomers_found += 1
        if name_key(detail) != name_key(row["name"]):
            report.loose_matches.append(f"{detail} → {row['name']} (name search)")
