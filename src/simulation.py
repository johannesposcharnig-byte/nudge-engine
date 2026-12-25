"""Small simulation and confidence-interval helpers for acceptance tests."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class EffectInterval:
    effect_estimate: float
    ci_lower: float
    ci_upper: float
    ci_method: str
    sample_size: int
    confidence_level: float
    degrees_of_freedom: float | None = None
    small_sample_warning: bool = False

    @property
    def contains_null(self) -> bool:
        return self.ci_lower <= 0.0 <= self.ci_upper

    def as_uncertainty(self) -> dict[str, Any]:
        return {
            "effect_estimate": self.effect_estimate,
            "ci_lower": self.ci_lower,
            "ci_upper": self.ci_upper,
            "ci_method": self.ci_method,
            "sample_size": self.sample_size,
            "confidence_level": self.confidence_level,
            "contains_null": self.contains_null,
            "degrees_of_freedom": self.degrees_of_freedom,
            "small_sample_warning": self.small_sample_warning,
        }


def simulate_ab_outcomes(
    *,
    sample_size: int = 200,
    treatment_effect: float = 0.5,
    baseline: float = 1.0,
    noise_sd: float = 1.0,
    seed: int = 7,
) -> tuple[list[float], list[float]]:
    rng = random.Random(seed)
    control = [rng.gauss(baseline, noise_sd) for _ in range(sample_size // 2)]
    treatment = [rng.gauss(baseline + treatment_effect, noise_sd) for _ in range(sample_size - len(control))]
    return treatment, control


def mean(values: list[float]) -> float:
    return sum(values) / len(values)


def sample_variance(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    value_mean = mean(values)
    return sum((value - value_mean) ** 2 for value in values) / (len(values) - 1)


def _betacf(a: float, b: float, x: float, *, max_iter: int = 300, eps: float = 3e-14) -> float:
    """Continued fraction for the regularized incomplete beta (Numerical Recipes, betacf)."""
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    d = 1.0 / d if abs(d) > 1e-300 else 1e300
    h = d
    for m in range(1, max_iter + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = 1.0 / d if abs(d) > 1e-300 else 1e300
        c = 1.0 + aa / c if abs(c) > 1e-300 else 1e300
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = 1.0 / d if abs(d) > 1e-300 else 1e300
        c = 1.0 + aa / c if abs(c) > 1e-300 else 1e300
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def regularized_incomplete_beta(a: float, b: float, x: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    ln_front = (math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                + a * math.log(x) + b * math.log(1.0 - x))
    front = math.exp(ln_front)
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1.0 - x) / b


def student_t_cdf(t: float, df: float) -> float:
    x = df / (df + t * t)
    tail = 0.5 * regularized_incomplete_beta(df / 2.0, 0.5, x)
    return 1.0 - tail if t >= 0 else tail


def student_t_ppf(p: float, df: float) -> float:
    """Inverse CDF by bisection; p in (0, 1), df > 0."""
    if not 0.0 < p < 1.0 or df <= 0:
        raise ValueError("p must be in (0, 1) and df positive.")
    if p < 0.5:
        return -student_t_ppf(1.0 - p, df)
    lo, hi = 0.0, 1.0
    while student_t_cdf(hi, df) < p:
        hi *= 2.0
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if student_t_cdf(mid, df) < p:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def welch_degrees_of_freedom(var_t: float, n_t: int, var_c: float, n_c: int) -> float:
    a, b = var_t / n_t, var_c / n_c
    denominator = (a * a) / (n_t - 1) + (b * b) / (n_c - 1)
    if denominator == 0.0:
        return float(n_t + n_c - 2)   # beide Varianzen 0: degenerierter Fall, konservativ
    return (a + b) ** 2 / denominator


def ab_mean_difference_ci(
    treatment: list[float],
    control: list[float],
    *,
    confidence_level: float = 0.95,
) -> EffectInterval:
    if len(treatment) < 2 or len(control) < 2:
        raise ValueError("Each arm needs at least two observations for a variance estimate.")

    estimate = mean(treatment) - mean(control)
    var_t, var_c = sample_variance(treatment), sample_variance(control)
    se = math.sqrt(var_t / len(treatment) + var_c / len(control))
    df = welch_degrees_of_freedom(var_t, len(treatment), var_c, len(control))
    alpha = 1.0 - confidence_level
    t_value = student_t_ppf(1.0 - alpha / 2.0, df)
    margin = t_value * se
    return EffectInterval(
        effect_estimate=estimate,
        ci_lower=estimate - margin,
        ci_upper=estimate + margin,
        ci_method="welch_t",
        sample_size=len(treatment) + len(control),
        confidence_level=confidence_level,
        degrees_of_freedom=round(df, 3),
        small_sample_warning=min(len(treatment), len(control)) < 30,
    )


def bootstrap_mean_difference_ci(
    treatment: list[float],
    control: list[float],
    *,
    confidence_level: float = 0.90,
    iterations: int = 500,
    seed: int = 11,
) -> EffectInterval:
    if not treatment or not control:
        raise ValueError("Treatment and control samples must be non-empty.")

    rng = random.Random(seed)
    estimates = []
    for _ in range(iterations):
        sampled_treatment = [rng.choice(treatment) for _ in treatment]
        sampled_control = [rng.choice(control) for _ in control]
        estimates.append(mean(sampled_treatment) - mean(sampled_control))

    estimates.sort()
    lower_q = (1.0 - confidence_level) / 2.0
    upper_q = 1.0 - lower_q
    lower_index = max(0, min(len(estimates) - 1, int(lower_q * len(estimates))))
    upper_index = max(0, min(len(estimates) - 1, int(upper_q * len(estimates)) - 1))
    return EffectInterval(
        effect_estimate=mean(treatment) - mean(control),
        ci_lower=estimates[lower_index],
        ci_upper=estimates[upper_index],
        ci_method="bootstrap",
        sample_size=len(treatment) + len(control),
        confidence_level=confidence_level,
    )
