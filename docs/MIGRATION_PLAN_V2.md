# Migration Plan V2

## Goal

Evolve the deterministic V1 prototype into a governed hybrid Nudge Engine for
individual behavioral decisions without deleting working safety controls or
rewriting the repository as one unreviewable change.

## Migration Strategy

- Work on `codex/individual-nudge-agentic-core`.
- Preserve current V1 APIs and `run_analysis()` while V2 is built.
- Add versioned V2 schemas and services beside V1.
- Reuse deterministic security, privacy, evidence, experiment, approval,
  reporting and audit components where their contracts remain valid.
- Put model providers behind an interface and keep external calls disabled by
  default.
- Move one tested capability at a time behind a V2 orchestration entry point.
- Keep every phase independently reversible.

## Delivery Loop

Every work package follows the same loop:

1. Strong-model architecture or mathematical contract.
2. Explicit Definition of Done and tests before implementation.
3. Small-model or deterministic implementation for the narrow task.
4. Implementer self-check.
5. Automated unit, integration, security and regression tests.
6. Independent Critic and relevant expert review.
7. Orchestrator reflection: known, uncertain, missing and decision.
8. `approve`, `revise`, `reject` or `hold`.
9. Maximum two revision cycles, then strong-model/human escalation.
10. Git checkpoint only after acceptance.

No phase is accepted because an agent says it is done. Acceptance requires
observable artifacts and passing criteria.

## Phase 0: Baseline And Contracts

Artifacts:

- `V2_BASELINE.md`
- `PRODUCT_VISION_V2.md`
- `BEHAVIORAL_CASE_SPEC.md`
- `AGENT_AUTHORITY_V2.md`
- `MATHEMATICAL_DECISION_MODEL_V2.md`
- this migration plan

Definition of Done:

- current and target capabilities are not conflated;
- individual decision unit and human authority are explicit;
- all target domain objects are defined;
- agent and deterministic authority boundaries are explicit;
- mathematical unknowns and calibration needs are visible;
- full V1 regression baseline remains green.

## Phase 1: Versioned Domain Objects

Proposed modules:

- `src/domain_v2.py`
- `src/schemas_v2.py`

Work:

- implement validated schemas for `BehavioralCase`, observations, patterns,
  states, hypotheses, strategy candidates, content variants and decisions;
- enforce PII exclusion, subject isolation and claim types;
- add schema-version migration helpers.

Definition of Done:

- invalid states fail closed;
- cross-subject references fail validation;
- V1 payloads still work;
- round-trip serialization is deterministic;
- tests cover deletion/expiry and audit references.

## Phase 2: Input Adapters And Case Builder

Status: implemented on the V2 branch and covered by regression tests. It is not
yet connected to the V1 API or analysis runtime.

Proposed modules:

- `src/input_adapters.py`
- `src/case_builder.py`

Work:

- normalize CSV, Excel, JSON, text and API observations;
- link evidence by pseudonymous `subject_id`;
- preserve time, source, provenance and pre/post-treatment status;
- create clarification questions for missing target, time, identity or journey
  information;
- keep raw text local and minimize model evidence packs.

Definition of Done:

- multiple sources for one person form one isolated case;
- multiple people form separate cases;
- malformed timestamps, identity conflicts and unsafe fields fail safely;
- summarized observations and raw events use one normalized contract.

## Phase 3: Deterministic Pattern And State Mathematics

Status: the mathematical primitives and first strict repeated-abandonment path
are implemented and tested. Additional pattern classes and empirical
calibration remain open.

Proposed modules:

- `src/pattern_detection.py`
- `src/behavioral_state.py`
- `src/behavioral_math.py`

Work:

- implement temporal weighting, frequency, intensity, consistency, source
  diversity and contradiction penalties;
- separate state and tendency time scales;
- expose all score components;
- enforce the 10 percent trait-proxy cap.

Definition of Done:

- golden synthetic timelines produce expected patterns;
- old state evidence is retained but downweighted;
- contradictory evidence lowers support;
- no score is described as probability without calibration;
- property and boundary tests pass.

## Phase 4: Customer-Model Research Gate

Status: implemented as a governed research registry and documented decision
gate. No personality or lifestyle model has been activated for automatic
individual inference. Local predictive validation remains open.

Work:

- review candidate models for scientific validity, observable measurement,
  licensing, cross-cultural suitability and business relevance;
- distinguish validated instruments from behavioral proxies;
- decide whether any typology adds value beyond transparent tendencies.

Definition of Done:

- every included model has a source record and allowed-use definition;
- unvalidated or proprietary labels are not activated;
- proxy visibility and ranking contribution are explicit;
- a governance review approves any active model.

This phase requires dedicated scientific research and must not be replaced by
implementing a convenient typology from memory.

Implemented artifacts:

- `docs/CUSTOMER_MODEL_RESEARCH_GATE.md`
- `src/customer_models.py`
- `tests/test_customer_models_v2.py`

## Phase 5: Behavioral Evidence Analyst

Proposed modules:

- `src/model_provider.py`
- `src/agents_v2/evidence_analyst.py`
- `src/evidence_pack_v2.py`

Work:

- add a provider-neutral structured model interface;
- create minimal, PII-redacted evidence packs;
- infer COM-B barriers, motivations, hypotheses and alternatives;
- enforce citation, claim-type and uncertainty schemas;
- add deterministic post-validation.

Definition of Done:

- offline fake provider and real-provider adapter share the same contract;
- external calls remain disabled by default;
- unsupported interpretations are downgraded or rejected;
- hidden beliefs never appear as observed facts;
- German and English synthetic cases pass golden reviews.

## Phase 6: Nudge And Frame Registry

Proposed modules:

- extend `src/behavioral_methods.py`;
- add `src/nudge_registry_v2.py`.

Work:

- reconcile every currently registered intervention;
- define method, primary mechanism, compatible barriers, frames, channels,
  risk, evidence requirements, exclusions and review triggers;
- include gain, loss, progress and autonomy frame decisions;
- retain `no_action` as a first-class strategy.

Definition of Done:

- no orphan method exists outside risk and governance coverage;
- prohibited methods cannot become candidates;
- social proof requires a valid reference group;
- loss framing requires human review;
- one primary mechanism is testable per candidate.

## Phase 7: Strategy Ranking

Proposed modules:

- `src/strategy_scoring.py`
- `src/effect_models.py`

Work:

- implement hard eligibility;
- calculate separate action fit, effect evidence, risk and uncertainty;
- compare candidates with `no_action`;
- support unknown effects honestly;
- add hooks for later CATE models without fabricating them at cold start.

Definition of Done:

- score breakdown is reproducible;
- proxy cap is enforced;
- no high fit can bypass a hard gate;
- effect evidence is null/unknown without suitable data;
- sensitivity tests identify unstable rankings.

## Phase 8: Dynamic Orchestrator

Proposed module:

- `src/orchestrator_v2.py`

Work:

- route agents and subreviews based on the case;
- require Critic and Governance every time;
- use two revision loops;
- escalate difficult conflicts to the strong tier;
- persist only audit-friendly summaries;
- stop on unresolved conflict or hard gate.

Definition of Done:

- routing is dynamic but bounded;
- every route has a reason code;
- repeated failure cannot loop indefinitely;
- agent output cannot mutate evidence or gates;
- unresolved Critic/Governance conflict produces `hold`.

## Phase 9: Content Agent

Proposed module:

- `src/agents_v2/content_agent.py`

Work:

- generate three distinct variants for approved candidates;
- support German, English and all required channels;
- require `BrandProfile` rather than use one global voice;
- validate claims, channel limits and prohibited language.

Definition of Done:

- variants sound channel-appropriate and preserve truthful facts;
- each has one primary mechanism and versioned inputs;
- missing brand constraints trigger questions;
- deterministic checks catch unsupported urgency, scarcity and social proof.

## Phase 10: Behavioral Decision Reviewer

Proposed module:

- `src/agents_v2/decision_reviewer.py`

Work:

- independently compare variants and all mandatory reviews;
- select one experiment candidate or return `revise`, `hold` or `reject`;
- create rationale, counterevidence and human-review requirement.

Definition of Done:

- Reviewer cannot select its own newly written content;
- ranking and evidence are independently validated;
- no variant is called a proven winner;
- selection is reproducible with fixed model/settings and evidence pack;
- all high-risk candidates require human approval.

## Phase 11: Offline Outcome Learning

Proposed modules:

- `src/outcome_store.py`
- `src/offline_learning.py`

Work:

- store pseudonymous exposures, assignments, outcomes and versions;
- calculate aggregate and heterogeneous effects only when design permits;
- validate overlap, uncertainty, drift and calibration;
- propose, never silently apply, parameter updates.

Definition of Done:

- experiment assignment and outcome lineage are complete;
- deletion irreversibly removes identity linkage;
- update proposals require Statistical, Governance and human approval;
- rollback to prior parameter versions is tested.

## Phase 12: API And Dashboard V2

Work:

- expose versioned case analysis while preserving V1;
- display recommendation status, evidence, uncertainty, alternatives, content
  variants, Reviewer decision and experiment design;
- keep identity hidden;
- allow report explanation and creation of a new governed run through chat;
- never let chat silently mutate an approved decision.

Definition of Done:

- hypothesis cannot be confused with measured effect;
- blockers appear before recommendations;
- batch runs preserve per-person isolation;
- outreach stays unavailable without governed approval and vault resolution;
- accessibility and responsive UI tests pass.

## Phase 13: End-To-End Acceptance

Required golden cases include:

- repeated abandonment at journey step 3;
- ten tickets supporting gain over loss only as a test hypothesis;
- `no_action` winning because of risk or insufficient evidence;
- active-to-inactive behavioral change;
- contradictory tickets and product telemetry;
- two people in one batch with no cross-case leakage;
- social proof without a valid reference group;
- high fatigue with pressure-based content;
- insufficient target definition requiring clarification;
- an experimental result with valid 95 percent CI;
- an invalid causal claim blocked despite high agent confidence.

Final Definition of Done:

- all legacy and V2 tests pass;
- code review finds no critical defect;
- mathematics has independent review and sensitivity tests;
- security and PII checks pass;
- all five model-backed roles use bounded schemas and authority;
- every deterministic gate is enforced in the live path;
- documentation matches runtime behavior;
- remaining pilot and production blockers are explicit;
- the operator can complete a synthetic end-to-end run without hidden manual
  fixes.

## Rollback And Checkpoints

- Keep V1 entry points until V2 acceptance.
- Tag or commit each accepted phase separately.
- Never migrate stored records without a versioned converter and backup.
- A failed phase can be disabled by configuration without weakening V1 gates.
- No automatic push is performed without an accepted diff and passing tests.
