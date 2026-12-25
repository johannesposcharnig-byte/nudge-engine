from __future__ import annotations

from copy import deepcopy
from datetime import date
import json
from pathlib import Path
import tempfile
import unittest

from src.governance_policy import load_governance_policy
from src.offer_catalog import OfferCatalogError, load_merchants, load_offer_catalog, validate_offer


ROOT = Path(__file__).resolve().parents[1]
IMPORT_DATE = date(2026, 10, 11)


class OfferCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.merchants = load_merchants(ROOT / "config" / "merchants.json")
        cls.policy = load_governance_policy(ROOT / "config" / "governance_policy.json")
        cls.example = json.loads((ROOT / "config" / "offer_catalog.example.json").read_text())

    def test_example_loads_and_preserves_catalog_order(self) -> None:
        catalog = load_offer_catalog(ROOT / "config" / "offer_catalog.example.json",
                                     merchants=self.merchants, governance_policy=self.policy,
                                     import_date=IMPORT_DATE)
        self.assertEqual(len(catalog.offers), 3)
        self.assertEqual(catalog.get("popcorn_3eur").merchant_id, "kino_mitte_01")
        self.assertEqual([offer.offer_id for offer in catalog.active_offers_for_merchant(
            "restaurant_mitte_01", as_of=IMPORT_DATE)], ["restaurant_mitte_5eur"])
        self.assertTrue(catalog.is_contraindicated("popcorn_3eur", {"vulnerability_flag": True}))
        self.assertFalse(catalog.is_contraindicated("popcorn_3eur", {"vulnerability_flag": False}))
        self.assertTrue(catalog.is_expired("popcorn_3eur", as_of=date(2027, 1, 1)))

    def test_empty_offers_is_a_valid_catalog(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "empty.json"
            path.write_text(json.dumps({"catalog_version": "2026-10-11T00:00:00Z", "offers": []}))
            catalog = load_offer_catalog(path, merchants=self.merchants,
                                         governance_policy=self.policy, import_date=IMPORT_DATE)
            self.assertEqual(catalog.offers, ())

    def test_shared_validator_rejects_unknown_merchant_and_reserved_method(self) -> None:
        offer = deepcopy(self.example["offers"][0])
        offer["merchant_id"] = "unknown"
        offer["allowed_methods"].append("no_action")
        reasons = validate_offer(offer, merchants=self.merchants, governance_policy=self.policy,
                                 import_date=IMPORT_DATE)
        self.assertIn("unknown_merchant", reasons)
        self.assertIn("reserved_method_no_action", reasons)

    def test_partner_method_review_is_policy_scoped(self) -> None:
        offer = deepcopy(self.example["offers"][2])
        offer["allowed_methods"].append("loss_frame")
        reasons = validate_offer(offer, merchants=self.merchants, governance_policy=self.policy,
                                 import_date=IMPORT_DATE)
        self.assertIn("partner_method_not_reviewed", reasons)
        values = self.policy.as_dict()
        values["partner_method_review"] = {"partner_restaurant_group": ["loss_frame"]}
        self.assertNotIn("partner_method_not_reviewed", validate_offer(
            offer, merchants=self.merchants, governance_policy=values, import_date=IMPORT_DATE))

    def test_json_loader_reuses_validator_and_reports_codes(self) -> None:
        changed = deepcopy(self.example)
        changed["offers"][1]["valid_until"] = "2026-09-01"
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "catalog.json"
            path.write_text(json.dumps(changed))
            with self.assertRaises(OfferCatalogError) as caught:
                load_offer_catalog(path, merchants=self.merchants, governance_policy=self.policy,
                                   import_date=IMPORT_DATE)
        self.assertIn("expired_on_import", caught.exception.reason_codes)


if __name__ == "__main__":
    unittest.main()
