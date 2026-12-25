# Behavioral Case Specification

Schema family: `behavioral_case.v1`

## Purpose

`BehavioralCase` is the central V2 domain object. It binds evidence, hypotheses,
strategy and review to one pseudonymous person and one confirmed target
behavior without exposing direct identity.

This document is a logical contract. It is not yet an implemented Python schema.

## BehavioralCase

Required fields:

- `case_id`: unique immutable case identifier.
- `subject_id`: pseudonymous individual identifier.
- `profile_label`: non-identifying UI label such as `Profile P-4711`.
- `target_behavior`: confirmed measurable target.
- `target_behavior_status`: `confirmed | suggested | clarification_required`.
- `analysis_window`: explicit start, end and timezone.
- `locale`: at least `de` or `en`.
- `channel_options`: allowed communication channels.
- `brand_profile_ref`: reference to a governed brand configuration.
- `consent_state`: purpose-specific consent and provenance.
- `data_provenance`: sources, trust status and ingestion time.
- `observations`: normalized source evidence.
- `patterns`: calculated behavioral patterns.
- `states`: current, time-sensitive states.
- `tendencies`: slower-changing behavioral tendencies.
- `hypotheses`: primary and alternative explanations.
- `strategy_candidates`: ranked actions including `no_action`.
- `content_variants`: generated only after strategy eligibility.
- `variant_decision`: Reviewer output.
- `decision_state`: governed case status.
- `lineage`: versions, timestamps and audit references.

Direct PII is forbidden in this object.

Allowed V2 decision states are:

- `not_started`
- `data_required`
- `security_blocked`
- `privacy_hold`
- `data_invalid`
- `hypothesis_only`
- `strategy_candidate`
- `experiment_required`
- `human_review_required`
- `approved_for_test`
- `rejected`

`approved_for_test` means that a human may authorize a controlled experiment.
It never means that an intervention effect has already been proven.

## BehavioralObservation

An observation represents evidence, not an explanation.

Required fields:

- `observation_id`
- `subject_id`
- `source_id`
- `source_type`
- `observed_at`
- `ingested_at`
- `event_type`
- `value`
- `unit` when applicable
- `journey_step` when applicable
- `content_excerpt_ref` rather than unnecessary raw text
- `source_confidence`
- `validation_status`
- `evidence_level`
- `provenance_hash`
- `pre_or_post_treatment`: `pre | treatment | post | unknown`

Observations from blocked sources do not enter reasoning. Post-treatment data
cannot silently become a pre-treatment feature.

## BehavioralPattern

A pattern aggregates observations without claiming a psychological cause.

Required fields:

- `pattern_id`
- `subject_id`
- `pattern_type`
- `statement`
- `supporting_observation_ids`
- `contradicting_observation_ids`
- `window_start`
- `window_end`
- `frequency`
- `intensity`: may be `null` when no explicit intensity evidence exists
- `recency`
- `consistency`
- `source_diversity`
- `support_score`
- `claim_type`: normally `data_inferred`
- `evidence_status`
- `alternative_data_explanations`
- `score_components`
- `model_version`
- `calibration_status`

Initial pattern classes include:

- repeated abandonment;
- non-use or declining use;
- delay or procrastination;
- repeated support friction;
- response or non-response to prior communication;
- temporal change from active to inactive or the reverse;
- choice overload or navigation friction signals;
- resistance or fatigue signals;
- stable channel or timing preference;
- contradictory behavior across contexts.

## BehavioralState

A state is current and expected to change faster than a tendency.

Required fields:

- `state_id`
- `subject_id`
- `state_type`
- `level`
- `supported_by`
- `contradicted_by`
- `as_of`
- `decay_policy`
- `current_weight`
- `claim_type`: `data_inferred | behavioral_hypothesis`
- `uncertainty`
- `score_components`
- `model_version`
- `calibration_status`

Candidate states include friction, fatigue, resistance, low attention,
uncertainty, overload, low perceived relevance, low urgency and recent negative
experience. Multiple states may coexist.

States are not deleted merely because they age. Their current decision weight
decays while their historical evidence remains auditable.

## BehavioralTendency

A tendency is a repeated cross-time or cross-context pattern. It must use a
slower decay policy than a state.

Examples include pressure intolerance, preference for autonomy-supportive
language, stable delay behavior or consistent response to progress feedback.

Required identity fields are `tendency_id` and `subject_id`.

Trait or lifestyle proxies are a special, tightly constrained tendency:

- they are never presented as diagnosis;
- they retain their source and uncertainty;
- they may contribute no more than 10 percent to strategy ranking;
- they cannot override recent direct behavior;
- they cannot alone approve a nudge;
- labels such as OCEAN are not used as measured scores unless a validated
  instrument was actually administered.

## BehavioralHypothesis

Required fields:

- `hypothesis_id`
- `subject_id`
- `statement`
- `category`
- `mece_group`
- `claim_type`
- `status`
- `supporting_evidence`
- `counterevidence`
- `alternative_hypothesis_ids`
- `required_data`
- `test_method`
- `falsification_condition`
- `decision_impact`
- `confidence_basis`

Allowed statuses:

- `testable`
- `not_testable_yet`
- `supported_descriptively`
- `supported_correlationally`
- `contradicted`
- `blocked`
- `validated_experimentally`

A main hypothesis should normally have at least one meaningful alternative.
This is a quality expectation, not a mechanical requirement when no plausible
alternative exists.

## Claim Types

Every material statement uses one of:

- `observed`: directly present in admissible evidence.
- `data_inferred`: calculated from observations without causal interpretation.
- `behavioral_hypothesis`: plausible mechanism or barrier requiring testing.
- `unknown`: evidence is insufficient.
- `contradicted`: material evidence conflicts with the statement.
- `blocked`: the statement must not be used for a decision.

No agent may convert `behavioral_hypothesis` into `observed` by wording alone.

## StrategyCandidate

Required fields:

- `candidate_id`
- `subject_id`
- `method_id`
- `frame_id`
- `target_behavior`
- `primary_mechanism`
- `eligible`
- `eligibility_reasons`
- `action_fit`
- `effect_evidence`
- `uncertainty`
- `risk_tier`
- `governance_status`
- `consent_status`
- `trait_proxy_contribution`
- `no_action_comparison`
- `score_breakdown`
- `experiment_requirement`

`no_action` is always generated as a candidate. Unknown effect evidence is
represented as unknown, not as a zero effect.

## ContentVariant

Required fields:

- `variant_id`
- `subject_id`
- `candidate_id`
- `language`
- `channel`
- `brand_profile_version`
- `copy`
- `mechanism_label`
- `frame_label`
- `claim_permissions_used`
- `prohibited_language_check`
- `content_risk_flags`
- `generation_model_version`

Content variants may differ in strategy or framing, but each variant must have
one primary mechanism that can be tested and reviewed.

## VariantDecision

Required fields:

- `selected_variant_id` or `null`
- `ranked_variant_ids`
- `decision`: `approve_for_test | revise | hold | reject`
- `rationale`
- `evidence_used`
- `counterevidence_considered`
- `critic_status`
- `governance_status`
- `human_review_required`
- `experiment_design_ref`
- `unresolved_conflicts`
- `review_model_version`

The Reviewer selects a test candidate, not a proven winner.

## Analysis Readiness

Cases progress through explicit readiness levels:

- `not_analyzable`: identity, target, time or minimum evidence is missing.
- `descriptive_ready`: observations and patterns can be reported.
- `hypothesis_ready`: mechanisms and alternatives may be proposed.
- `strategy_ready`: candidates may be ranked under uncertainty.
- `experiment_required`: a candidate exists but its effect is not established.
- `effect_supported`: suitable causal evidence supports a scoped effect claim.

The engine must return clarification questions when the next readiness level is
blocked by information the operator can provide.

## Isolation And Lineage Invariants

- Every child object carries or resolves to the same `case_id` and `subject_id`.
- Cross-subject evidence is forbidden except through explicit aggregate priors.
- Aggregate priors never expose another individual's data.
- Every derived object links to source evidence and component versions.
- Raw identity is resolved only through the protected vault and is absent from
  ordinary model context and reports.
- Deletion or expiry makes the identity non-resolvable and prevents outreach.
