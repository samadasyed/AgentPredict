"""A basis put into fixed words, three ways.

* :func:`sheet` is what the language model is given: the facts as labelled
  lines, numbers printed the way the site prints them. The research found the
  model copying field names and mislabelling statistics when handed raw JSON
  (D-012), so it never sees any. The check afterwards allows a number only if
  it is printed here.
* :func:`evidence` is the short list shown under a note on the bout page.
* :func:`fallback` is the note itself when the language model cannot be used:
  plain, repetitive, and unable to be wrong about a number.

One module holds all three so they cannot drift apart in what they say.
"""

from __future__ import annotations

from datetime import date

from agentpredict.web import fmt
from agentpredict.web.queries import Record, _label

from .basis import STOPPAGES
from .notes import MOVE

__all__ = ["sheet", "evidence", "fallback", "bout_name"]

_VENUES = {"polymarket": "Polymarket"}
_BY = {"KO/TKO": "by KO/TKO", "SUB": "by submission", "U-DEC": "by unanimous decision",
       "S-DEC": "by split decision", "M-DEC": "by majority decision",
       "DOC": "by doctor stoppage", "DQ": "by disqualification"}
_RESULT = {"win": "win over", "loss": "loss to", "draw": "draw with", "nc": "no contest against"}


def _tidy(text: str) -> str:
    return text.replace("..", ".")          # a name ending in "Jr." at the end of a sentence


def _n(count: int, noun: str, plural: str | None = None) -> str:
    return f"{count} {noun if count == 1 else plural or noun + 's'}"


def bout_name(basis: dict) -> str:
    return f"{basis['a']['name']} vs. {basis['b']['name']}"


def _venue(basis: dict) -> str:
    market = basis.get("market")
    return _VENUES.get(market["venue"], market["venue"]) if market else "Polymarket"


def _division(basis: dict) -> str:
    bout = basis["bout"]
    kind = ("interim title bout" if bout["interim_title"] else
            "title bout" if bout["title_fight"] else "bout")
    return f"{bout['weight_class'] or 'Catchweight'} {kind}"


def _both(a: str, b: str, split: dict) -> str:
    return f"{a} {split['pct_a']}%, {b} {split['pct_b']}%"


def _gap(gap: dict, against: str) -> str:
    if gap["model_higher_on"] is None:
        return f"the model and {against} are within a point of each other"
    return (f"the model is {_n(gap['points'], 'point')} higher on {gap['model_higher_on']} "
            f"than {against}")


def _record(fighter: dict) -> str:
    return str(Record(**fighter["record"]))


def _had_bouts(fighter: dict) -> bool:
    return sum(fighter["record"].values()) > 0


def _factor(factor: dict) -> str:
    if factor["favours"] is None:
        return f"{factor['name']} moves the forecast neither way"
    return (f"{factor['name']} moves the forecast toward {factor['favours']} "
            f"(worth {_n(factor['points'], 'point')} alone)")


def _cause(change: dict) -> str:
    return (f"{change['fighter']} was first scheduled to face {change['was_to_face']}; that bout "
            f"was cancelled, recorded {fmt.utc_time(change['recorded_at'])}")


def _period(move: dict) -> str:
    return f"{fmt.utc_time(move['from_at'])} to {fmt.utc_time(move['to_at'])}"


# ── the sheet given to the language model ────────────────────────────────────


def _bout_lines(basis: dict) -> list[str]:
    rounds = basis["bout"]["rounds"]
    return ["BOUT",
            f"{bout_name(basis)}. {_division(basis)}"
            f"{f', scheduled for {rounds} rounds' if rounds else ''}. "
            f"Card: {basis['event']['name']}, {fmt.long_date(basis['event']['date'])}."]


def _move_lines(basis: dict) -> list[str]:
    move, gap = basis["move"], basis["gap"]
    lines = ["PRICE MOVE",
             f"{_venue(basis)}'s price for {move['fighter']} to beat {move['other']} rose from "
             f"{move['from_pct']}% to {move['to_pct']}%: a move of {_n(move['points'], 'point')} "
             f"in {_n(move['hours'], 'hour')} ({_period(move)}). The price is firm: a tight "
             "spread and real money traded."]
    if gap:
        lines.append(f"After the move, {_gap(gap, 'the market')}.")
    lines.append(f"Cause shown by our data: {_cause(move['cause'])}." if move["cause"] else
                 "Cause: our data shows no cause for this move. We do not know why the price moved.")
    return lines


def _forecast_lines(basis: dict) -> list[str]:
    model, a, b = basis["model"], basis["a"]["name"], basis["b"]["name"]
    if model is None:
        return ["OUR MODEL'S FORECAST", "The model has no forecast for this bout."]
    lean = f"The model favours {model['favours']}." if model["favours"] else "The model has it even."
    lines = [f"OUR MODEL'S FORECAST (frozen {fmt.utc_time(model['issued_at'])})",
             f"{_both(a, b, model)}. {lean}"]
    if model["factors"]:
        lines.append('Groups of inputs behind the forecast, largest first. "Worth alone" is how '
                     "far a group would move an even fight by itself; the groups pull against "
                     "each other and do not add up to the forecast. A group can move the "
                     "forecast toward the fighter who has less of something, so a line below is "
                     "not a fact about either fighter.")
        lines += [f"- {_factor(f)}" for f in model["factors"]]
    return lines


def _market_lines(basis: dict) -> list[str]:
    market, gap = basis["market"], basis["gap"]
    if market is None:
        return ["MARKET PRICE", "There is no market price for this bout."]
    head = f"MARKET PRICE ({_venue(basis)}, as of {fmt.utc_time(market['observed_at'])})"
    prices = _both(basis["a"]["name"], basis["b"]["name"], market)
    if not market["firm"]:
        return [head, f"{prices}, but this is not a firm price ({market['why_not_firm']}), so we "
                      "do not treat it as a forecast and state no gap."]
    lines = [head, f"{prices}. This is a firm price: a tight spread and real money traded."]
    if gap:
        lines.append(f"Gap: {_gap(gap, 'the market')}.")
    return lines


def _measurements(fighter: dict) -> str:
    parts = []
    if fighter["age"] is not None:
        parts.append(f"Age on fight night {fighter['age']}.")
    if fighter["height_in"] is not None:
        feet, inches = divmod(round(fighter["height_in"]), 12)
        parts.append(f"Height {feet} feet {_n(inches, 'inch', 'inches')}.")
    if fighter["reach_in"] is not None:
        parts.append(f"Reach {fighter['reach_in']:g} inches.")
    if fighter["stance"]:
        parts.append(f"Stance {fighter['stance']}.")
    return " ".join(parts) or "Age and measurements are not on record."


def _career(career: dict) -> str | None:
    parts = []
    if career["strikes_landed_per_min"] is not None:
        parts.append(f"lands {career['strikes_landed_per_min']:.2f} significant strikes per minute")
    if career["strikes_absorbed_per_min"] is not None:
        parts.append(f"absorbs {career['strikes_absorbed_per_min']:.2f} per minute")
    if career["strike_accuracy_pct"] is not None:
        parts.append(f"strike accuracy {career['strike_accuracy_pct']}%")
    if career["takedowns_per_15_min"] is not None:
        parts.append(f"{career['takedowns_per_15_min']:.2f} takedowns landed per 15 minutes")
    if career["takedown_defence_pct"] is not None:
        parts.append(f"takedown defence {career['takedown_defence_pct']}% "
                     f"(of {_n(career['takedowns_faced'], 'attempt')} faced)")
    if not parts:
        return None
    return f"Career rates from {_n(career['bouts'], 'UFC bout')}: {', '.join(parts)}."


def _result(bout: dict) -> str:
    how = _BY.get(bout["method"] or "")
    stopped = bout["method"] in STOPPAGES and bout["result"] in ("win", "loss")
    where = f" in round {bout['round']}" if stopped and bout["round"] else ""
    return f"{_RESULT[bout['result']]} {bout['opponent']}{' ' + how if how else ''}{where}"


def _recent(fighter: dict) -> str:
    recent = fighter["recent"]
    text = f"{_n(recent['wins'], 'win')}, {_n(recent['losses'], 'loss', 'losses')}"
    stoppages = [f"{recent[key]} of the {noun} by stoppage"
                 for key, noun in (("wins_by_stoppage", "wins"), ("losses_by_stoppage", "losses"))
                 if recent[key]]
    return text + (f"; {' and '.join(stoppages)}" if stoppages else "")


def _fighter_lines(fighter: dict, *, brief: bool) -> list[str]:
    lines = [f"FIGHTER: {fighter['name']}"]
    if not _had_bouts(fighter):
        return [*lines, "No UFC bouts on record: this is a UFC debut.", _measurements(fighter)]
    record = fighter["record"]
    extra = f", plus {_n(record['no_contests'], 'no contest')}" if record["no_contests"] else ""
    lines.append(f"UFC record {record['wins']}–{record['losses']}–{record['draws']} "
                 f"(wins–losses–draws){extra}. {_measurements(fighter)}")
    if brief:
        return lines
    if fighter["career"] and (career := _career(fighter["career"])):
        lines.append(career)
    count = fighter["recent"]["bouts"]
    if count == 1:
        return [*lines, f"Only UFC bout: {_result(fighter['last_five'][0])}."]
    results = "; ".join(_result(bout) for bout in fighter["last_five"])
    return [*lines, f"Last {count} UFC bouts, most recent first: {results}.",
            f"In those {count}: {_recent(fighter)}."]


def _inches(value: float) -> str:
    return f"{value:g} {'inch' if value == 1 else 'inches'}"


def _edges(basis: dict) -> list[str]:
    """Who is older, longer and taller, each as a clause without its full stop."""
    edges, out = basis["edges"], []
    if edges["age"]:
        out.append(f"{edges['age']['fighter']} is older by {_n(edges['age']['years'], 'year')}")
    if edges["reach"]:
        out.append(f"{edges['reach']['fighter']} has the longer reach by "
                   f"{_inches(edges['reach']['inches'])}")
    if edges["height"]:
        out.append(f"{edges['height']['fighter']} is taller by "
                   f"{_inches(edges['height']['inches'])}")
    return out


def _comparison_lines(basis: dict) -> list[str]:
    out = [f"{edge}." for edge in _edges(basis)]
    out += [f"On record: {_cause(change)}." for change in basis["opponent_changes"]]
    return ["COMPARISONS (already worked out; make no others)", " ".join(out)] if out else []


def sheet(basis: dict) -> str:
    """The facts as the language model reads them. A price-move note gets the move first
    and the fighters in brief, so that it stays about the move."""
    is_move = basis["kind"] == MOVE
    blocks = [_bout_lines(basis)]
    if is_move:
        blocks.append(_move_lines(basis))
    blocks.append(_forecast_lines(basis))
    if not is_move:
        blocks.append(_market_lines(basis))
    blocks += [_fighter_lines(basis[side], brief=is_move) for side in ("a", "b")]
    if not is_move:
        blocks.append(_comparison_lines(basis))
    return _tidy("\n\n".join("\n".join(block) for block in blocks if block))


# ── the list under a note ────────────────────────────────────────────────────


def _model_fact(basis: dict) -> str | None:
    model = basis["model"]
    if model is None:
        return None
    return (f"{_label(model['forecaster'])}: {_both(basis['a']['name'], basis['b']['name'], model)} "
            f"(frozen {fmt.utc_time(model['issued_at'])}).")


def _market_fact(basis: dict) -> str | None:
    market = basis["market"]
    if market is None:
        return None
    prices = _both(basis["a"]["name"], basis["b"]["name"], market)
    when = f"as of {fmt.utc_time(market['observed_at'])}"
    if not market["firm"]:
        return f"{_venue(basis)}: {prices} {when}; not a firm price ({market['why_not_firm']})."
    return f"{_venue(basis)}: {prices} {when}."


def _record_fact(basis: dict) -> str:
    def one(fighter: dict) -> str:
        return f"{fighter['name']} {_record(fighter) if _had_bouts(fighter) else 'makes a UFC debut'}"
    return f"UFC records: {one(basis['a'])}; {one(basis['b'])}."


def _recent_fact(basis: dict) -> str | None:
    parts = [f"{f['name']} {_n(f['recent']['wins'], 'win')}, "
             f"{_n(f['recent']['losses'], 'loss', 'losses')} in {f['recent']['bouts']}"
             for f in (basis["a"], basis["b"]) if _had_bouts(f)]
    return f"Most recent UFC bouts: {'; '.join(parts)}." if parts else None


def _bout_fact(basis: dict) -> str:
    rounds = basis["bout"]["rounds"]
    return (f"{_division(basis)}{f', {rounds} rounds' if rounds else ''}: "
            f"{basis['event']['name']}, {fmt.short_date(basis['event']['date'])}.")


def evidence(basis: dict) -> list[str]:
    """Four to six facts the note rests on, most important first."""
    model, gap, move = basis["model"], basis["gap"], basis.get("move")
    facts: list[str | None] = []
    if move:
        facts.append(f"{_venue(basis)}, {move['fighter']} to win: {move['from_pct']}% to "
                     f"{move['to_pct']}%, {_n(move['points'], 'point')} in "
                     f"{_n(move['hours'], 'hour')} ({_period(move)}).")
        facts.append(_model_fact(basis))
        if gap:
            facts.append(f"After the move, {_gap(gap, 'the market')}.")
        facts.append(f"Cause in our data: {_cause(move['cause'])}." if move["cause"]
                     else "Cause: none shown by our data.")
        facts.append(_record_fact(basis))
    else:
        facts += [_model_fact(basis), _market_fact(basis) or "No market price for this bout."]
        if gap:
            facts.append(f"Gap: {_gap(gap, 'the market')}.")
        if model and model["factors"] and model["factors"][0]["favours"]:
            facts.append(f"Largest group of inputs: {_factor(model['factors'][0])}.")
        facts += [_record_fact(basis), _recent_fact(basis)]
    found = [fact for fact in facts if fact]
    if len(found) < 4:                           # two debutants and no market leave little to say
        found.append(_bout_fact(basis))
    return [_tidy(fact) for fact in found[:6]]


# ── the note when no language model can be used ──────────────────────────────


def _recent_clause(fighter: dict) -> str:
    if not _had_bouts(fighter):
        return f"{fighter['name']} has no UFC bouts on record"
    recent = fighter["recent"]
    last = ("won the only one" if recent["wins"] else "did not win the only one"
            ) if recent["bouts"] == 1 else f"won {recent['wins']} of the last {recent['bouts']}"
    return f"{fighter['name']} is {_record(fighter)} in the UFC and {last}"


def _model_sentence(basis: dict, where: str = "") -> str:
    """The forecast, favoured fighter first; ``where`` places the bout in a preview."""
    model, a, b = basis["model"], basis["a"]["name"], basis["b"]["name"]
    if model is None:
        return f"Our model has no forecast for {a} against {b}{where}."
    if model["favours"] is None:
        return f"Our model has it even{where}: {_both(a, b, model)}."
    ahead, behind = (a, b) if model["favours"] == a else (b, a)
    high, low = sorted((model["pct_a"], model["pct_b"]), reverse=True)
    return f"Our model gives {ahead} {high}% and {behind} {low}%{where}."


def _factor_sentence(basis: dict) -> str | None:
    """The largest group of inputs on each side, the favoured fighter's first."""
    model = basis["model"]
    names = sorted((basis["a"]["name"], basis["b"]["name"]),
                   key=lambda name: name != model["favours"])
    top = [next((f["name"] for f in model["factors"] if f["favours"] == name), None)
           for name in names]
    parts = [f"{group} leans most toward {name}"
             for group, name in zip(top, names, strict=True) if group]
    if not parts:
        return None
    return f"Of the groups of inputs behind that forecast, {' and '.join(parts)}."


def _market_sentence(basis: dict) -> str:
    market, gap = basis["market"], basis["gap"]
    if market is None:
        return "There is no market price for this bout yet."
    if not market["firm"]:
        return (f"{_venue(basis)} shows a price, but it is not firm "
                f"({market['why_not_firm']}), so we do not compare the model with it.")
    prices = f"{_venue(basis)} has {_both(basis['a']['name'], basis['b']['name'], market)}"
    return f"{prices}, so {_gap(gap, 'the market')}." if gap else f"{prices}."


def _move_sentences(basis: dict) -> list[str]:
    move, model = basis["move"], basis["model"]
    out = [f"{_venue(basis)}'s price for {move['fighter']} to beat {move['other']} rose from "
           f"{move['from_pct']}% to {move['to_pct']}%, a move of {_n(move['points'], 'point')} "
           f"in {_n(move['hours'], 'hour')} ({_period(move)}).",
           f"Our data shows one change in that time: {_cause(move['cause'])}." if move["cause"]
           else "Nothing in our data shows a cause, so we do not know why the price moved.",
           _model_sentence(basis)]
    if model:
        out.append("That forecast comes from results and statistics and does not follow the "
                   f"price. After the move, {_gap(basis['gap'], 'the market')}.")
    return out


def _preview_sentences(basis: dict) -> list[str]:
    day = date.fromisoformat(basis["event"]["date"])
    out = [_model_sentence(basis, f" in their {_division(basis)} at {basis['event']['name']} "
                                  f"on {day:%B} {day.day}")]
    if basis["model"] and (factors := _factor_sentence(basis)):
        out.append(factors)
    return [*out, _market_sentence(basis)]


def fallback(basis: dict) -> str:
    """The template note: every sentence is a fixed pattern around numbers from the basis.

    It leads with the forecast or the move, because the home page quotes a
    note's first sentence.
    """
    is_move = basis["kind"] == MOVE
    sentences = _move_sentences(basis) if is_move else _preview_sentences(basis)
    sentences.append(f"{_recent_clause(basis['a'])}; {_recent_clause(basis['b'])}.")
    if not is_move and (edges := _edges(basis)):
        sentences.append(f"{'; '.join(edges)}.")
    return _tidy(" ".join(sentences))
