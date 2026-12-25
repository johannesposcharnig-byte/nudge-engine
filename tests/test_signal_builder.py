from __future__ import annotations

import json
import csv
import io
from pathlib import Path
import unittest

from scripts.generate_transaction_sample import generate_transaction_sample
from src.data_contracts import evaluate_transaction_data_contract
from src.input_adapters import InputAdapterError, SourceConfig, adapt_csv_text, adapt_json_payload, adapt_rows
from src.pii_vault import analytics_rows_are_pii_safe
from src.signal_builder import SignalBuilderConfig, build_peer_stats, build_signal_vector


PINS = json.loads((Path(__file__).parent / "fixtures" / "signal_builder_pins.json").read_text())


def _config(*, baseline=None, min_size=50) -> SignalBuilderConfig:
    return SignalBuilderConfig(
        as_of=PINS["as_of"], target_category=PINS["target_category"],
        target_merchant_id=PINS["target_merchant_id"], no_action_baseline=baseline,
        peer_group_min_size=min_size,
    )


def _observations(case: dict) -> list[dict]:
    return [{"subject_id": case["subject_id"], **event} for event in case["events"]]


class SignalBuilderTests(unittest.TestCase):
    def test_ac19_a_deterministic_and_three_hand_calculated_pins(self) -> None:
        for case in PINS["cases"]:
            with self.subTest(case=case["name"]):
                config = _config(baseline=case["no_action_baseline"])
                first = build_signal_vector(_observations(case), config=config, peer_stats=None).as_row()
                second = build_signal_vector(_observations(case), config=config, peer_stats=None).as_row()
                self.assertEqual(first, second)
                for key, expected in case["expected"].items():
                    actual = first[key]
                    if isinstance(expected, float):
                        self.assertEqual(round(actual, 4), expected, key)
                    else:
                        self.assertEqual(actual, expected, key)
                self.assertTrue(case["derivation_notes"])

    def test_ac19_b_normalized_numeric_signals_stay_in_unit_interval(self) -> None:
        # recent_nudge_count is the explicitly approved unweighted counter.
        for case in PINS["cases"]:
            row = build_signal_vector(_observations(case), config=_config(baseline=case["no_action_baseline"]),
                                      peer_stats=None).as_row()
            for key, value in row.items():
                if key in {"recent_nudge_count"} or isinstance(value, bool):
                    continue
                if isinstance(value, (int, float)):
                    self.assertGreaterEqual(value, 0, key)
                    self.assertLessEqual(value, 1, key)

    def test_ac19_c_no_click_means_friction_absent(self) -> None:
        row = build_signal_vector(_observations(PINS["cases"][0]), config=_config(), peer_stats=None).as_row()
        self.assertNotIn("friction_signal", row)

    def test_ac19_d_cold_start_has_zero_fatigue_and_contacts(self) -> None:
        row = build_signal_vector(_observations(PINS["cases"][2]), config=_config(), peer_stats=None).as_row()
        self.assertEqual(row["fatigue_signal"], 0.0)
        self.assertEqual(row["recent_nudge_count"], 0)
        self.assertNotIn("friction_signal", row)

    def test_ac19_e_three_undecayed_purchases_close_gap(self) -> None:
        row = build_signal_vector(_observations(PINS["cases"][0]), config=_config(), peer_stats=None).as_row()
        self.assertGreaterEqual(row["activation_gap"], 0.0)
        self.assertLessEqual(row["activation_gap"], 0.05)

    def test_resistance_signal_matches_fatigue_ignored_component_when_exposures_exist(self) -> None:
        row = build_signal_vector(_observations(PINS["cases"][0]), config=_config(), peer_stats=None).as_row()
        self.assertIn("resistance_signal", row)
        self.assertGreaterEqual(row["resistance_signal"], 0.0)
        self.assertLessEqual(row["resistance_signal"], 1.0)
        # resistance_signal is defined as exactly the ignored_ratio component that
        # fatigue_signal already folds in: fatigue = mean(exposure_norm, ignored_ratio).
        # Back-calculating confirms both signals share one underlying measured quantity
        # (documented, not accidental) rather than duplicating or diverging silently.
        implied_ignored_ratio = 2 * row["fatigue_signal"] - row["recent_exposure_norm"]
        self.assertAlmostEqual(row["resistance_signal"], implied_ignored_ratio, places=6)

    def test_resistance_signal_absent_without_exposures(self) -> None:
        row = build_signal_vector(_observations(PINS["cases"][1]), config=_config(), peer_stats=None).as_row()
        self.assertNotIn("offer_received", {event["event_type"] for event in PINS["cases"][1]["events"]})
        self.assertNotIn("resistance_signal", row)

    def test_ac19_f_signal_row_is_pii_safe_and_adapter_compatible(self) -> None:
        source = SourceConfig(source_id="transactions", source_type="transaction", timestamp_field="observed_at",
                              value_fields=("merchant_id", "category", "amount"), event_type_field="event_type",
                              field_types={"amount": "number"})
        adapted = adapt_rows([{
            "subject_id": "sub_a1b2c3d4e5f60718", "observed_at": "2026-10-10T00:00:00Z",
            "event_type": "purchase", "merchant_id": "merchant_1", "category": "restaurant", "amount": 10,
        }], source, ingested_at="2026-10-12T00:00:00Z")
        row = build_signal_vector(adapted.observations, config=_config(), peer_stats=None).as_row()
        self.assertTrue(analytics_rows_are_pii_safe([row]))
        self.assertNotIn("resistance_signal", row)
        self.assertNotIn("deadline_pressure", row)

    def test_ac19_g_peer_group_threshold_49_and_50(self) -> None:
        config = _config()
        vectors = []
        for index in range(50):
            observations = [{"subject_id": f"sub_{index:016x}", "observed_at": PINS["as_of"],
                             "event_type": "purchase", "value": {"merchant_id": "merchant_1",
                                                                  "category": "restaurant", "amount": 1}}]
            vectors.append(build_signal_vector(observations, config=config, peer_stats=None))
        for size, expected in [(49, False), (50, True)]:
            peer_stats = build_peer_stats((vector.as_peer_row() for vector in vectors[:size]), config=config)
            observations = [{"subject_id": "sub_probe", "observed_at": PINS["as_of"],
                             "event_type": "purchase", "value": {"merchant_id": "merchant_1",
                                                                  "category": "restaurant", "amount": 1}}]
            row = build_signal_vector(observations, config=config, peer_stats=peer_stats).as_row()
            self.assertEqual(row["peer_reference_group_valid"], expected)
            self.assertEqual("peer_norm_signal" in row, expected)

    def test_transaction_contract_requires_separate_crm_consent(self) -> None:
        observation = _observations(PINS["cases"][0])[:1]
        held = evaluate_transaction_data_contract(observation)
        self.assertEqual(held.status, "hold")
        self.assertIn("consent", held.missing_required_groups)
        ready = evaluate_transaction_data_contract(observation, [{"subject_id": "sub_a", "consent": True}])
        self.assertEqual(ready.status, "ready")
        self.assertEqual(ready.outcome_profile["field"], "redeemed")

    def test_synthetic_sample_has_seven_types_and_cold_start(self) -> None:
        first = generate_transaction_sample(seed=41)
        self.assertEqual(first, generate_transaction_sample(seed=41))
        self.assertEqual(len({row["subject_id"] for row in first}), 1000)
        self.assertEqual({row["event_type"] for row in first}, {
            "purchase", "deposit", "offer_received", "offer_clicked", "offer_redeemed",
            "nudge_sent", "preference_stated",
        })
        first_subject = first[0]["subject_id"]
        self.assertNotIn("offer_received", {row["event_type"] for row in first if row["subject_id"] == first_subject})

    def test_month_boundary_uses_governance_timezone_and_unknown_events_are_counted(self) -> None:
        config = SignalBuilderConfig(as_of="2026-10-01T00:30:00Z", target_category="restaurant",
                                     target_merchant_id=None)
        rows = [
            {"subject_id": "sub_a", "observed_at": "2026-09-30T21:59:00Z", "event_type": "nudge_sent",
             "value": {"method": "gain_frame"}},
            {"subject_id": "sub_a", "observed_at": "2026-09-30T22:00:00Z", "event_type": "nudge_sent",
             "value": {"method": "gain_frame"}},
            {"subject_id": "sub_a", "observed_at": "2026-09-30T22:00:00Z", "event_type": "unknown_event",
             "value": {}},
        ]
        row = build_signal_vector(rows, config=config, peer_stats=None).as_row()
        self.assertEqual(row["recent_nudge_count"], 1)
        self.assertEqual(row["ignored_event_types"], {"unknown_event": 1})
        self.assertEqual(row["fatigue_signal"], 0.0)

    def test_required_event_value_fields_cannot_be_silently_omitted(self) -> None:
        with self.assertRaisesRegex(ValueError, "merchant_id"):
            build_signal_vector([{"subject_id": "sub_a", "observed_at": PINS["as_of"],
                                  "event_type": "purchase", "value": {"category": "restaurant", "amount": 10}}],
                                config=_config(), peer_stats=None)

    def test_all_seven_event_types_pass_through_existing_json_adapter(self) -> None:
        sample = generate_transaction_sample(seed=41, subjects=120)
        subject = next(row["subject_id"] for row in sample if row["event_type"] == "offer_redeemed")
        raw = [row for row in sample if row["subject_id"] == subject]
        value_fields = {
            "purchase": ("merchant_id", "category", "amount"),
            "deposit": ("amount",),
            "offer_received": ("offer_id", "merchant_id"),
            "offer_clicked": ("offer_id",),
            "offer_redeemed": ("offer_id", "merchant_id"),
            "nudge_sent": ("method",),
            "preference_stated": ("categories",),
        }
        adapted = []
        for kind, fields in value_fields.items():
            config = SourceConfig(
                source_id=kind, source_type="transaction", timestamp_field="observed_at",
                value_fields=fields, event_type_field="event_type",
                field_types={"categories": "string_list"} if kind == "preference_stated" else {},
            )
            rows = [{"subject_id": row["subject_id"], "observed_at": row["observed_at"],
                     "event_type": row["event_type"],
                     **{field: row["value"][field] for field in fields}}
                    for row in raw if row["event_type"] == kind]
            adapted.extend(adapt_json_payload(rows, config, ingested_at="2026-10-12T00:00:00Z").observations)
        self.assertEqual({item.event_type for item in adapted}, set(value_fields))
        config = SignalBuilderConfig(as_of="2026-10-11T00:00:00Z", target_category="restaurant",
                                     target_merchant_id=None)
        row = build_signal_vector(adapted, config=config, peer_stats=None).as_row()
        self.assertIn("intention_signal", row)
        self.assertIn("friction_signal", row)

    def test_csv_string_list_uses_json_array_and_rejects_scalar(self) -> None:
        config = SourceConfig(source_id="preference", source_type="crm", timestamp_field="observed_at",
                              value_fields=("categories",), event_type_field="event_type",
                              field_types={"categories": "string_list"})
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=["subject_id", "observed_at", "event_type", "categories"])
        writer.writeheader()
        writer.writerow({"subject_id": "sub_a", "observed_at": PINS["as_of"],
                         "event_type": "preference_stated", "categories": '["restaurant", "cinema"]'})
        adapted = adapt_csv_text(buffer.getvalue(), config, ingested_at="2026-10-12T00:00:00Z")
        self.assertEqual(adapted.observations[0].value, ["restaurant", "cinema"])
        self.assertEqual(build_signal_vector(adapted.observations, config=_config(), peer_stats=None)
                         .as_row()["intention_signal"], 1.0)
        with self.assertRaises(InputAdapterError):
            adapt_json_payload([{"subject_id": "sub_a", "observed_at": PINS["as_of"],
                                 "event_type": "preference_stated", "categories": "restaurant"}],
                               config, ingested_at="2026-10-12T00:00:00Z")


if __name__ == "__main__":
    unittest.main()
