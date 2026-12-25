from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import re
import tempfile
import unittest

from src.governance_policy import load_governance_policy
from src.offer_catalog import load_merchants, load_offer_catalog
from src.partner_export import (PARTNER_EXPORT_KEYS, build_partner_audience_summary,
                                build_partner_vouchers, generate_voucher_code,
                                resolve_partner_redemptions)
from src.vault_store import LocalVaultStore


ROOT = Path(__file__).resolve().parents[1]


class PartnerExportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.merchants = load_merchants(ROOT / "config/merchants.json")
        self.catalog = load_offer_catalog(ROOT / "config/offer_catalog.example.json",
                                          merchants=self.merchants,
                                          governance_policy=load_governance_policy(),
                                          import_date=date(2026, 10, 10))
        self.offer = self.catalog.offers[0]

    def test_k_anonymity_and_no_subject_ids(self) -> None:
        decisions = [{"subject_id": f"sub_{n:016x}", "selected_action": "gain_frame",
                      "selected_offer_id": self.offer.offer_id, "merchant_id": self.offer.merchant_id,
                      "realized_outcome": {"redeemed": n == 0}} for n in range(49)]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "erased.json"
            summary = build_partner_audience_summary(decisions, merchants=self.merchants,
                                                     erasure_path=path)
            self.assertEqual(summary[0]["audience_size"], "<50")
            self.assertEqual(summary[0]["redemption_count"], "<50")
            decisions.append({**decisions[-1], "subject_id": "sub_ffffffffffffffff"})
            summary = build_partner_audience_summary(decisions, merchants=self.merchants,
                                                     erasure_path=path)
            self.assertEqual(summary[0]["audience_size"], 50)
            self.assertEqual(summary[0]["selected_method_distribution"], {"gain_frame": 50})
            injected = {**decisions[0], "selected_action": "sub_aaaaaaaaaaaaaaaa"}
            self.assertEqual(build_partner_audience_summary([injected], merchants=self.merchants,
                                                            min_group_size=1, erasure_path=path), [])
            for row in summary:
                self.assertLessEqual(set(row), PARTNER_EXPORT_KEYS)
                self.assertIsNone(re.search(r"sub_[0-9a-f]{16}", json.dumps(row)))

    def test_voucher_codes_are_unlinkable(self) -> None:
        subject_id = "sub_1234567890abcdef"
        codes = {generate_voucher_code(subject_id) for _ in range(10_000)}
        self.assertEqual(len(codes), 10_000)
        self.assertTrue(all(subject_id not in code for code in codes))
        code_offer = next(offer for offer in self.catalog.offers if offer.redemption_mode == "partner_code")
        with tempfile.TemporaryDirectory() as tmp:
            vault = LocalVaultStore(Path(tmp) / "vault.json")
            decisions = [{"subject_id": subject_id, "selected_offer_id": code_offer.offer_id,
                          "selected_action": "gain_frame"}]
            rows = build_partner_vouchers(decisions, catalog=self.catalog, vault=vault,
                                          actor="operator", reason="export", approval=True,
                                          erasure_path=Path(tmp) / "erased.json")
            self.assertEqual(set(rows[0]), {"voucher_code", "offer_id", "valid_until"})
            self.assertNotIn(subject_id, json.dumps(rows))
            resolved = resolve_partner_redemptions(
                [{"voucher_code": rows[0]["voucher_code"], "redeemed_at": "2026-10-11T12:00:00Z"}],
                vault=vault, actor="operator", reason="redemption", approval=True,
                erasure_path=Path(tmp) / "erased.json")
            self.assertEqual(resolved[0]["subject_id"], subject_id)
            self.assertEqual(resolved[0]["value"]["merchant_id"], code_offer.merchant_id)
            self.assertEqual(resolve_partner_redemptions(
                [{"voucher_code": rows[0]["voucher_code"], "redeemed_at": "2026-10-11T12:01:00Z"}],
                vault=vault, actor="operator", reason="redemption", approval=True,
                erasure_path=Path(tmp) / "erased.json"), [])


if __name__ == "__main__":
    unittest.main()
