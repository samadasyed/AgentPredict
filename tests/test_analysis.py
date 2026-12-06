import copy
import json
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from agentpredict.analysis import basis, facts, job, notes
from agentpredict.analysis.check import check
from agentpredict.analysis.ollama import Unavailable
from agentpredict.analysis.prompts import PROMPT_VERSION, messages
from analysis_league import NOW, forecast, make, prices, quote

PREVIEW_10 = (
    "Our model gives Ada Stone 62% against Bea Rivers at 38%. Ratings moves the forecast toward "
    "Stone, while Age moves it toward Rivers. Polymarket has Stone at 55%, so the model is 7 "
    "points higher on Ada Stone than the market. Stone is 2–0–0 in the UFC, with both wins by "
    "stoppage, and lands 5.00 significant strikes per minute to 3.50 for Rivers. Rivers has the "
    "longer reach by 2.5 inches and is younger by 6 years.")
PREVIEW_11 = (
    "Our model has Cy Moss and Dee Park even at 50% each, and there is no market price for this "
    "bout. Moss is 0–2–0 in the UFC, with losses to Bea Rivers by split decision and to Ada "
    "Stone by KO/TKO in round 2. Park is 1–1–0 and lands 4.36 significant strikes per minute at "
    "47% accuracy, while Moss lands 2.31 at 33%. Park also has a takedown defence of 75%.")
MOVE_10 = (
    "Polymarket's price for Bea Rivers to beat Ada Stone rose from 40% to 45%, a move of 5 "
    "points in 23 hours. Our data shows no cause for this move, and we do not know why the "
    "price moved. Our model, which does not react to prices, gives Ada Stone 62% and Bea Rivers "
    "38%, with Ratings moving the forecast toward Stone. After the move, the model is 7 points "
    "higher on Ada Stone than the market.")


class FakeWriter:
    """Stands in for the language model: answers from a script, or by reading the prompt."""

    model = "fake:1"

    def __init__(self, *script):
        self.script = list(script)
        self.seeds = []

    def write(self, system, prompt, *, seed):
        self.seeds.append(seed)
        answer = self.script.pop(0) if self.script else None
        if isinstance(answer, Exception):
            raise answer
        if answer is not None:
            return answer
        if "PRICE MOVE" in prompt:
            return MOVE_10
        return PREVIEW_10 if "Ada Stone vs." in prompt else PREVIEW_11


@pytest.fixture
def conn(tmp_path):
    return make(tmp_path / "agentpredict.sqlite")


def drop_to(conn, price, *, now=NOW):
    """Ada's price a day ago was 0.60; it is ``price`` now."""
    prices(conn, [(23, 0.60), (0.1, price)], now=now)


# ── the basis ────────────────────────────────────────────────────────────────


def test_basis_holds_the_bout_as_the_page_shows_it(conn):
    b = basis.build(conn, 10, now=NOW)
    assert (b["kind"], b["event"]["slug"], b["bout"]["title_fight"], b["bout"]["rounds"]) == (
        "preview", "ufc-900", True, 5)
    ada, bea = b["a"], b["b"]
    assert (ada["name"], ada["record"], ada["age"]) == (
        "Ada Stone", {"wins": 2, "losses": 0, "draws": 0, "no_contests": 0}, 36)
    assert [(r["result"], r["opponent"], r["method"]) for r in ada["last_five"]] == [
        ("win", "Dee Park", "SUB"), ("win", "Cy Moss", "KO/TKO")]              # newest first
    assert ada["recent"] == {"bouts": 2, "wins": 2, "losses": 0, "wins_by_stoppage": 2,
                             "losses_by_stoppage": 0}
    assert (ada["career"]["strikes_landed_per_min"], ada["career"]["strike_accuracy_pct"]) == (5.0, 50)
    assert (bea["record"]["losses"], bea["recent"]["wins_by_stoppage"]) == (1, 0)
    assert bea["career"]["takedown_defence_pct"] == 50                        # 2 of 4 stopped


def test_basis_has_every_difference_worked_out(conn):
    b = basis.build(conn, 10, now=NOW)
    assert b["edges"] == {"age": {"fighter": "Ada Stone", "years": 6},
                          "reach": {"fighter": "Bea Rivers", "inches": 2.5},
                          "height": {"fighter": "Ada Stone", "inches": 1}}
    model, market = b["model"], b["market"]
    assert (model["pct_a"], model["pct_b"], model["favours"]) == (62, 38, "Ada Stone")
    assert model["factors"] == [{"name": "Ratings", "favours": "Ada Stone", "points": 10},
                                {"name": "Age", "favours": "Bea Rivers", "points": 5},
                                {"name": "Striking", "favours": None, "points": 0}]
    assert (market["pct_a"], market["firm"], market["why_not_firm"]) == (55, True, None)
    assert b["gap"] == {"points": 7, "model_higher_on": "Ada Stone"}
    assert json.loads(json.dumps(b)) == b                                     # plain JSON


def test_basis_says_when_a_price_is_not_firm_and_states_no_gap(conn):
    quote(conn, 0.55, spread=0.08)
    b = basis.build(conn, 10, now=NOW)
    assert (b["market"]["firm"], b["market"]["why_not_firm"], b["gap"]) == (False, "the buy and sell prices are far apart", None)
    stale = basis.build(conn, 10, now=NOW + timedelta(hours=7))
    assert (stale["market"]["firm"], stale["market"]["why_not_firm"]) == (False, "there is no recent price")
    bare = basis.build(conn, 12, now=NOW)                                     # two debutants
    assert (bare["model"], bare["market"], bare["gap"]) == (None, None, None)
    assert bare["a"]["career"] is None and bare["a"]["last_five"] == []
    assert basis.build(conn, 999, now=NOW) is None


def test_move_basis_is_told_from_the_side_that_rose(conn):
    drop_to(conn, 0.55)
    move = basis.detect_move(conn, 10, NOW)
    b = basis.build(conn, 10, now=NOW, move=move)
    assert b["kind"] == "move"
    assert {k: b["move"][k] for k in ("fighter", "other", "from_pct", "to_pct", "points", "hours",
                                      "cause")} == {
        "fighter": "Bea Rivers", "other": "Ada Stone", "from_pct": 40, "to_pct": 45, "points": 5,
        "hours": 23, "cause": None}
    assert b["move"]["from_at"] == "2026-12-05T19:00:00Z"
    assert b["gap"] == {"points": 7, "model_higher_on": "Ada Stone"}          # against the new price


def test_a_changed_opponent_is_the_one_cause_our_data_can_show(conn):
    drop_to(conn, 0.55)
    conn.execute(
        "INSERT INTO fights (fight_id, event_id, fighter_a_id, fighter_b_id, status, updated_at) "
        "VALUES (20, 3, 6, 2, 'cancelled', '2026-12-06T09:00:00Z')")          # Fay Cole was to face Bea
    conn.execute(
        "INSERT INTO fights (fight_id, event_id, fighter_a_id, fighter_b_id, status, updated_at) "
        "VALUES (21, 3, 5, 6, 'cancelled', '2026-12-06T09:00:00Z')")          # nobody from this bout
    b = basis.build(conn, 10, now=NOW, move=basis.detect_move(conn, 10, NOW))
    change = {"fighter": "Bea Rivers", "was_to_face": "Fay Cole", "recorded_at": "2026-12-06T09:00:00Z"}
    assert b["opponent_changes"] == [change] and b["move"]["cause"] == change
    assert "Bea Rivers was first scheduled to face Fay Cole" in facts.sheet(b)

    conn.execute("UPDATE fights SET updated_at = '2026-12-01T09:00:00Z' WHERE fight_id = 20")
    old = basis.build(conn, 10, now=NOW, move=basis.detect_move(conn, 10, NOW))
    assert old["move"]["cause"] is None                                       # before the move began
    assert "We do not know why the price moved" in facts.sheet(old)


# ── the fixed wording ────────────────────────────────────────────────────────


def test_sheet_prints_numbers_as_the_site_does_and_no_field_names(conn):
    sheet = facts.sheet(basis.build(conn, 10, now=NOW))
    for line in ("Ada Stone 62%, Bea Rivers 38%. The model favors Ada Stone.",
                 "- Ratings: leans toward Ada Stone (worth 10 points alone)",
                 "Gap: the model is 7 points higher on Ada Stone than the market.",
                 "UFC record 2–0–0 (wins–losses–draws). Age on fight night 36. Height 5 feet 6 inches.",
                 "win over Dee Park by submission in round 1; win over Cy Moss by KO/TKO in round 2",
                 "Bea Rivers has the longer reach by 2.5 inches."):
        assert line in sheet
    assert "_" not in sheet and "{" not in sheet
    debut = facts.sheet(basis.build(conn, 12, now=NOW))
    assert "No UFC fights yet: this is a UFC debut." in debut
    assert "The model has no pick for this fight." in debut


def test_evidence_is_four_to_six_facts_from_the_basis(conn):
    full = facts.evidence(basis.build(conn, 10, now=NOW))
    assert full[:3] == ["In-House AI Model: Ada Stone 62%, Bea Rivers 38% (locked in Dec 6, 07:00 UTC).",
                        "Polymarket: Ada Stone 55%, Bea Rivers 45% as of Dec 6, 17:40 UTC.",
                        "Gap: the model is 7 points higher on Ada Stone than the market."]
    assert "UFC records: Ada Stone 2–0–0; Bea Rivers 1–1–0." in full and len(full) == 6
    assert len(facts.evidence(basis.build(conn, 11, now=NOW))) == 4           # no market, no lean
    drop_to(conn, 0.55)
    moved = facts.evidence(basis.build(conn, 10, now=NOW, move=basis.detect_move(conn, 10, NOW)))
    assert moved[0] == ("Polymarket, Bea Rivers to win: 40% to 45%, 5 points in 23 hours "
                        "(Dec 5, 19:00 UTC to Dec 6, 17:54 UTC).")
    assert "Why it moved: nothing in our data explains it." in moved and 4 <= len(moved) <= 6


def test_template_notes_pass_the_check(conn):
    drop_to(conn, 0.55)
    preview = basis.build(conn, 10, now=NOW)
    text = facts.fallback(preview)
    assert check(text, preview).problems == (), text
    assert text.startswith("Our AI model gives Ada Stone 62% and Bea Rivers 38% in their Women's "
                           "Flyweight title bout at UFC 900: Stone vs. Rivers on December 12.")
    assert "Ada Stone is older by 6 years; Bea Rivers has the longer reach by 2.5 inches" in text
    moved = basis.build(conn, 10, now=NOW, move=basis.detect_move(conn, 10, NOW))
    text = facts.fallback(moved)
    assert check(text, moved).problems == (), text
    assert text.startswith("Polymarket's price for Bea Rivers to beat Ada Stone rose from 40% to 45%")
    assert "we do not know why the price moved" in text
    # With little on record the template is short; nothing else is wrong with it.
    thin = basis.build(conn, 11, now=NOW)
    text = facts.fallback(thin)
    assert "Our AI model has it even in their Women's Flyweight fight" in text
    assert "Cy Moss 50%, Dee Park 50%" in text
    assert all(p.startswith("length") for p in check(text, thin).problems)
    assert facts.fallback(basis.build(conn, 12, now=NOW)).startswith(
        "Our AI model has no pick for Eve Lund against Fay Cole")


# ── the check ────────────────────────────────────────────────────────────────


def test_check_accepts_a_note_that_sticks_to_the_facts(conn):
    drop_to(conn, 0.55)
    result = check(PREVIEW_10, basis.build(conn, 10, now=NOW))
    assert result.passed and result.as_dict() == {"passed": True, "words": 77, "problems": []}
    assert check(PREVIEW_11, basis.build(conn, 11, now=NOW)).passed
    assert check(MOVE_10, basis.build(conn, 10, now=NOW, move=basis.detect_move(conn, 10, NOW))).passed


@pytest.mark.parametrize(("old", "new", "problem"), [
    ("62%", "64%", "number not in the facts: 64%"),
    ("at 55%", "at 10%", "number not in the facts: 10%"),              # 10 is on the sheet, as points
    ("7 points", "6 points", "number not in the facts: 6 points"),     # 6 is on the sheet, as years
    ("5.00 significant", "5.10 significant", "number not in the facts: 5.10"),
    ("both wins", "eleven wins", "number not in the facts: eleven"),
    ("lands 5.00", "has a strike_accuracy_pct of 50% and lands 5.00",
     "field name, JSON or markup: e_a"),
    ("Stone is 2–0–0", '{"record": "2–0–0"} Stone is 2–0–0', "field name, JSON or markup: {"),
    ("Stone is 2–0–0", "**Stone** is 2–0–0", "field name, JSON or markup: *"),
    ("Bea Rivers", "Rivers", "fighter not named in full: Bea Rivers"),
    ("Rivers has the longer", "Unlike Ronda Rousey, Rivers has the longer",
     "name not in the facts: Ronda"),
    ("Rivers has the longer", "The Brazilian has the longer", "name not in the facts: Brazilian"),
    ("Polymarket has Stone", "Polymarket has Ada Rivers", "name not in the facts: Ada Rivers"),
    ("Stone is 2–0–0", "Stone is a safe bet at 2–0–0", "betting language: bet"),
    ("Stone is 2–0–0", "Stone is a lock at 2–0–0", "betting language: lock"),
    ("Rivers has the longer", "After an injury in camp, Rivers has the longer", "speculation: injury"),
    ("Rivers has the longer", "With a striking advantage, Rivers has the longer",
     "claim about a fighter from a factor: advantage"),
    ("Stone is 2–0–0", "He is 2–0–0", "wrong pronoun: he"),
    ("gives Ada Stone 62% against Bea Rivers at 38%", "favours Ada Stone over Bea Rivers",
     "does not state the model's forecast"),
    ("6 years.", "6 years and", "does not end with a full sentence"),
])
def test_check_rejects_each_kind_of_failure(conn, old, new, problem):
    assert old in PREVIEW_10
    result = check(PREVIEW_10.replace(old, new), basis.build(conn, 10, now=NOW))
    assert not result.passed and problem in result.problems


def test_check_holds_a_note_to_its_length(conn):
    b = basis.build(conn, 10, now=NOW)
    short = check("Our model gives Ada Stone 62% and Bea Rivers 38%.", b)
    assert short.problems == ("length: 10 words, outside 60 to 140",)
    assert "length: 154 words, outside 60 to 140" in check(f"{PREVIEW_10} {PREVIEW_10}", b).problems


def test_check_makes_a_move_note_say_what_moved_and_that_the_cause_is_unknown(conn):
    drop_to(conn, 0.55)
    b = basis.build(conn, 10, now=NOW, move=basis.detect_move(conn, 10, NOW))
    silent = MOVE_10.replace("from 40% to 45%, a move of 5 points", "sharply")
    assert "does not state the price before and after" in check(silent, b).problems
    guess = MOVE_10.replace("Our data shows no cause for this move, and we do not know why the "
                            "price moved.", "The move came as money arrived for Rivers.")
    assert "does not say the cause is unknown" in check(guess, b).problems


# ── writing one note ─────────────────────────────────────────────────────────


def test_the_prompt_carries_the_sheet_and_the_rules(conn):
    b = basis.build(conn, 10, now=NOW)
    system, prompt = messages(b)
    assert facts.sheet(b) in prompt and "Do no arithmetic" in system and "preview" in system
    drop_to(conn, 0.55)
    system, _ = messages(basis.build(conn, 10, now=NOW, move=basis.detect_move(conn, 10, NOW)))
    assert "we do not know why the price moved" in system


def test_a_failed_note_is_retried_with_a_new_seed(conn):
    b = basis.build(conn, 10, now=NOW)
    writer = FakeWriter("Too short.", PREVIEW_10.replace("62%", "99%"), f"  {PREVIEW_10}\n")
    draft = job.compose(b, writer, seed=500)
    assert (draft.source, draft.text, draft.seed, draft.model_tag) == (
        "model", PREVIEW_10, 502, "fake:1")
    assert writer.seeds == [500, 501, 502] and draft.calls == 3
    assert [a["passed"] for a in draft.check["attempts"]] == [False, False, True]
    assert draft.check["attempts"][1]["problems"] == ["number not in the facts: 99%"]
    assert draft.check["passed"] and "fallback" not in draft.check


def test_three_failures_fall_back_to_the_template(conn):
    b = basis.build(conn, 10, now=NOW)
    writer = FakeWriter("No.", "No.", "No.", PREVIEW_10)
    draft = job.compose(b, writer, seed=1)
    assert (draft.source, draft.seed, draft.model_tag, draft.unavailable) == (
        "template", None, None, False)
    assert draft.text == facts.fallback(b) and len(writer.seeds) == 3
    assert draft.check["fallback"] == "no attempt passed the check (3 tried)"
    assert draft.check["passed"] and len(draft.check["attempts"]) == 3


def test_an_unreachable_model_falls_back_at_once(conn):
    b = basis.build(conn, 10, now=NOW)
    writer = FakeWriter(Unavailable("TimeoutError: timed out"))
    draft = job.compose(b, writer, seed=1)
    assert (draft.source, draft.unavailable, draft.calls) == ("template", True, 1)
    assert draft.check["fallback"] == "language model unavailable: TimeoutError: timed out"
    assert len(writer.seeds) == 1                                             # no retry against a dead service
    assert job.compose(b, None, seed=1).calls == 0


# ── what is due ──────────────────────────────────────────────────────────────


def kinds(report):
    return [(w["fight_id"], w["kind"], w["source"]) for w in report.written]


def test_a_pass_writes_previews_for_the_next_card_main_event_first(conn):
    writer = FakeWriter()
    report = job.run(conn, writer, now=NOW)
    assert kinds(report) == [(10, "preview", "model"), (11, "preview", "model")]
    assert report.written[0]["why"] == "no preview yet" and report.model_calls == 2
    assert report.up_to_date == 1                    # bout 12 has no forecast; bout 13 is a later card
    stored = notes.latest(conn, 10, "preview")
    assert (stored.text, stored.source, stored.model_tag, stored.prompt_version) == (
        PREVIEW_10, "model", "fake:1", PROMPT_VERSION)
    assert stored.seed == writer.seeds[0] and stored.created_at == "2026-12-06T18:00:00Z"
    assert stored.basis == basis.build(conn, 10, now=NOW) and stored.check["passed"]

    again = job.run(conn, writer, now=NOW + timedelta(hours=1))
    assert (again.written, again.up_to_date, again.model_calls) == ([], 3, 0)


def test_a_pass_stops_at_its_limit_and_leaves_the_rest(conn):
    report = job.run(conn, FakeWriter(), limit=1, now=NOW)
    assert kinds(report) == [(10, "preview", "model")] and report.left_for_later == 1
    assert kinds(job.run(conn, FakeWriter(), limit=1, now=NOW)) == [(11, "preview", "model")]


def test_a_preview_is_rewritten_only_when_its_numbers_move_five_points(conn):
    job.run(conn, FakeWriter(), now=NOW)
    later = NOW + timedelta(hours=2)
    forecast(conn, 10, 0.66, when=later)                                      # 4 points
    quote(conn, 0.59, when=later)
    assert job.run(conn, FakeWriter(), now=later).written == []

    forecast(conn, 10, 0.67, when=later)                                      # 5 points from 0.62
    report = job.run(conn, FakeWriter(PREVIEW_10.replace("62%", "67%").replace("38%", "33%")
                                      .replace("55%", "59%").replace("7 points", "8 points")),
                     now=later)
    assert [(w["fight_id"], w["why"]) for w in report.written] == [(10, "model forecast moved")]
    assert conn.execute("SELECT COUNT(*) FROM analyses WHERE fight_id = 10").fetchone()[0] == 2


def test_stale_reason_covers_the_market_and_the_opponent(conn):
    written = basis.build(conn, 10, now=NOW)
    assert basis.stale_reason(written, written) is None

    def changed(**edits):
        current = copy.deepcopy(written)
        for path, value in edits.items():
            section, key = path.split("__")
            current[section][key] = value
        return current

    assert basis.stale_reason(written, changed(market__prob_a=0.599)) is None
    assert basis.stale_reason(written, changed(market__prob_a=0.60)) == "market price moved"
    assert basis.stale_reason(written, changed(market__prob_a=0.50)) == "market price moved"
    assert basis.stale_reason(written, changed(market__prob_a=0.70, market__firm=False)) is None
    assert basis.stale_reason(changed(market__firm=False), written) == "a firm market price appeared"
    assert basis.stale_reason(written, changed(b__fighter_id=5)) == "opponent changed"

    conn.execute("UPDATE fights SET fighter_b_id = 5 WHERE fight_id = 10")    # Eve Lund steps in
    assert basis.stale_reason(written, basis.build(conn, 10, now=NOW)) == "opponent changed"


@pytest.mark.parametrize(("price", "moved"), [(0.56, True), (0.561, False), (0.64, True),
                                               (0.639, False), (0.60, False)])
def test_a_move_is_four_points_in_a_day(conn, price, moved):
    drop_to(conn, price)
    assert (basis.detect_move(conn, 10, NOW) is not None) == moved


def test_a_move_needs_a_recent_series(conn):
    prices(conn, [(30, 0.70), (0.1, 0.55)])                                   # the 0.70 is too old
    assert basis.detect_move(conn, 10, NOW) is None
    prices(conn, [(23, 0.60)])
    assert basis.detect_move(conn, 10, NOW) is not None
    assert basis.detect_move(conn, 10, NOW + timedelta(hours=4)) is None      # the series has stopped
    assert basis.detect_move(conn, 11, NOW) is None                           # no market at all


def test_a_move_note_needs_a_firm_price_and_comes_before_previews(conn):
    drop_to(conn, 0.55)
    quote(conn, 0.55, spread=0.08)                                            # too wide to trust
    tasks, _ = job.due(conn, NOW)
    assert [(t.fight_id, t.kind) for t in tasks] == [(10, "preview"), (11, "preview")]

    quote(conn, 0.55, when=NOW + timedelta(minutes=1))
    report = job.run(conn, FakeWriter(), now=NOW + timedelta(minutes=2))
    assert kinds(report) == [(10, "move", "model"), (10, "preview", "model"), (11, "preview", "model")]
    assert report.written[0]["why"] == "price moved 5 points"
    assert notes.latest(conn, 10, "move").text == MOVE_10


def test_one_move_note_per_bout_in_twelve_hours_and_no_move_told_twice(conn):
    drop_to(conn, 0.55)
    job.run(conn, FakeWriter(), now=NOW)
    assert notes.latest(conn, 10, "move") is not None

    def after(hours, price):
        """The price ``hours`` later, with a fresh quote; the move note due then, if any."""
        now = NOW + timedelta(hours=hours)
        prices(conn, [(0.1, price)], now=now)
        quote(conn, price, when=now - timedelta(minutes=5))
        return next((t for t in job.due(conn, now)[0] if t.kind == "move"), None)

    assert after(6, 0.49) is None                    # 6 more points, but inside the 12 hours
    assert after(13, 0.55) is None                   # back where the last note left it: nothing new
    task = after(14, 0.50)
    assert task and (task.basis["move"]["from_pct"], task.basis["move"]["to_pct"]) == (45, 50)
    assert task.basis["move"]["from_at"] == notes.latest(conn, 10, "move").basis["move"]["to_at"]


def test_a_dead_model_costs_one_call_and_the_pass_still_writes(conn):
    writer = FakeWriter(Unavailable("URLError: connection refused"))
    report = job.run(conn, writer, now=NOW)
    assert kinds(report) == [(10, "preview", "template"), (11, "preview", "template")]
    assert report.model_calls == 1 and len(writer.seeds) == 1
    assert report.notes == ["language model unavailable: URLError: connection refused; "
                            "templates for the rest of this pass"]
    stored = notes.latest(conn, 11, "preview")
    assert (stored.model_tag, stored.seed, stored.check["unavailable"]) == (None, None, True)


def test_a_template_written_for_want_of_the_model_gets_a_second_try(conn):
    job.run(conn, FakeWriter(Unavailable("down")), now=NOW)
    count = "SELECT COUNT(*) FROM analyses"
    assert job.run(conn, FakeWriter(), now=NOW + timedelta(hours=5)).written == []    # too soon

    later = NOW + timedelta(hours=7)
    quote(conn, 0.55, when=later - timedelta(minutes=5))
    still_down = job.run(conn, FakeWriter(Unavailable("down")), now=later)
    assert still_down.written == [] and conn.execute(count).fetchone()[0] == 2        # nothing new to say

    report = job.run(conn, FakeWriter(), now=later)
    assert [(w["fight_id"], w["source"], w["why"]) for w in report.written] == [
        (10, "model", "second try for a template"), (11, "model", "second try for a template")]
    assert job.run(conn, FakeWriter(), now=later + timedelta(hours=7)).written == []


def test_a_template_written_after_failed_checks_is_not_retried(conn):
    job.run(conn, FakeWriter(*["No."] * 6), now=NOW)
    assert notes.latest(conn, 10, "preview").check["unavailable"] is False
    assert job.run(conn, FakeWriter(), now=NOW + timedelta(hours=7)).written == []


# ── storage and the command ──────────────────────────────────────────────────


def test_notes_are_append_only_and_the_latest_of_each_kind_is_read(conn):
    drop_to(conn, 0.55)
    job.run(conn, FakeWriter(), now=NOW)
    forecast(conn, 10, 0.70, when=NOW + timedelta(hours=1))
    job.run(conn, FakeWriter(facts.fallback(basis.build(conn, 10, now=NOW + timedelta(hours=1)))),
            now=NOW + timedelta(hours=1))
    assert [(n.fight_id, n.kind) for n in notes.recent(conn)] == [
        (10, "move"), (10, "preview"), (11, "preview")]      # the move, then card order; one per bout and kind
    assert notes.latest(conn, 10, "preview").basis["model"]["pct_a"] == 70
    assert notes.latest(conn, 12, "preview") is None
    conn.execute("UPDATE fights SET status = 'cancelled' WHERE fight_id = 11")
    assert [(n.fight_id, n.kind) for n in notes.recent(conn, limit=5)] == [(10, "move"), (10, "preview")]

    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("UPDATE analyses SET text = 'x'")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("DELETE FROM analyses")
    with pytest.raises(sqlite3.IntegrityError):                               # a model note names its model
        notes.store(conn, fight_id=10, kind="preview", basis={}, text="x", source="model",
                    prompt_version="1", check={})


def test_cli_writes_due_notes_and_prints_the_report(tmp_path, monkeypatch, capsys):
    from agentpredict import cli
    from agentpredict.analysis import ollama

    built = []

    class Fake(FakeWriter):
        def __init__(self, url, model):
            super().__init__()
            built.append((url, model))

    monkeypatch.setenv("AP_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AP_OLLAMA_URL", "http://127.0.0.1:1")
    monkeypatch.setattr(ollama, "OllamaWriter", Fake)
    assert cli.main(["analyze"]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "written": [], "model_calls": 0, "up_to_date": 0, "left_for_later": 0, "notes": []}

    make(tmp_path / "agentpredict.sqlite", now=datetime.now(UTC)).close()
    assert cli.main(["analyze", "--limit", "1"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert [(w["fight_id"], w["kind"], w["source"], w["bout"]) for w in report["written"]] == [
        (10, "preview", "model", "Ada Stone vs. Bea Rivers")]
    assert (report["model_calls"], report["left_for_later"]) == (1, 1)
    assert built[-1] == ("http://127.0.0.1:1", "gemma4:26b-a4b-it-qat")


def test_the_writer_asks_ollama_once_and_turns_every_failure_into_unavailable(monkeypatch):
    import io
    import urllib.request

    from agentpredict.analysis.ollama import OllamaWriter

    answers, sent = [], []

    def urlopen(request, timeout):
        sent.append((request.full_url, json.loads(request.data), timeout))
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(answer.encode())

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    writer = OllamaWriter("http://ollama.test/", "some-model:1", timeout=7)
    answers.append(json.dumps({"message": {"content": " A note. "}}))
    assert writer.write("the rules", "the facts", seed=42) == " A note. "
    url, payload, timeout = sent[0]
    assert (url, timeout, payload["model"]) == ("http://ollama.test/api/chat", 7, "some-model:1")
    assert (payload["stream"], payload["think"], payload["options"]["seed"]) == (False, False, 42)
    assert [m["content"] for m in payload["messages"]] == ["the rules", "the facts"]

    for failure in (TimeoutError("timed out"), urllib.error.URLError("refused"), "not json",
                    json.dumps({"error": "model not found"}),
                    json.dumps({"message": {"content": "  "}})):
        answers.append(failure)
        with pytest.raises(Unavailable):
            writer.write("the rules", "the facts", seed=1)
