"""Uncertainty for forecast metrics via the event-clustered bootstrap.

Fights on the same card are not independent draws (shared date, judges,
altitude, and — for our models — a shared training cutoff), so resampling
individual fights understates uncertainty. We resample whole *events* with
replacement instead.

``paired_difference`` answers "is model A better than model B?" by
bootstrapping the difference in per-fight scores over the same resampled
events, which removes the large shared variance between two forecasters
scored on the same fights.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

__all__ = ["Interval", "cluster_bootstrap", "paired_difference"]


@dataclass(frozen=True)
class Interval:
    estimate: float
    lower: float
    upper: float
    confidence: float

    def excludes(self, value: float = 0.0) -> bool:
        return self.lower > value or self.upper < value


def _cluster_indices(clusters) -> list[np.ndarray]:
    clusters = np.asarray(clusters)
    _, inverse = np.unique(clusters, return_inverse=True)
    order = np.argsort(inverse, kind="stable")
    boundaries = np.flatnonzero(np.diff(inverse[order])) + 1
    return np.split(order, boundaries)


def cluster_bootstrap(
    per_item: np.ndarray,
    clusters,
    *,
    statistic: Callable[[np.ndarray], float] = np.mean,
    n_resamples: int = 2000,
    confidence: float = 0.95,
    seed: int = 0,
) -> Interval:
    """Percentile interval for ``statistic`` of per-item scores, resampling clusters."""
    per_item = np.asarray(per_item, dtype=float)
    groups = _cluster_indices(clusters)
    if len(per_item) != sum(len(g) for g in groups):
        raise ValueError("per_item and clusters must be the same length")
    rng = np.random.default_rng(seed)
    n = len(groups)
    draws = np.empty(n_resamples)
    for i in range(n_resamples):
        picked = rng.integers(0, n, size=n)
        draws[i] = statistic(per_item[np.concatenate([groups[j] for j in picked])])
    alpha = (1 - confidence) / 2
    return Interval(
        estimate=float(statistic(per_item)),
        lower=float(np.quantile(draws, alpha)),
        upper=float(np.quantile(draws, 1 - alpha)),
        confidence=confidence,
    )


def paired_difference(
    scores_a: np.ndarray,
    scores_b: np.ndarray,
    clusters,
    *,
    n_resamples: int = 2000,
    confidence: float = 0.95,
    seed: int = 0,
) -> Interval:
    """Interval for mean(scores_a − scores_b) on the same fights.

    For a loss (log loss, Brier), a negative estimate whose interval excludes
    zero means A is credibly better than B.
    """
    scores_a = np.asarray(scores_a, dtype=float)
    scores_b = np.asarray(scores_b, dtype=float)
    if scores_a.shape != scores_b.shape:
        raise ValueError("score arrays must be the same shape")
    return cluster_bootstrap(
        scores_a - scores_b, clusters, n_resamples=n_resamples, confidence=confidence, seed=seed
    )
