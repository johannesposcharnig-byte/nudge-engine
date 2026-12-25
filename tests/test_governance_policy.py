from __future__ import annotations

from copy import deepcopy
from datetime import date
from pathlib import Path
import tempfile
import unittest

from src.batch_runner import BatchConfig, run_policy_batch, validate_campaign_config
from src.governance_policy import (
    DEFAULT_POLICY, GovernancePolicyError, load_governance_policy, validate_governance_policy,
)
from src.offer_catalog import OfferCatalog, load_merchants, validate_offer
from src.recommender.candidate_provider import AttachReport
from src.reward import REQUIRED_GUARDRAILS, reward_policy_blockers


ROOT = Path(__file__).resolve().parents[1]


class GovernancePolicyTests(unittest.TestCase):
    def test_missing_file_uses_conservative_defaults(self) -> None:
        policy = load_governance_policy(ROOT / "config" / "no_such_policy.json")
        self.assertEqual(policy.policy_version, "governance_policy_default_conservative")
        self.assertFalse(policy.values["consent"]["profiling_gate_enabled"])
        self.assertEqual(policy.values["vulnerability"]["unknown_policy"], "no_action")
        self.assertEqual(policy.values["min_shadow_runs"], 2)

    def test_vulnerability_override_needs_valid_approval_and_rule(self) -> None:
        payload = deepcopy(DEFAULT_POLICY)
        payload["vulnerability"]["unknown_policy"] = "treat_as_not_vulnerable"
        with self.assertRaises(GovernancePolicyError):
            validate_governance_policy(payload)
        payload["vulnerability"]["rule"] = {"field": "age_flag", "operator": "eq", "value": True}
        payload["vulnerability"]["override_approval_ref"] = {
            "status": "approved", "actor": "owner", "reason": "Reviewed the unknown-state rule",
            "approved_scopes": ["governance_policy"], "linked_run_id": "policy-review-1",
            "timestamp": "2026-10-11T00:00:00Z",
        }
        self.assertEqual(validate_governance_policy(payload).values["vulnerability"]["unknown_policy"],
                         "treat_as_not_vulnerable")

    def test_employer_requires_rule_and_distinct_consent_semantics(self) -> None:
        payload = deepcopy(DEFAULT_POLICY)
        payload["stakeholders"] = ["employer"]
        with self.assertRaises(GovernancePolicyError):
            validate_governance_policy(payload)

    def test_file_policy_has_declared_version_and_sensitive_categories(self) -> None:
        policy = load_governance_policy(ROOT / "config" / "governance_policy.json")
        self.assertEqual(policy.policy_version, "governance_policy_v1_consumer_wallet")
        self.assertIn("apotheke", policy.sensitive_categories)

    def test_contact_cap_policy_wins_over_row_relaxation(self) -> None:
        context = {"active_nudge_requested": True, "reward_calibrated": True,
                   "guardrails": REQUIRED_GUARDRAILS, "consent": True,
                   "vulnerability_flag": False, "recent_nudge_count": 3,
                   "frequency_cap": 10, "governance_policy": deepcopy(DEFAULT_POLICY)}
        self.assertIn("frequency_cap_exceeded", reward_policy_blockers(context))
        context["recent_nudge_count"] = 1
        context["frequency_cap"] = 2
        self.assertNotIn("frequency_cap_exceeded", reward_policy_blockers(context))

    def test_sensitive_categories_and_partner_review_scope(self) -> None:
        policy = deepcopy(DEFAULT_POLICY)
        config = {"campaign_id": "sensitive", "target_category": "apotheke",
                  "target_behavior_type": "adoption", "holdout_ratio": 0.1,
                  "allowed_methods": ["gain_frame"],
                  "decision_model": {"calibration_acknowledged": True},
                  "targeting_mode": "retention", "mode": "shadow"}
        self.assertIn("campaign_config_invalid:sensitive_category",
                      validate_campaign_config(config, governance_policy=policy))
        merchants = load_merchants(ROOT / "config" / "merchants.json")
        offer = {
            "offer_id": "partner_loss", "merchant_id": "restaurant_kreuzberg_02",
            "partner_id": "partner_restaurant_group", "source": "partner",
            "title_internal": "Gutschein", "categories": ["restaurant"],
            "allowed_methods": ["loss_frame"], "valid_from": "2026-10-01",
            "valid_until": "2026-12-31", "redemption_mode": "partner_code",
            "requires_human_review": True, "offer_signals": {"truthful_loss": True},
        }
        self.assertIn("partner_method_not_reviewed", validate_offer(offer, merchants=merchants,
                      import_date=date(2026, 10, 10), governance_policy=policy))
        policy["partner_method_review"] = {"partner_restaurant_group": ["loss_frame"]}
        self.assertNotIn("partner_method_not_reviewed", validate_offer(offer, merchants=merchants,
                          import_date=date(2026, 10, 10), governance_policy=policy))

    def test_batch_rejects_policy_relaxation_and_profiling_missing(self) -> None:
        class BlankProvider:
            def ready(self):
                return True

            def attach(self, rows, *, k, categories):
                return AttachReport([{**row, "offer_candidates": []} for row in rows])

        config = {"run_id": "policy-batch", "campaign_id": "policy", "target_category": "restaurant",
                  "target_behavior_type": "adoption", "holdout_ratio": 0.0,
                  "allowed_methods": ["gain_frame"],
                  "decision_model": {"calibration_acknowledged": True},
                  "targeting_mode": "retention", "mode": "shadow",
                  "governance_policy": deepcopy(DEFAULT_POLICY)}
        row = {"subject_id": "sub_1111111111111111", "consent": True,
               "double_opt_in_confirmed": True, "channels_available": ["email"],
               "experiment_group": "treatment", "frequency_cap": 10,
               "vulnerability_flag": False}
        with tempfile.TemporaryDirectory() as temporary:
            batch = BatchConfig(output_path=Path(temporary) / "decisions.jsonl")
            result = run_policy_batch([row], catalog=OfferCatalog("empty", ()),
                                      provider=BlankProvider(), config=config, batch=batch)
            self.assertEqual(result.policy_override_rejections, 1)
            row["frequency_cap"] = 2
            result = run_policy_batch([row], catalog=OfferCatalog("empty", ()),
                                      provider=BlankProvider(), config=config, batch=batch)
            self.assertEqual(result.policy_override_rejections, 0)
            config["governance_policy"]["consent"]["profiling_gate_enabled"] = True
            result = run_policy_batch([row], catalog=OfferCatalog("empty", ()),
                                      provider=BlankProvider(), config=config, batch=batch)
            self.assertEqual(result.no_action_reasons, {"profiling_consent_missing": 1})


if __name__ == "__main__":
    unittest.main()
