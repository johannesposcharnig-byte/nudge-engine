from __future__ import annotations

import unittest

from src.pii_vault import pseudonymize_customer_rows, verify_identity_stability


class IdentityCheckTests(unittest.TestCase):
    def test_ac24_a_one_missing_of_one_thousand_holds_without_subject_id(self) -> None:
        rows = [{"customer_id": f"customer_{index}"} for index in range(999)] + [{}]
        check = verify_identity_stability(rows, "customer_id")
        self.assertEqual(check.status, "hold")
        self.assertEqual(check.reason_codes, ["identity_unstable:1_rows_without_identity"])
        self.assertEqual(check.rows_without_identity, 1)
        self.assertTrue(all("subject_id" not in row for row in rows))

    def test_ac24_b_source_identity_field_mismatch_holds(self) -> None:
        rows = {"events": [{"customer_id": "c1"}], "crm_flags": [{"user_id": "u1"}]}
        check = verify_identity_stability(rows, "customer_id")
        self.assertEqual(check.status, "hold")
        self.assertIn("identity_field_mismatch", check.reason_codes)

    def test_ac24_c_conflicting_wallet_id_holds(self) -> None:
        rows = [{"subject_id": "sub_1234567890abcdef", "wallet_id": "wallet_1"},
                {"subject_id": "sub_1234567890abcdef", "wallet_id": "wallet_2"}]
        check = verify_identity_stability(rows, "subject_id")
        self.assertEqual(check.status, "hold")
        self.assertIn("identity_conflict", check.reason_codes)
        self.assertEqual(check.identity_conflicts, 1)

    def test_ac24_d_clean_rows_allow_unchanged_pseudonymization(self) -> None:
        rows = [{"customer_id": "c1", "wallet_id": "wallet_1"},
                {"customer_id": "c1", "wallet_id": "wallet_1"}]
        check = verify_identity_stability(rows, "customer_id")
        self.assertEqual(check.status, "ok")
        result = pseudonymize_customer_rows(rows, secret_key="vault-secret", identity_fields=["customer_id"])
        self.assertEqual(result.analytics_rows[0]["subject_id"], result.analytics_rows[1]["subject_id"])


if __name__ == "__main__":
    unittest.main()
