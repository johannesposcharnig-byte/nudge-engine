"""Deterministic campaign holdout assignment (spec section 4.8)."""

from __future__ import annotations

import hashlib
import hmac


def assign_experiment_group(subject_id: str, *, campaign_id: str,
                            holdout_ratio: float = 0.10) -> str:
    if not 0.0 <= holdout_ratio <= 1.0:
        raise ValueError("holdout_ratio must be in [0, 1]")
    digest = hmac.new(campaign_id.encode("utf-8"), subject_id.encode("utf-8"), hashlib.sha256).hexdigest()
    value = int(digest[:8], 16) / 2**32
    return "control" if value < holdout_ratio else "treatment"
