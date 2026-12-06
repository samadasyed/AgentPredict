"""The automatic check a written note must pass before it is stored (D-012).

The language model is fluent and usually right, which is the dangerous kind
of wrong: about one output in eight of the unchecked benchmark carried a bad
number. So nothing it writes is trusted. A note passes only if

* every number in it is printed on the sheet it was written from, a
  percentage as a percentage and a count of points as points;
* it names both fighters in full and no person or place the sheet does not,
  and uses no pronoun of the wrong gender;
* it is 60 to 140 words of prose, with no field names, JSON or markdown;
* it gives no betting advice, does not speculate about news or injuries, and does
  not say a fighter has an advantage or an edge;
* it states what it was asked to state: the model's forecast, and for a price
  move the two prices and, when our data shows no cause, that the cause is
  not known.

What this cannot catch is a right number attached to the wrong thing ("53%
of takedowns" for a strike accuracy of 53%). The sheet is kept short and
labelled to make that unlikely, and the page shows the facts beside the note.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import facts
from .notes import MOVE

__all__ = ["Check", "check", "MIN_WORDS", "MAX_WORDS"]

MIN_WORDS, MAX_WORDS = 60, 140

_NUMBER = re.compile(
    r"(?<![\w.,])(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?"                      # 1,000 | 12 | 3.41
    r"(?:\s?(%|per\s?cent\b)|[\s-](?:percentage[\s-])?(point|pt)s?\b)?", re.IGNORECASE)
_WORD = re.compile(r"[^\W\d_]+(?:[-'’][^\W\d_]+)*")
_NUMBER_WORDS = {
    "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "twenty": 20,
    "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
    "ninety": 90, "third": 3, "fourth": 4, "fifth": 5,
}
# Capitalised words that are not facts about anyone.
_PLAIN_CAPITALS = {
    "UFC", "MMA", "UTC", "KO", "TKO", "NC", "AI", "Polymarket", "Octagon", "January", "February", "March",
    "April", "May", "June", "July", "August", "September", "October", "November", "December",
    "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday",
}
_NOT_A_SENTENCE_END = {"vs", "St", "Dr", "Mr", "Ms"}
_SENTENCE_END = re.compile(r"[.!?:;][\"”’)]*(\s|$)")
_BETTING = re.compile(r"\b(bets?|betting|bettors?|locks?|wagers?|wagering|units?|parlays?)\b",
                      re.IGNORECASE)
_SPECULATION = re.compile(
    r"\b(injur\w*|rumou?r\w*|reportedly|insiders?|news|according to|sources (say|said)|"
    r"sharp money|weigh-?ins?)\b", re.IGNORECASE)
_PRONOUNS = {"M": re.compile(r"\b(she|her|hers|herself)\b", re.IGNORECASE),
             "F": re.compile(r"\b(he|him|his|himself)\b", re.IGNORECASE)}
_MARKUP = re.compile(r"[{}\[\]`*#|<>]|\w_\w|\"\s*:|^\s*[-•]\s", re.MULTILINE)
# A factor turned into a claim about a fighter ("his striking advantage"): the factor can
# lean toward the fighter with less of the thing, so the words are banned outright.
_CLAIMS = re.compile(r"\b(advantages?|edges?|superior\w*|more experienced?)\b", re.IGNORECASE)
# "We do not know why": a sentence about the cause that also says no.
_CAUSE = re.compile(r"\b(cause[sd]?|reasons?|why|explain\w*|explanation|accounts? for)\b",
                    re.IGNORECASE)
_NEGATION = re.compile(r"\b(not|no|nothing|none|unknown|unclear|unexplained|cannot)\b|n't",
                       re.IGNORECASE)


@dataclass(frozen=True)
class Check:
    words: int
    problems: tuple[str, ...]            # empty when the note passed

    @property
    def passed(self) -> bool:
        return not self.problems

    def as_dict(self) -> dict:
        return {"passed": self.passed, "words": self.words, "problems": list(self.problems)}


def _numbers(text: str) -> list[tuple[float, str, str]]:
    """(value, kind, as written) for each number: kind is 'percent', 'points' or 'plain'."""
    out = []
    for match in _NUMBER.finditer(text):
        whole, fraction, percent, points = match.groups()
        value = float(whole.replace(",", "") + (fraction or ""))
        kind = "percent" if percent else "points" if points else "plain"
        out.append((value, kind, match.group(0).strip()))
    return out


def _number_problems(text: str, sheet: str) -> list[str]:
    printed: dict[str, set[float]] = {"percent": set(), "points": set(), "plain": set()}
    for value, kind, _ in _numbers(sheet):
        printed[kind].add(value)
        printed["plain"].add(value)
    problems = [f"number not in the facts: {written}" for value, kind, written in _numbers(text)
                if value not in printed[kind]]
    for word in _WORD.findall(text):
        value = _NUMBER_WORDS.get(word.lower())
        if value is not None and value not in printed["plain"]:
            problems.append(f"number not in the facts: {word}")
    return problems


def _capitalised(text: str) -> list[tuple[str, bool, str | None]]:
    """(word, starts a sentence, the word right before it) for each capitalised word.

    The third item is set only when nothing but a space separates the two words.
    """
    out, previous_end, previous_word = [], None, ""
    for match in _WORD.finditer(text):
        word = re.sub(r"['’]s$", "", match.group(0))
        between = text[previous_end:match.start()] if previous_end is not None else ""
        ended = bool(_SENTENCE_END.search(between)) and previous_word not in _NOT_A_SENTENCE_END
        starts = previous_end is None or ended or "\n" in between
        if word[0].isupper():
            out.append((word, starts, previous_word if between == " " else None))
        previous_end, previous_word = match.end(), word
    return out


def _name_problems(text: str, basis: dict, sheet: str) -> list[str]:
    problems = [f"fighter not named in full: {basis[side]['name']}" for side in ("a", "b")
                if basis[side]["name"] not in text]
    known = {word for word, _, _ in _capitalised(sheet)} | _PLAIN_CAPITALS
    known |= {part for word in known for part in word.split("-")}
    people = [basis["a"]["name"], basis["b"]["name"]]
    people += [bout["opponent"] for side in ("a", "b") for bout in basis[side]["last_five"]]
    people += [change["was_to_face"] for change in basis["opponent_changes"]]
    pairs = {pair for name in people
             for pair in zip(_WORD.findall(name), _WORD.findall(name)[1:], strict=False)}
    name_words = {word for name in people for word in _WORD.findall(name)}
    for word, starts, before in _capitalised(text):
        if word not in known and not all(
                part in known for part in word.split("-") if part[:1].isupper()):
            if not starts:
                problems.append(f"name not in the facts: {word}")
        # Two name words side by side must belong to one person: "Charles Lopes" is nobody.
        elif before in name_words and word in name_words and (before, word) not in pairs:
            problems.append(f"name not in the facts: {before} {word}")
    return problems


def _required_problems(text: str, basis: dict) -> list[str]:
    """A note has a job: say what the model says, and for a move, what moved and why (not)."""
    problems = []
    stated = {value for value, kind, _ in _numbers(text) if kind == "percent"}
    model, move = basis["model"], basis.get("move")
    if model and not stated & {model["pct_a"], model["pct_b"]}:
        problems.append("does not state the model's forecast")
    if basis["kind"] == MOVE:
        if not {move["from_pct"], move["to_pct"]} <= stated:
            problems.append("does not state the price before and after")
        if move["cause"] is None and not any(
                _CAUSE.search(sentence) and _NEGATION.search(sentence)
                for sentence in _SENTENCE_END.split(text) if sentence):
            problems.append("does not say the cause is unknown")
    return problems


def check(text: str, basis: dict) -> Check:
    sheet = facts.sheet(basis)
    words = len(text.split())
    problems = []
    if not MIN_WORDS <= words <= MAX_WORDS:
        problems.append(f"length: {words} words, outside {MIN_WORDS} to {MAX_WORDS}")
    if text and text.rstrip()[-1] not in ".!?":
        problems.append("does not end with a full sentence")
    if found := _MARKUP.search(text):
        problems.append(f"field name, JSON or markup: {found.group(0).strip()}")
    problems += _number_problems(text, sheet)
    problems += _name_problems(text, basis, sheet)
    problems += [f"betting language: {word}" for word in
                 dict.fromkeys(m.group(0).lower() for m in _BETTING.finditer(text))]
    problems += [f"speculation: {word}" for word in
                 dict.fromkeys(m.group(0).lower() for m in _SPECULATION.finditer(text))]
    problems += [f"claim about a fighter from a factor: {word}" for word in
                 dict.fromkeys(m.group(0).lower() for m in _CLAIMS.finditer(text))]
    if (wrong := _PRONOUNS.get(basis["bout"]["gender"])) and (found := wrong.search(text)):
        problems.append(f"wrong pronoun: {found.group(0).lower()}")
    problems += _required_problems(text, basis)
    return Check(words, tuple(dict.fromkeys(problems)))
