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


def _bouts(n: int) -> str:
    return "the one bout" if n == 1 else f"the {n} bouts"


def _sentences(body: dict) -> list[str]:
    rows = body["forecasters"]
    graded = sum(b["graded"] for b in body["bouts"])
    if not rows:
        return ["No bout on this card could be graded: none of the bouts that were forecast "
                "ended with a winner."]
    out = []
    # Our own forecasters first, then the market: the page is about how we did.
    for row in sorted(rows, key=lambda r: (not r["forecaster"].startswith("model/"), r["forecaster"])):
        label = _label(row["forecaster"])
        scope = "" if row["bouts"] == graded else f" it forecast, out of {graded} decided on the card"
        if row["bouts"] == 1:
            verdict = "picked the winner" if row["credit"] == 1 else (
                "missed the winner" if row["credit"] == 0 else "called it a coin flip")
            out.append(f"{label} {verdict} in the one bout{scope or ' it forecast'}.")
        else:
            out.append(f"{label} picked {_count(row['credit'])} of {row['bouts']} winners{scope} "
                       f"(log loss {row['log_loss']:.3f}).")
    for pair in body["head_to_head"]:
        first, second = _label(pair["first"]), _label(pair["second"])
        a, b = pair["first_log_loss"], pair["second_log_loss"]
        where = f"On {_bouts(pair['bouts'])} both forecast"
        if abs(a - b) < 0.0005:
            out.append(f"{where}, {first} and {second} scored the same.")
            continue
        better, worse = (first, second) if a < b else (second, first)
        closer = pair["first_closer"] if a < b else pair["second_closer"]
        detail = "" if pair["bouts"] == 1 else f" and gave the winner the higher chance in {closer} of them"
        out.append(f"{where}, {better} did better than {worse} "
                   f"(log loss {min(a, b):.3f} against {max(a, b):.3f}){detail}.")
    out.append("One card is a small sample: a few upsets decide it either way. "
               "The running record is on the scoreboard.")
    return out


def _column_labels(forecasters: list[str]) -> list[tuple[str, str]]:
    """Short table headings: 'Model' and 'Market' while there is one of each kind."""
    kinds = [name.partition("/")[0] for name in forecasters]
    short = {"model": "Model", "market": "Market"}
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
        misses.extend(Miss(_label(name), winner["name"], loser["name"], p, bout["method"], url)
                      for name, p in on_winner.items() if p < 0.5)
    misses.sort(key=lambda m: (m.on_winner, m.label))
    return ReportView(card, _sentences(body), forecasters, columns, bouts, misses[:5], ungraded,
                      entries)


_WON_BY = {"KO/TKO": "by knockout", "SUB": "by submission", "U-DEC": "by unanimous decision",
           "S-DEC": "by split decision", "M-DEC": "by majority decision",
           "DOC": "by doctor stoppage", "DQ": "by disqualification"}


def miss_text(miss: Miss) -> str:
    how = _WON_BY.get(miss.method or "")
    return (f"{miss.label} gave {miss.winner} {chance(miss.on_winner)} against {miss.loser}; "
            f"{miss.winner} won{' ' + how if how else ''}.")
