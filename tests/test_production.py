"""Rating tables, model artifacts, forecast_matchup, and the CLI around them."""

import json
import math
from datetime import date, timedelta

import numpy as np
import pytest

from agentpredict import cli
from agentpredict.modeling import features as F
from agentpredict.modeling import lineup, production
from agentpredict.modeling.dataset import load_bouts
from agentpredict.ratings import store


@pytest.fixture
def artifact(league_conn):
    return production.train(league_conn)


def same(x, y):
    return np.array_equal(x, y, equal_nan=True)


# ── the database round trip ──────────────────────────────────────────────────


def test_loading_from_the_database_reproduces_the_in_memory_features(league, league_conn):
    bouts = load_bouts(league_conn)
    assert [b.fight_id for b in bouts] == [b.fight_id for b in league.bouts]
    from_db = F.build_feature_table(bouts, F.load_fighter_attributes(league_conn),
                                    F.load_fight_stats(league_conn))
    in_memory = F.build_feature_table(league.bouts, league.attributes, league.stats)
    assert same(from_db.diff, in_memory.diff) and same(from_db.context, in_memory.context)
    assert same(from_db.performance, in_memory.performance)


def test_scheduled_bouts_are_never_loaded_for_training(league, league_conn):
    league_conn.execute(
        "INSERT INTO events (event_id, slug, name, event_date, status) "
        "VALUES (9001, 'next', 'Next Card', '2031-01-01', 'scheduled')")
    league_conn.execute(
        "INSERT INTO fights (fight_id, event_id, fighter_a_id, fighter_b_id, status) "
        "VALUES (90001, 9001, 1, 2, 'scheduled')")
    league_conn.commit()
    assert len(load_bouts(league_conn)) == len(league.bouts)


# ── rating tables ────────────────────────────────────────────────────────────


def test_rating_tables_hold_one_row_per_fighter_per_bout_and_chain_together(league, league_conn):
    as_of = league.bouts[-1].day + timedelta(days=30)
    counts = store.rebuild(league_conn, as_of=as_of)
    assert counts["fighter_rating_history"] == 2 * len(league.bouts)
    fighters = {f for b in league.bouts for f in (b.fighter_a, b.fighter_b)}
    assert counts["fighter_current_rating"] == len(fighters)

    rows = league_conn.execute(
        """SELECT h.fighter_id, h.rating_pre, h.rating_post, h.rd_pre, h.rd_post
           FROM fighter_rating_history h JOIN fights f USING (fight_id)
           JOIN events e USING (event_id)
           ORDER BY h.fighter_id, e.event_date, f.card_position DESC, f.fight_id""").fetchall()
    previous = {}
    for fighter, pre, post, rd_pre, rd_post in rows:
        if fighter in previous:
            assert pre == pytest.approx(previous[fighter])      # no gaps in the chain
        else:
            assert pre == 1500 and rd_pre == 200                # everyone starts as a newcomer
        assert 0 < rd_post <= rd_pre <= 200
        previous[fighter] = post

    for fighter, rating, rd, bouts, last, weight_class, active in league_conn.execute(
            "SELECT * FROM fighter_current_rating"):
        assert rating == pytest.approx(previous[fighter])
        mine = [b for b in league.bouts if fighter in (b.fighter_a, b.fighter_b)]
        assert bouts == len(mine) and last == mine[-1].day.isoformat()
        assert weight_class == mine[-1].weight_class
        assert active == int((as_of - mine[-1].day).days <= 730)
        assert 0 < rd <= 200


def test_rating_rebuild_is_idempotent_and_respects_as_of(league, league_conn):
    as_of = league.bouts[-1].day
    store.rebuild(league_conn, as_of=as_of)
    first = league_conn.execute("SELECT * FROM fighter_current_rating ORDER BY 1").fetchall()
    store.rebuild(league_conn, as_of=as_of)
    again = league_conn.execute("SELECT * FROM fighter_current_rating ORDER BY 1").fetchall()
    assert [tuple(r) for r in first] == [tuple(r) for r in again]

    midway = league.bouts[len(league.bouts) // 2].day
    counts = store.rebuild(league_conn, as_of=midway)
    assert counts["fighter_rating_history"] == 2 * sum(b.day <= midway for b in league.bouts)
    # Years later nobody is active and everyone is as uncertain as a newcomer again.
    store.rebuild(league_conn, as_of=as_of + timedelta(days=4000))
    assert league_conn.execute(
        "SELECT MAX(is_active), MIN(rd) FROM fighter_current_rating").fetchone()[:] == (0, 200.0)


# ── training and artifacts ───────────────────────────────────────────────────


def test_training_is_deterministic_and_round_trips_through_json(league_conn, tmp_path, artifact):
    first = production.save(artifact, tmp_path / "models")
    second = production.save(production.train(league_conn), tmp_path / "again")
    assert first.read_bytes() == second.read_bytes()
    assert first.name == f"logistic-v1_{artifact.trained_through}.json"
    assert production.load(first) == artifact
    assert artifact.features == lineup.PRODUCTION_FEATURES and artifact.n_train > 500
    assert artifact.metrics["in_sample"]["log_loss"] < math.log(2)


def test_training_cutoff_excludes_later_bouts(league, league_conn):
    cutoff = league.bouts[len(league.bouts) // 2].day
    before = production.train(league_conn, cutoff)
    assert date.fromisoformat(before.trained_through) < cutoff
    # Rewriting everything from the cut-off on must not move a single coefficient.
    league_conn.execute(
        """UPDATE fights SET outcome = 'b', method = 'KO/TKO' WHERE event_id IN
           (SELECT event_id FROM events WHERE event_date >= ?)""", (cutoff.isoformat(),))
    league_conn.commit()
    assert production.train(league_conn, cutoff) == before
    assert production.train(league_conn) != before


def test_load_latest_picks_the_newest_cutoff(league, league_conn, tmp_path, artifact):
    with pytest.raises(FileNotFoundError, match="ap train"):
        production.load_latest(tmp_path)
    early = production.train(league_conn, league.bouts[len(league.bouts) // 2].day)
    production.save(artifact, tmp_path)
    production.save(early, tmp_path)
    assert production.load_latest(tmp_path) == artifact


# ── forecast_matchup ─────────────────────────────────────────────────────────


def _two_veterans(league):
    counts = {}
    for b in league.bouts:
        counts[b.fighter_a] = counts.get(b.fighter_a, 0) + 1
        counts[b.fighter_b] = counts.get(b.fighter_b, 0) + 1
    return sorted(counts, key=counts.get)[-2:]


def test_forecast_is_a_probability_with_an_additive_explanation(league, league_conn, artifact):
    a, b = _two_veterans(league)
    on = league.bouts[-1].day + timedelta(days=30)
    f = production.forecast_matchup(league_conn, a, b, on, artifact=artifact)
    assert 0 < f.prob_a < 1 and f.prob_a + f.prob_b == 1
    assert f.model == lineup.PRODUCTION_MODEL and f.trained_through == artifact.trained_through
    assert sum(factor.log_odds for factor in f.factors) == pytest.approx(f.log_odds_a, abs=1e-3)
    assert [abs(x.log_odds) for x in f.factors] == sorted(
        (abs(x.log_odds) for x in f.factors), reverse=True)
    assert {x.name for x in f.factors} == set(lineup.FEATURE_GROUPS)
    for factor in f.factors:
        assert factor.log_odds == pytest.approx(sum(i["log_odds"] for i in factor.inputs), abs=1e-3)
        assert factor.favours in ("a", "b", "neither")
    assert f.fighter_a["ufc_bouts"] > 5 and f.fighter_a["sig_strike_accuracy"]["sample"] > 0
    json.dumps(f.as_dict())  # the whole result is plain data


def test_swapping_the_fighters_gives_exactly_the_complement(league, league_conn, artifact):
    on = league.bouts[-1].day + timedelta(days=1)
    for bout in league.bouts[-40:]:
        forward = production.forecast_matchup(league_conn, bout.fighter_a, bout.fighter_b, on,
                                              artifact=artifact)
        backward = production.forecast_matchup(league_conn, bout.fighter_b, bout.fighter_a, on,
                                               artifact=artifact)
        assert forward.prob_a == backward.prob_b and forward.prob_b == backward.prob_a
        assert forward.log_odds_a == -backward.log_odds_a
        assert forward.fighter_a == backward.fighter_b


def test_forecast_matches_what_the_backtest_computes_for_a_real_bout(league, league_conn, artifact):
    table = F.build_feature_table(league.bouts, league.attributes, league.stats)
    x = table.diff_columns(artifact.features)
    for start in (300, 450, 700):
        # (a bout with no division would have one inferred for it — a different question)
        k = next(i for i in range(start, len(league.bouts)) if league.bouts[i].weight_class)
        bout = league.bouts[k]
        f = production.forecast_matchup(
            league_conn, bout.fighter_a, bout.fighter_b, bout.day, artifact=artifact,
            weight_class=bout.weight_class, scheduled_rounds=bout.scheduled_rounds,
            is_title_fight=bout.is_title_fight)
        assert f.log_odds_a == pytest.approx(artifact.log_odds_contributions(x[k]).sum(), abs=1e-12)
        assert any("Retrospective" in note for note in f.notes)


def test_forecast_uses_only_bouts_before_the_date(league, league_conn, artifact):
    bout = league.bouts[500]
    before = production.forecast_matchup(league_conn, bout.fighter_a, bout.fighter_b, bout.day,
                                         artifact=artifact)
    league_conn.execute(
        """UPDATE fights SET outcome = 'b', method = 'SUB', duration_s = 60,
                  updated_at = 'changed' WHERE event_id IN
           (SELECT event_id FROM events WHERE event_date >= ?)""", (bout.day.isoformat(),))
    league_conn.execute(
        """UPDATE fight_round_stats SET sig_landed = 0, knockdowns = 3 WHERE fight_id IN
           (SELECT fight_id FROM fights JOIN events USING (event_id) WHERE event_date >= ?)""",
        (bout.day.isoformat(),))
    league_conn.commit()
    after = production.forecast_matchup(league_conn, bout.fighter_a, bout.fighter_b, bout.day,
                                        artifact=artifact)
    assert after.prob_a == before.prob_a and after.fighter_a == before.fighter_a
    later = production.forecast_matchup(league_conn, bout.fighter_a, bout.fighter_b,
                                        league.bouts[-1].day + timedelta(days=1), artifact=artifact)
    assert later.prob_a != before.prob_a


def test_debutants_with_nothing_but_a_name_get_sane_forecasts(league, league_conn, artifact):
    for fighter_id, name in ((9001, "New Signing"), (9002, "Another Newcomer")):
        league_conn.execute("INSERT INTO fighters (fighter_id, slug, name) VALUES (?, ?, ?)",
                            (fighter_id, name.lower().replace(" ", "-"), name))
    league_conn.commit()
    on = league.bouts[-1].day + timedelta(days=7)
    veteran = _two_veterans(league)[0]

    both_new = production.forecast_matchup(league_conn, 9001, 9002, on, artifact=artifact)
    assert both_new.prob_a == 0.5 and both_new.weight_class is None
    assert both_new.fighter_a["ufc_bouts"] == 0
    assert both_new.fighter_a["sig_strike_accuracy"] == {"value": None, "sample": 0.0}
    assert sum("no UFC bouts" in note for note in both_new.notes) == 2

    one_new = production.forecast_matchup(league_conn, 9001, veteran, on, artifact=artifact)
    mirrored = production.forecast_matchup(league_conn, veteran, 9001, on, artifact=artifact)
    assert 0.05 < one_new.prob_a < 0.95 and one_new.prob_a == mirrored.prob_b
    assert math.isfinite(one_new.log_odds_a)
    assert any("Fighter A has no UFC bouts" in note for note in one_new.notes)
    debut = next(i for factor in one_new.factors for i in factor.inputs if i["input"] == "d_debut")
    assert (debut["a"], debut["b"]) == (1, 0)


def test_forecast_rejects_bad_requests(league_conn, artifact, tmp_path, monkeypatch):
    on = date(2030, 1, 1)
    with pytest.raises(ValueError, match="themselves"):
        production.forecast_matchup(league_conn, 1, 1, on, artifact=artifact)
    with pytest.raises(LookupError, match="unknown fighter_id"):
        production.forecast_matchup(league_conn, 1, 123456, on, artifact=artifact)
    monkeypatch.setenv("AP_DATA_DIR", str(tmp_path / "empty"))
    with pytest.raises(FileNotFoundError):
        production.forecast_matchup(league_conn, 1, 2, on)
    stale = production.Artifact(**{**artifact.__dict__, "feature_config": {"prior_fights": 99}})
    with pytest.raises(RuntimeError, match="ap train"):
        production.forecast_matchup(league_conn, 1, 2, on, artifact=stale)


# ── command line ─────────────────────────────────────────────────────────────


def test_cli_rate_train_and_backtest_fill_the_derived_tables(league, league_conn, tmp_path,
                                                             monkeypatch, capsys):
    league_conn.execute(
        "INSERT INTO historical_moneylines (fight_id, source, price_kind, odds_a, odds_b, "
        "source_date, source_name_a, source_name_b, match_rule) "
        "VALUES (?, 'kaggle:mdabbert/ultimate-ufc-dataset', 'close', -150, 130, '', '', '', 'exact')",
        (league.bouts[-1].fight_id,))
    league_conn.commit()
    league_conn.close()
    monkeypatch.setenv("AP_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(lineup, "FIRST_FOLD", date(2016, 1, 1))
    monkeypatch.setattr(lineup, "SCORE_FROM", date(2017, 1, 1))
    monkeypatch.setattr(lineup, "BLIND_FROM", date(2018, 1, 1))
    monkeypatch.setattr(lineup, "BLIND_THROUGH", date(2018, 3, 1))

    assert cli.main(["rate", "--as-of", league.bouts[-1].day.isoformat()]) == 0
    assert cli.main(["train"]) == 0
    assert cli.main(["backtest", "--resamples", "50"]) == 0
    printed = capsys.readouterr().out
    assert "model/logistic-v1 trained on" in printed and "rows written" in printed
    for window in ("development window", "blind test", "since the blind test"):
        assert window in printed
    assert "point estimates only" in printed       # the last window is a handful of events

    from agentpredict import db
    conn = db.connect(tmp_path / "agentpredict.sqlite", read_only=True)
    assert conn.execute("SELECT COUNT(*) FROM fighter_current_rating").fetchone()[0] > 0
    assert list((tmp_path / "models").glob("logistic-v1_*.json"))
    models = {r[0] for r in conn.execute("SELECT DISTINCT model FROM backtest_forecasts")}
    assert models == {*lineup.STORED_MODELS, "market/close"}
    # Every stored forecast was made by a model that had only seen earlier bouts.
    leaks = conn.execute(
        """SELECT COUNT(*) FROM backtest_forecasts b JOIN fights f USING (fight_id)
           JOIN events e USING (event_id)
           WHERE b.model <> 'market/close' AND b.trained_through >= e.event_date""").fetchone()[0]
    assert leaks == 0
    n_after_first_fold = sum(b.day >= date(2016, 1, 1) for b in league.bouts)
    assert conn.execute("SELECT COUNT(*) FROM backtest_forecasts WHERE model = ?",
                        (lineup.PRODUCTION_MODEL,)).fetchone()[0] == n_after_first_fold
    market = conn.execute(
        "SELECT prob_a, trained_through FROM backtest_forecasts WHERE model = 'market/close'"
    ).fetchall()
    assert len(market) == 1 and market[0][0] == pytest.approx(0.584, abs=5e-4)
    assert market[0][1] is None
