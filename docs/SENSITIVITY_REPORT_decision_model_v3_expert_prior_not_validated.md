# Sensitivitätsreport decision_model_v3_expert_prior_not_validated

Datensatz: 100 Personen (Seed 41) plus 400 Personen (Seed 42); Kandidatenmodus `legacy_global`.
Einzelstörungen ±25 %, Koeffizienten auf [0, 1] begrenzt und normierte Gewichte nach jeder Störung renormiert.
Der negative historische Antwort-Inkrementwert −0,1 wird durch diese Clip-Regel bei beiden Störungen 0.

`selected_offer_id` ist erst im Per-Subject-Modus ab Phase 4 messbar.

| Parameter | Störung | Störwert vor Renormierung | Top-1-Flip-Rate | Flips | Status |
|---|---:|---:|---:|---:|---|
| `ActionFitWeights.mechanism_barrier` | -25% | 0.3000 | 0.60% | 3 | measured |
| `ActionFitWeights.mechanism_barrier` | +25% | 0.5000 | 0.20% | 1 | measured |
| `ActionFitWeights.current_state` | -25% | 0.1125 | 0.00% | 0 | measured |
| `ActionFitWeights.current_state` | +25% | 0.1875 | 0.00% | 0 | measured |
| `ActionFitWeights.journey` | -25% | 0.0750 | 0.00% | 0 | measured |
| `ActionFitWeights.journey` | +25% | 0.1250 | 0.00% | 0 | measured |
| `ActionFitWeights.channel` | -25% | 0.0750 | 0.20% | 1 | measured |
| `ActionFitWeights.channel` | +25% | 0.1250 | 0.60% | 3 | measured |
| `ActionFitWeights.historical_response` | -25% | 0.1875 | 0.40% | 2 | measured |
| `ActionFitWeights.historical_response` | +25% | 0.3125 | 0.20% | 1 | measured |
| `ActionFitWeights.trait_proxy` | -25% | 0.0750 | 0.20% | 1 | measured |
| `ActionFitWeights.trait_proxy` | +25% | 0.1250 | 0.20% | 1 | measured |
| `ActionFitWeights.contradiction_penalty` | -25% | 0.2625 | 0.00% | 0 | measured |
| `ActionFitWeights.contradiction_penalty` | +25% | 0.4375 | 0.00% | 0 | measured |
| `RiskWeights.autonomy` | -25% | 0.0750 | 0.00% | 0 | measured |
| `RiskWeights.autonomy` | +25% | 0.1250 | 0.00% | 0 | measured |
| `RiskWeights.manipulation` | -25% | 0.1875 | 0.00% | 0 | measured |
| `RiskWeights.manipulation` | +25% | 0.3125 | 0.00% | 0 | measured |
| `RiskWeights.vulnerability` | -25% | 0.2250 | 0.40% | 2 | measured |
| `RiskWeights.vulnerability` | +25% | 0.3750 | 0.60% | 3 | measured |
| `RiskWeights.fatigue` | -25% | 0.1875 | 0.60% | 3 | measured |
| `RiskWeights.fatigue` | +25% | 0.3125 | 0.40% | 2 | measured |
| `RiskWeights.social_pressure` | -25% | 0.0750 | 0.00% | 0 | measured |
| `RiskWeights.social_pressure` | +25% | 0.1250 | 0.00% | 0 | measured |
| `DecisionWeights.risk_penalty` | -25% | 0.5625 | 1.60% | 8 | measured |
| `DecisionWeights.risk_penalty` | +25% | 0.9375 | 2.60% | 13 | measured |
| `DecisionWeights.burden_cost` | -25% | 0.0225 | 0.40% | 2 | measured |
| `DecisionWeights.burden_cost` | +25% | 0.0375 | 0.00% | 0 | measured |
| `DecisionWeights.uncertainty_penalty` | -25% | 0.1350 | 0.00% | 0 | measured |
| `DecisionWeights.uncertainty_penalty` | +25% | 0.2250 | 0.00% | 0 | measured |
| `DecisionWeights.no_action_margin` | -25% | 0.0375 | 0.60% | 3 | measured |
| `DecisionWeights.no_action_margin` | +25% | 0.0625 | 0.40% | 2 | measured |
| `DecisionConstants.manipulation_risk_low` | -25% | 0.1125 | 0.20% | 1 | measured |
| `DecisionConstants.manipulation_risk_low` | +25% | 0.1875 | 0.00% | 0 | measured |
| `DecisionConstants.manipulation_risk_medium` | -25% | 0.3750 | 0.00% | 0 | measured |
| `DecisionConstants.manipulation_risk_medium` | +25% | 0.6250 | 0.00% | 0 | measured |
| `DecisionConstants.manipulation_risk_high` | -25% | 0.6375 | 0.00% | 0 | measured |
| `DecisionConstants.manipulation_risk_high` | +25% | 1.0000 | 0.00% | 0 | measured |
| `DecisionConstants.autonomy_risk_governance` | -25% | 0.4500 | 0.00% | 0 | measured |
| `DecisionConstants.autonomy_risk_governance` | +25% | 0.7500 | 0.00% | 0 | measured |
| `DecisionConstants.autonomy_risk_other` | -25% | 0.1125 | 0.00% | 0 | measured |
| `DecisionConstants.autonomy_risk_other` | +25% | 0.1875 | 0.00% | 0 | measured |
| `DecisionConstants.social_pressure_risk` | -25% | 0.4500 | 0.00% | 0 | measured |
| `DecisionConstants.social_pressure_risk` | +25% | 0.7500 | 0.00% | 0 | measured |
| `DecisionConstants.historical_response_base` | -25% | 0.3750 | 2.00% | 10 | measured |
| `DecisionConstants.historical_response_base` | +25% | 0.6250 | 1.40% | 7 | measured |
| `DecisionConstants.historical_response_clicked` | -25% | 0.2250 | 0.00% | 0 | measured |
| `DecisionConstants.historical_response_clicked` | +25% | 0.3750 | 0.00% | 0 | measured |
| `DecisionConstants.historical_response_renewed` | -25% | 0.2250 | 0.60% | 3 | measured |
| `DecisionConstants.historical_response_renewed` | +25% | 0.3750 | 0.20% | 1 | measured |
| `DecisionConstants.historical_response_ignored` | -25% | 0.0000 | 1.20% | 6 | measured |
| `DecisionConstants.historical_response_ignored` | +25% | 0.0000 | 1.20% | 6 | measured |
| `DecisionConstants.journey_fit_match` | -25% | 0.7500 | 0.00% | 0 | measured |
| `DecisionConstants.journey_fit_match` | +25% | 1.0000 | 0.00% | 0 | measured |
| `DecisionConstants.journey_fit_mismatch` | -25% | 0.2250 | 0.00% | 0 | measured |
| `DecisionConstants.journey_fit_mismatch` | +25% | 0.3750 | 0.00% | 0 | measured |
| `DecisionConstants.journey_fit_neutral` | -25% | 0.3750 | 0.60% | 3 | measured |
| `DecisionConstants.journey_fit_neutral` | +25% | 0.6250 | 0.60% | 3 | measured |
| `DecisionConstants.current_state_fit_neutral` | -25% | 0.3750 | 0.80% | 4 | measured |
| `DecisionConstants.current_state_fit_neutral` | +25% | 0.6250 | 0.80% | 4 | measured |
| `DecisionConstants.heuristic_support_threshold` | -25% | 0.4875 | 0.00% | 0 | measured |
| `DecisionConstants.heuristic_support_threshold` | +25% | 0.8125 | 0.00% | 0 | measured |
| `DecisionConstants.natural_progress_prior` | ±25% | – | nicht messbar | – | noch ohne Laufzeitpfad |
| `DecisionConstants.deadline_pressure_window_days` | ±25% | – | nicht messbar | – | noch ohne Laufzeitpfad |
| `FIT_SCORE_SPEC_V2.default.enabler_weights.switching_cost_signal` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.default.enabler_weights.switching_cost_signal` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.default.enabler_weights.friction_signal` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.default.enabler_weights.friction_signal` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.cognitive_ease.enabler_weights.friction_signal` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.cognitive_ease.enabler_weights.friction_signal` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.cognitive_ease.enabler_weights.attention_signal` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.cognitive_ease.enabler_weights.attention_signal` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.simplification.enabler_weights.friction_signal` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.simplification.enabler_weights.friction_signal` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.simplification.enabler_weights.option_count` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.simplification.enabler_weights.option_count` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.social_proof.enabler_weights.peer_norm_signal` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.social_proof.enabler_weights.peer_norm_signal` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.social_proof.dampener_weights.resistance_signal` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.social_proof.dampener_weights.resistance_signal` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.gain_frame.enabler_weights.positive_outcome_salience` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.gain_frame.enabler_weights.positive_outcome_salience` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.gain_frame.dampener_weights.fatigue_signal` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.gain_frame.dampener_weights.fatigue_signal` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.loss_frame.enabler_weights.deadline_pressure` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.loss_frame.enabler_weights.deadline_pressure` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.loss_frame.enabler_weights.loss_salience` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.loss_frame.enabler_weights.loss_salience` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.loss_frame.dampener_weights.fatigue_signal` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.loss_frame.dampener_weights.fatigue_signal` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.commitment.enabler_weights.activation_gap` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.commitment.enabler_weights.activation_gap` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.commitment.enabler_weights.intention_signal` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.commitment.enabler_weights.intention_signal` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.commitment.dampener_weights.friction_signal` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.commitment.dampener_weights.friction_signal` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.reciprocity.enabler_weights.unconditional_benefit_given` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.reciprocity.enabler_weights.unconditional_benefit_given` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.reciprocity.enabler_weights.trust_gap_signal` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.reciprocity.enabler_weights.trust_gap_signal` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.reciprocity.dampener_weights.resistance_signal` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.reciprocity.dampener_weights.resistance_signal` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.timely_reminder.enabler_weights.deadline_pressure` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.timely_reminder.enabler_weights.deadline_pressure` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.timely_reminder.dampener_weights.fatigue_signal` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.timely_reminder.dampener_weights.fatigue_signal` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.timely_reminder.dampener_weights.recent_exposure_norm` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.timely_reminder.dampener_weights.recent_exposure_norm` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.goal_setting.enabler_weights.activation_gap` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.goal_setting.enabler_weights.activation_gap` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.goal_setting.dampener_weights.fatigue_signal` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.goal_setting.dampener_weights.fatigue_signal` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.progress_feedback.enabler_weights.progress_made` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.progress_feedback.enabler_weights.progress_made` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.progress_feedback.dampener_weights.resistance_signal` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.progress_feedback.dampener_weights.resistance_signal` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.just_in_time_intervention.enabler_weights.deadline_pressure` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.just_in_time_intervention.enabler_weights.deadline_pressure` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.just_in_time_intervention.dampener_weights.fatigue_signal` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.just_in_time_intervention.dampener_weights.fatigue_signal` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.transparency_explanation.enabler_weights.trust_gap_signal` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.transparency_explanation.enabler_weights.trust_gap_signal` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.transparency_explanation.enabler_weights.uncertainty_signal` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.transparency_explanation.enabler_weights.uncertainty_signal` | +25% | 1.0000 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.progress_oriented_default.enabler_weights.progress_made` | -25% | 0.7500 | 0.00% | 0 | measured |
| `FIT_SCORE_SPEC_V2.progress_oriented_default.enabler_weights.progress_made` | +25% | 1.0000 | 0.00% | 0 | measured |

Flip-Zeilen mit Reward-Differenz > 2 × Margin (0.10): 0

Keine.

## Größte Flips

- `DecisionWeights.risk_penalty` +25%, 42:u102: progress_feedback → no_action, |Δreward|=0.0878
- `DecisionWeights.risk_penalty` -25%, 42:u248: no_action → transparency_explanation, |Δreward|=0.0836
- `DecisionWeights.risk_penalty` +25%, 42:u070: transparency_explanation → no_action, |Δreward|=0.0830
- `DecisionWeights.risk_penalty` +25%, 42:u322: transparency_explanation → no_action, |Δreward|=0.0821
- `DecisionConstants.historical_response_base` -25%, 42:u322: transparency_explanation → no_action, |Δreward|=0.0821
- `DecisionWeights.risk_penalty` -25%, 41:u090: no_action → goal_setting, |Δreward|=0.0810
- `DecisionWeights.risk_penalty` +25%, 42:u250: gain_frame → no_action, |Δreward|=0.0779
- `DecisionConstants.historical_response_base` -25%, 42:u250: gain_frame → no_action, |Δreward|=0.0779
- `DecisionConstants.historical_response_base` +25%, 42:u248: no_action → transparency_explanation, |Δreward|=0.0772
- `DecisionWeights.risk_penalty` +25%, 42:u280: gain_frame → no_action, |Δreward|=0.0771
- `DecisionConstants.historical_response_base` -25%, 42:u280: gain_frame → no_action, |Δreward|=0.0771
- `DecisionWeights.risk_penalty` -25%, 42:u008: no_action → goal_setting, |Δreward|=0.0758
- `DecisionWeights.risk_penalty` +25%, 41:u068: cognitive_ease → no_action, |Δreward|=0.0753
- `DecisionConstants.historical_response_base` -25%, 41:u068: cognitive_ease → no_action, |Δreward|=0.0753
- `DecisionConstants.historical_response_base` +25%, 42:u008: no_action → goal_setting, |Δreward|=0.0746
- `DecisionConstants.historical_response_base` +25%, 41:u090: no_action → goal_setting, |Δreward|=0.0744
- `DecisionWeights.risk_penalty` +25%, 42:u294: cognitive_ease → no_action, |Δreward|=0.0725
- `DecisionConstants.historical_response_base` -25%, 42:u294: cognitive_ease → no_action, |Δreward|=0.0725
- `DecisionWeights.risk_penalty` +25%, 42:u370: transparency_explanation → no_action, |Δreward|=0.0720
- `DecisionConstants.historical_response_base` -25%, 42:u370: transparency_explanation → no_action, |Δreward|=0.0720
- `DecisionConstants.historical_response_ignored` -25%, 42:u248: no_action → transparency_explanation, |Δreward|=0.0709
- `DecisionConstants.historical_response_ignored` +25%, 42:u248: no_action → transparency_explanation, |Δreward|=0.0709
- `ActionFitWeights.mechanism_barrier` -25%, 41:u090: no_action → goal_setting, |Δreward|=0.0699
- `ActionFitWeights.mechanism_barrier` +25%, 41:u038: goal_setting → no_action, |Δreward|=0.0695
- `ActionFitWeights.historical_response` -25%, 41:u038: goal_setting → no_action, |Δreward|=0.0695
