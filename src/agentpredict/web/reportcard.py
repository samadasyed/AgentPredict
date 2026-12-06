"""Turn a stored report card into what its page shows: sentences, rows, misses.

The stored body (:mod:`agentpredict.grading`) holds numbers only. Every word
on the page is produced here from those numbers by fixed templates, so the
text cannot say anything the grades do not (D-004).
"""

from __future__ import annotations

from dataclasses import dataclass

from agentpredict.grading import StoredCard
from agentpredict.web import fmt
from agentpredict.web.queries import _label

__all__ = ["ReportView", "BoutRow", "Miss", "view", "tally", "miss_text", "chance"]


@dataclass(frozen=True)
class BoutRow:
    url: str
    winner: dict            # {"name", "slug"}
    loser: dict
    method: str | None
    end_round: int | None
    end_time_s: int | None
    on_winner: dict[str, float]     # forecaster → probability it gave the winner


@dataclass(frozen=True)
class Miss:
    label: str              # forecaster's display name
    winner: str
    loser: str
    on_winner: float
    method: str | None
    url: str


@dataclass(frozen=True)
class ReportView:
    card: StoredCard
    sentences: list[str]
    forecasters: list[dict]         # the stored rows plus "label" and "picked"
    columns: list[tuple[str, str]]  # (forecaster, label) for the bout table, best first
    bouts: list[BoutRow]
    misses: list[Miss]
    ungraded: list[dict]            # stored bout dicts with a "why_not"
    entries: list[dict]             # every counted ledger entry, for checking against the ledger


def _count(value: float) -> str:
    return f"{value:g}"


def tally(row: dict) -> str:
    """'8 of 12' for a stored forecaster row."""
    return f"{_count(row['credit'])} of {row['bouts']}"


def _fights(n: int) -> str:
    return "the one fight" if n == 1 else f"the {n} fights"


def _named(forecaster: str, *, start: bool = False) -> str:
    """The name as it reads inside a sentence: our own model takes an article."""
    label = _label(forecaster)
    if not forecaster.startswith("model/"):
        return label
    return f"{'The' if start else 'the'} {label}"


def _sentences(body: dict) -> list[str]:
    rows = body["forecasters"]
    graded = sum(b["graded"] for b in body["bouts"])
    if not rows:
        return ["No fight on this card could be scored: none of the fights we had picks for "
                "ended with a winner."]
    out = []
    # Our own model first, then the market: the page is about how we did.
    for row in sorted(rows, key=lambda r: (not r["forecaster"].startswith("model/"), r["forecaster"])):
        label, n = _named(row["forecaster"], start=True), row["bouts"]
        if n == 1:
            verdict = "picked the winner" if row["credit"] == 1 else (
                "missed the winner" if row["credit"] == 0 else "called it a coin flip")
            where = "the one fight" if graded == 1 else f"the one fight it had a pick on, out of {graded}"
            out.append(f"{label} {verdict} in {where}.")
        elif n == graded:
            out.append(f"{label} picked {_count(row['credit'])} of {n} winners.")
        else:
            out.append(f"{label} had picks on {n} of the {graded} fights and got "
                       f"{_count(row['credit'])} right.")
    for pair in body["head_to_head"]:
        first, second = _named(pair["first"]), _named(pair["second"])
        a, b = pair["first_log_loss"], pair["second_log_loss"]
        where = f"On {_fights(pair['bouts'])} both picked"
        if abs(a - b) < 0.0005:
            out.append(f"{where}, {first} and {second} were equally close.")
            continue
        better, worse = (first, second) if a < b else (second, first)
        closer = pair["first_closer"] if a < b else pair["second_closer"]
        detail = "" if pair["bouts"] == 1 else (
            f": it gave the winner the better chance in {closer} of them")
        out.append(f"{where}, {better} was closer than {worse}{detail}.")
    out.append("One card does not prove much: a couple of upsets can swing it either way. "
               "The running record is on the scoreboard.")
    return out


def _column_labels(forecasters: list[str]) -> list[tuple[str, str]]:
    """Short table headings: 'Model' and 'Market' while there is one of each kind."""
    kinds = [name.partition("/")[0] for name in forecasters]
    short = {"model": "AI Model", "market": "Market"}
    return [(name, short[kind] if kinds.count(kind) == 1 and kind in short else _label(name))
            for name, kind in zip(forecasters, kinds, strict=True)]


def chance(prob: float) -> str:
    """A whole percent, except near a coin flip, where the side it leaned matters."""
    whole = fmt.pct(prob)
    return f"{prob * 100:.1f}%" if whole == "50%" and prob != 0.5 else whole


def view(card: StoredCard) -> ReportView:
    body = card.body
    slug = body["event"]["slug"]
    columns = _column_labels([f["forecaster"] for f in body["forecasters"]])
    forecasters = [{**f, "label": _label(f["forecaster"]), "picked": tally(f)}
                   for f in body["forecasters"]]

    bouts, misses, ungraded, entries = [], [], [], []
    for bout in body["bouts"]:
        url = f"/events/{slug}/{bout['a']['slug']}-vs-{bout['b']['slug']}"
        for forecast in bout["forecasts"]:
            entries.append({**forecast, "url": url, "a": bout["a"]["name"], "b": bout["b"]["name"]})
        if not bout["graded"]:
            if bout["why_not"]:
                ungraded.append(bout)
            continue
        winner, loser = (bout["a"], bout["b"]) if bout["outcome"] == "a" else (bout["b"], bout["a"])
        on_winner = {f["forecaster"]: f["prob_winner"] for f in bout["forecasts"]}
        bouts.append(BoutRow(url, winner, loser, bout["method"], bout["end_round"],
                             bout["end_time_s"], on_winner))
        misses.extend(Miss(_named(name, start=True), winner["name"], loser["name"], p, bout["method"], url)
                      for name, p in on_winner.items() if p < 0.5)
    misses.sort(key=lambda m: (m.on_winner, m.label))
    return ReportView(card, _sentences(body), forecasters, columns, bouts, misses[:5], ungraded,
                      entries)


_WON_BY = {"KO/TKO": "by knockout", "SUB": "by submission", "U-DEC": "by unanimous decision",
           "S-DEC": "by split decision", "M-DEC": "by majority decision",
           "DOC": "by doctor stoppage", "DQ": "by disqualification"}


def miss_text(miss: Miss) -> str:
    how = _WON_BY.get(miss.method or "")
    text = (f"{miss.label} gave {miss.winner} a {chance(miss.on_winner)} chance against "
            f"{miss.loser}. {miss.winner} won{' ' + how if how else ''}.")
    return text.replace("..", ".")          # a name ending in "Jr." at the end of a sentence