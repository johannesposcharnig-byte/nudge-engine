"""Deterministic one-parameter-at-a-time sensitivity report for decision model v3."""

from __future__ import annotations

from dataclasses import asdict, fields, replace
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.adaptation import generate_100_person_adaptation_sample
from src.behavioral_methods import FIT_SCORE_SPEC_V2
from src.reward import (
    ActionFitWeights,
    DecisionConstants,
    DecisionWeights,
    DECISION_MODEL_VERSION,
    RiskWeights,
    policy_decision_for_person,
)


PERTURBATION_RATIO = 0.25
MAX_FLIP_RATE = 0.15
UNMEASURABLE_CONSTANTS = {"natural_progress_prior", "deadline_pressure_window_days"}
DECISION_WEIGHT_FIELDS = ("risk_penalty", "burden_cost", "uncertainty_penalty", "no_action_margin")
NON_PROXY_FIT_FIELDS = ("mechanism_barrier", "current_state", "journey", "channel", "historical_response")


def _clip(value: float) -> float:
    return max(0.0, min(1.0, value))


def _perturb(value: float, direction: int) -> float:
    return _clip(value * (1.0 + direction * PERTURBATION_RATIO))


def _rows() -> list[tuple[str, dict]]:
    return [
        (f"41:{row['user_id']}", row)
        for row in generate_100_person_adaptation_sample(seed=41)
    ] + [
        (f"42:{row['user_id']}", row)
        for row in generate_100_person_adaptation_sample(seed=42, sample_size=400)
    ]


def _decision(row: dict, *, fit_weights: ActionFitWeights, risk_weights: RiskWeights,
              decision_weights: DecisionWeights, constants: DecisionConstants) -> dict:
    return policy_decision_for_person(
        row, fit_weights=fit_weights, risk_weights=risk_weights,
        weights=decision_weights, constants=constants,
    )


def _parameters() -> list[tuple[str, str, str, float]]:
    parameters = []
    for model_name, model in (
        ("ActionFitWeights", ActionFitWeights()),
        ("RiskWeights", RiskWeights()),
        ("DecisionWeights", DecisionWeights()),
        ("DecisionConstants", DecisionConstants()),
    ):
        for field in fields(model):
            if model_name == "DecisionWeights" and field.name not in DECISION_WEIGHT_FIELDS:
                continue
            parameters.append((model_name, field.name, "", float(getattr(model, field.name))))
    for method, spec in FIT_SCORE_SPEC_V2.items():
        for kind, weights in (("enabler_weights", spec.enabler_weights), ("dampener_weights", spec.dampener_weights)):
            for signal, value in weights.items():
                parameters.append((method, kind, signal, float(value)))
    return parameters


def _fit_variant(field_name: str, value: float) -> ActionFitWeights:
    values = asdict(ActionFitWeights())
    values[field_name] = value
    if field_name in NON_PROXY_FIT_FIELDS:
        total = sum(values[name] for name in NON_PROXY_FIT_FIELDS)
        for name in NON_PROXY_FIT_FIELDS:
            values[name] /= total
    return ActionFitWeights(**values)


def _risk_variant(field_name: str, value: float) -> RiskWeights:
    values = asdict(RiskWeights())
    values[field_name] = value
    total = sum(values.values())
    return RiskWeights(**{name: weight / total for name, weight in values.items()})


def run_sensitivity() -> tuple[list[dict], list[dict]]:
    rows = _rows()
    fit_base, risk_base = ActionFitWeights(), RiskWeights()
    decision_base, constants_base = DecisionWeights(), DecisionConstants()
    baseline = {
        subject_id: _decision(row, fit_weights=fit_base, risk_weights=risk_base,
                              decision_weights=decision_base, constants=constants_base)
        for subject_id, row in rows
    }
    results: list[dict] = []
    all_flips: list[dict] = []
    for model_name, field_name, signal, original_value in _parameters():
        parameter_name = (
            f"FIT_SCORE_SPEC_V2.{model_name}.{field_name}.{signal}"
            if signal else f"{model_name}.{field_name}"
        )
        if model_name == "DecisionConstants" and field_name in UNMEASURABLE_CONSTANTS:
            results.append({"parameter": parameter_name, "direction": "±25%", "flip_rate": None,
                            "flips": None, "perturbed_value": None, "status": "noch ohne Laufzeitpfad"})
            continue
        for direction in (-1, 1):
            fit_weights, risk_weights = fit_base, risk_base
            decision_weights, constants = decision_base, constants_base
            changed_value = _perturb(original_value, direction)
            if model_name == "ActionFitWeights":
                fit_weights = _fit_variant(field_name, changed_value)
            elif model_name == "RiskWeights":
                risk_weights = _risk_variant(field_name, changed_value)
            elif model_name == "DecisionWeights":
                decision_weights = replace(decision_base, **{field_name: changed_value})
            elif model_name == "DecisionConstants":
                constants = replace(constants_base, **{field_name: changed_value})
            else:
                spec = FIT_SCORE_SPEC_V2[model_name]
                changed_weights = {**getattr(spec, field_name), signal: changed_value}
                FIT_SCORE_SPEC_V2[model_name] = replace(spec, **{field_name: changed_weights})
            try:
                flips = []
                for subject_id, row in rows:
                    changed = _decision(row, fit_weights=fit_weights, risk_weights=risk_weights,
                                        decision_weights=decision_weights, constants=constants)
                    before = baseline[subject_id]
                    if changed["selected_action"] != before["selected_action"]:
                        reward_before = float(before["selected_result"]["reward"])
                        reward_after = float(changed["selected_result"]["reward"])
                        flips.append({
                            "parameter": parameter_name,
                            "direction": "-25%" if direction < 0 else "+25%",
                            "subject_id": subject_id,
                            "before": before["selected_action"],
                            "after": changed["selected_action"],
                            "reward_delta": round(abs(reward_before - reward_after), 4),
                        })
                all_flips.extend(flips)
                results.append({
                    "parameter": parameter_name,
                    "direction": "-25%" if direction < 0 else "+25%",
                    "perturbed_value": changed_value,
                    "flip_rate": len(flips) / len(rows),
                    "flips": len(flips),
                    "status": "measured",
                })
            finally:
                if signal:
                    FIT_SCORE_SPEC_V2[model_name] = spec
    return results, all_flips


def report_markdown(results: list[dict], flips: list[dict]) -> str:
    margin = DecisionWeights().no_action_margin
    lines = [
        f"# Sensitivitätsreport {DECISION_MODEL_VERSION}", "",
        "Datensatz: 100 Personen (Seed 41) plus 400 Personen (Seed 42); Kandidatenmodus `legacy_global`.",
        "Einzelstörungen ±25 %, Koeffizienten auf [0, 1] begrenzt und normierte Gewichte nach jeder Störung renormiert.",
        "Der negative historische Antwort-Inkrementwert −0,1 wird durch diese Clip-Regel bei beiden Störungen 0.", "",
        "`selected_offer_id` ist erst im Per-Subject-Modus ab Phase 4 messbar.", "",
        "| Parameter | Störung | Störwert vor Renormierung | Top-1-Flip-Rate | Flips | Status |",
        "|---|---:|---:|---:|---:|---|",
    ]
    for item in results:
        rate = "nicht messbar" if item["flip_rate"] is None else f"{item['flip_rate']:.2%}"
        count = "–" if item["flips"] is None else str(item["flips"])
        value = "–" if item["perturbed_value"] is None else f"{item['perturbed_value']:.4f}"
        lines.append(f"| `{item['parameter']}` | {item['direction']} | {value} | {rate} | {count} | {item['status']} |")
    violations = sorted(
        (item for item in flips if item["reward_delta"] > 2 * margin),
        key=lambda item: item["reward_delta"], reverse=True,
    )
    lines.extend(["", f"Flip-Zeilen mit Reward-Differenz > 2 × Margin ({2 * margin:.2f}): {len(violations)}", ""])
    for item in violations:
        lines.append(
            f"- `{item['parameter']}` {item['direction']}, {item['subject_id']}: "
            f"{item['before']} → {item['after']}, |Δreward|={item['reward_delta']:.4f}"
        )
    if not violations:
        lines.append("Keine.")
    lines.extend(["", "## Größte Flips", ""])
    for item in sorted(flips, key=lambda item: item["reward_delta"], reverse=True)[:25]:
        lines.append(
            f"- `{item['parameter']}` {item['direction']}, {item['subject_id']}: "
            f"{item['before']} → {item['after']}, |Δreward|={item['reward_delta']:.4f}"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    results, flips = run_sensitivity()
    report = report_markdown(results, flips)
    path = ROOT / "docs" / "SENSITIVITY_REPORT_decision_model_v3.md"
    path.write_text(report, encoding="utf-8")
    (ROOT / "docs" / f"SENSITIVITY_REPORT_{DECISION_MODEL_VERSION}.md").write_text(report, encoding="utf-8")
    print(f"{path}: {len(results)} parameter perturbations, {len(flips)} flipped decisions")


if __name__ == "__main__":
    main()
