"""The method-of-victory model: a proper distribution that ignores listing order."""

import numpy as np
import pytest

from agentpredict.modeling import features as F
from agentpredict.modeling.method import (
    METHODS,
    MethodModel,
    method_class,
    method_classes,
    outcome_probabilities,
)


@pytest.fixture(scope="module")
def table(league):
    return F.build_feature_table(league.bouts, league.attributes, league.stats)


def test_method_classes():
    assert [method_class(m) for m in ("KO/TKO", "DOC", "SUB", "U-DEC", "S-DEC", "M-DEC")] == [
        0, 0, 1, 2, 2, 2]
    assert method_class("DQ") is None and method_class(None) is None
    assert len(METHODS) == 3


def test_bouts_without_a_winner_have_no_class(table):
    classes = method_classes(table)
    assert (classes[~table.decisive] == -1).all()
    assert set(classes[table.decisive]) <= {0, 1, 2}


def test_conditionals_and_joint_are_proper_distributions(table):
    rows = np.arange(len(table))
    model = MethodModel()
    model.fit(table, rows[:600])
    given = model.predict(table, rows[600:])
    assert given.shape == (len(table) - 600, 2, 3)
    assert np.isfinite(given).all() and (given > 0).all()
    assert np.allclose(given.sum(axis=2), 1)
    joint = outcome_probabilities(np.full(len(given), 0.3), given)
    assert joint.shape == (len(given), 6) and np.allclose(joint.sum(axis=1), 1)
    assert np.allclose(joint[:, :3].sum(axis=1), 0.3)


def test_swapping_the_fighters_swaps_the_conditionals(league, table, corner_swapper):
    swapped = F.build_feature_table([corner_swapper(b) for b in league.bouts],
                                    league.attributes, league.stats)
    rows = np.arange(len(table))
    one, other = MethodModel(), MethodModel()
    one.fit(table, rows[:600])
    other.fit(swapped, rows[:600])
    # Training on the mirrored league gives the same model …
    assert np.allclose(one.coef_, other.coef_, atol=1e-6)
    # … and the same model gives each fighter the same distribution whichever side they are on.
    forward, backward = one.predict(table, rows[600:]), one.predict(swapped, rows[600:])
    assert np.allclose(forward[:, 0], backward[:, 1], atol=1e-9)
    assert np.allclose(forward[:, 1], backward[:, 0], atol=1e-9)
    p = np.linspace(0.1, 0.9, len(forward))
    joint, mirrored = outcome_probabilities(p, forward), outcome_probabilities(1 - p, backward)
    assert np.allclose(joint[:, :3], mirrored[:, 3:]) and np.allclose(joint[:, 3:], mirrored[:, :3])


def test_with_no_inputs_the_model_is_the_recent_base_rate(table):
    rows = np.arange(600)
    model = MethodModel((), (), (), window_years=None)
    model.fit(table, rows)
    classes = method_classes(table)[rows]
    share = np.bincount(classes[classes >= 0], minlength=3) / (classes >= 0).sum()
    given = model.predict(table, np.array([700, 701]))
    assert np.allclose(given[0, 0], share, atol=0.005) and np.allclose(given[0, 0], given[1, 1])


def test_training_window_drops_old_bouts(table):
    rows = np.arange(len(table))
    recent, everything = MethodModel(window_years=1.0), MethodModel(window_years=None)
    recent.fit(table, rows)
    everything.fit(table, rows)
    assert not np.allclose(recent.coef_, everything.coef_)
    # Rewriting bouts older than the window changes nothing for the windowed model.
    cutoff = table.days.max() - np.timedelta64(366, "D")
    late = rows[table.days >= cutoff]
    again = MethodModel(window_years=1.0)
    again.fit(table, late)
    assert np.allclose(recent.coef_, again.coef_)


def test_fit_never_looks_at_rows_it_was_not_given(league, league_factory):
    """Changing every later result leaves a model fitted on earlier rows untouched."""
    from dataclasses import replace

    table = F.build_feature_table(league.bouts, league.attributes, league.stats)
    altered_bouts = [b if i < 600 or not b.decisive else replace(b, method="SUB")
                     for i, b in enumerate(league.bouts)]
    altered = F.build_feature_table(altered_bouts, league.attributes, league.stats)
    one, other = MethodModel(), MethodModel()
    one.fit(table, np.arange(600))
    other.fit(altered, np.arange(600))
    assert np.allclose(one.coef_, other.coef_) and np.allclose(one.intercept_, other.intercept_)
