"""What the language model is told. Bump ``PROMPT_VERSION`` with any change here or in
:func:`agentpredict.analysis.facts.sheet`: it is stored with every note, so the notes a
given wording produced can be found and rewritten.

The rules repeat what the check enforces (:mod:`.check`); telling the model
is what keeps the retry rate low, checking is what makes it safe.
"""

from __future__ import annotations

from . import facts
from .notes import MOVE

__all__ = ["PROMPT_VERSION", "messages"]

PROMPT_VERSION = "2"

_RULES = """\
Rules:
- One paragraph of plain prose, 80 to 120 words. No headings, lists, markdown or quotation marks.
- Use only the fact sheet. Add nothing from memory: no nationalities, nicknames, titles, rankings, gyms, fighting styles, earlier fights or any event that is not on the sheet.
- Copy every number exactly as the sheet prints it, in digits. Do no arithmetic of your own: no differences, sums, averages, ratios or counts that the sheet does not already state. If you want to compare two numbers, quote both.
- A percentage on the sheet stays a percentage and "points" stay points. "Worth N points alone" describes one group of inputs by itself; never add these up or call them a share of the forecast.
- A group of inputs is described only by which way it moves the forecast. Never turn it into a claim about a fighter: do not write that someone has more experience, better striking or better grappling because a group moves the forecast their way. Facts about a fighter come only from that fighter's own lines and the comparisons.
- Use each fighter's full name, spelled as on the sheet, the first time; after that the family name alone reads better. Prefer the name to he or she.
- The forecast is our statistical model's. You do not have a forecast of your own: do not predict a winner, a method or a round, and do not change or soften the model's numbers.
- No betting advice and none of its vocabulary: do not write bet, betting, lock, wager or units. Call the market "the market" or by its name.
- State each fact once. Name the market (for example Polymarket) the first time it comes up.
- Neutral and plain. No hype, no cliches, no guarantees. Do not address the reader. End on a fact, not on a summary of the matchup.
- Output only the paragraph."""

_PREVIEW = f"""\
You write a short preview note for a UFC forecasting website. You are given a fact sheet about one bout, assembled by code from our database. Put it into plain prose for a reader who follows the sport.

What the note must do:
- Say what our model's forecast is, with both percentages, and which one or two groups of inputs lean it that way.
- If the sheet gives a firm market price, say where the market stands and state the gap exactly as the sheet words it. If the price is not firm or there is none, say so in a few words and move on.
- Pick the two or three facts from the records, career rates, recent results or comparisons that best show why the bout looks the way it does. Do not list everything.

{_RULES}"""

_MOVE = f"""\
You write a short note for a UFC forecasting website about a market price that has moved. You are given a fact sheet about the bout and the move, assembled by code from our database. Put it into plain prose.

What the note must do, in this order:
- Say what moved: on which market, whose price, from what percentage to what percentage, by how many points, over what period.
- Say what our data shows about the cause. If the sheet says our data shows no cause, say plainly that we do not know why the price moved. Never suggest a reason yourself: no news, injuries, weigh-ins, camp reports, rumours, late money or quotes.
- Say what our model's forecast is, with both percentages, and state the gap between the model and the market after the move exactly as the sheet words it. The model does not react to prices.
- In one sentence, name the one or two groups of inputs that move the model's forecast most, so the reader can see why the model stands where it does.

{_RULES}"""


def messages(basis: dict) -> tuple[str, str]:
    """(system prompt, user message) for a note written from ``basis``."""
    system = _MOVE if basis["kind"] == MOVE else _PREVIEW
    return system, f"FACT SHEET\n\n{facts.sheet(basis)}\n\nWrite the note."
