"""Reusable statistical analysis and benchmark integrity audit tools (pure stdlib + common schema)."""

from .stats import (
    coefficient_of_variation,
    describe_series,
    geometric_mean,
    median_abs_deviation,
    paired_round_analysis,
    quantile_inclusive,
    relative_mad,
    round_drift_spearman,
    sample_stdev,
)

__all__ = [
    "coefficient_of_variation",
    "describe_series",
    "geometric_mean",
    "median_abs_deviation",
    "paired_round_analysis",
    "quantile_inclusive",
    "relative_mad",
    "round_drift_spearman",
    "sample_stdev",
]
