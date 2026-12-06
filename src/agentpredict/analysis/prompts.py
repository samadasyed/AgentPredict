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

PROMPT_VERSION = "3"

_RULES = """\
How to write it:
- One paragraph, 80 to 120 words. No headings, lists, markdown or quotation marks.
- Plain English, the way you would explain a fight to a friend who watches the UFC. Short sentences. Everyday words: say fight, not bout or matchup; pick or prediction, not forecast; chance, not probability. No jargon, no hype, no cliches.
- Call our model "our AI model" the first time and "the model" after that.

Hard rules:
- Use only the fact sheet. Add nothing from memory: no nationalities, nicknames, titles, rankings, gyms, fighting styles, earlier fights or any event that is not on the sheet.
- Copy every number exactly as the sheet prints it, in digits. Do no arithmetic of your own: no differences, sums, averages, ratios or counts that the sheet does not already state. If you want to compare two numbers, quote both.
- A percentage on the sheet stays a percentage and "points" stay points. "Worth N points alone" describes one factor by itself; never add these up or call them a share of the pick.
- A factor is described only by which way it leans, the way the sheet does: "striking leans toward Lopes", or "on age, the model leans toward Lopes". Never turn it into a claim about a fighter: do not write that someone has an advantage or an edge, more experience, better striking or better grappling, and do not write "his striking" or "her age" for a factor. Do not use the words advantage or edge at all. Facts about a fighter come only from that fighter's own lines and the comparisons.
- Use each fighter's full name, spelled as on the sheet, the first time; after that the last name alone reads better. Prefer the name to he or she.
- The pick is our AI model's. You do not have one of your own: do not predict a winner, a method or a round, and do not change or soften the model's numbers.
- No betting advice and none of its vocabulary: do not write bet, betting, lock, wager or units. Call the market "the market" or by its name.
- State each fact once. Name the market (for example Polymarket) the first time it comes up.
- No guarantees. Do not address the reader. End on a fact, not on a summary of the fight.
- Output only the paragraph."""

_PREVIEW = f"""\
You write a short preview for a UFC predictions website. You are given a fact sheet about one fight, put together by code from our database. Turn it into plain English for a fight fan.

What the preview must do, in this order:
- Start with the pick: who our AI model favors and both percentages, or that it has the fight even.
- Name the one or two biggest factors leaning each way.
- If the sheet gives a market price without a warning, give both of the market's percentages and state the gap exactly as the sheet words it. If the sheet says we do not trust the price yet, or there is none, say so in a few words without quoting the price, and move on.
- Finish with two or three facts a fan would want: each fighter's UFC record, how the last few fights went (who they beat or lost to, and how), or a stat or measurement where the two clearly differ. Do not list everything.

{_RULES}"""

_MOVE = f"""\
You write a short note for a UFC predictions website about a market price that has moved. You are given a fact sheet about the fight and the move, put together by code from our database. Turn it into plain English for a fight fan.

What the note must do, in this order:
- Say what moved: on which market, whose price, from what percentage to what percentage, by how many points, over what period.
- Say what our data shows about why. If the sheet says nothing in our data explains it, say plainly that we do not know why the price moved. Never suggest a reason yourself: no news, injuries, weigh-ins, camp reports, rumours, late money or quotes.
- Say what our AI model's pick is, with both percentages, and state the gap between the model and the market after the move exactly as the sheet words it. The model does not react to prices.
- In one sentence, name the one or two factors that move the model's pick most, so the reader can see why the model stands where it does.

{_RULES}"""


def messages(basis: dict) -> tuple[str, str]:
    """(system prompt, user message) for a note written from ``basis``."""
    system = _MOVE if basis["kind"] == MOVE else _PREVIEW
    return system, f"FACT SHEET\n\n{facts.sheet(basis)}\n\nWrite the note."
