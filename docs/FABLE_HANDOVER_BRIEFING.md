# Fable Handover Briefing: Nudge Engine → Recommender/Framing Architecture

## Why this document exists

This is the entry document for the Fable conception-and-review session
described in [`RECOMMENDER_ARCHITECTURE_CONCEPT.md`](./RECOMMENDER_ARCHITECTURE_CONCEPT.md)
(Arbeitspaket 2). Fable's job per that document's own model-governance
table is to:

1. sharpen requirements, define acceptance criteria, decide build order;
2. decide how the Gorse pre-filter layer and the existing Nudge/Framing
   Engine should interoperate;
3. review the existing code and its behavioral-economics formulas against
   the cited studies.

This briefing gives Fable the ground truth it needs to do that *without*
having to rediscover the codebase from scratch, and without re-deciding
things a prior pass (by Claude, in this repo, this session) already
checked mechanically. It does not pre-empt Fable's job -- it hands over
facts, not conclusions, except where explicitly marked as "already
verified."

## Repository / folder situation (read this first)

Two local folders currently hold near-identical copies of this codebase:

- `Nudge Engine/Nudge Engine/` -- git remote `nudge-engine`, branch
  `codex/individual-nudge-agentic-core`. This is the canonical
  development folder; everything below was built and tested here.
- `Behavioral Recommender Engine/` -- git remote
  `behavioral-recommender-engine`, branch `main`. Kept in byte-identical
  `src/`/`tests/` sync with the folder above as of this session, and is
  the folder actually connected in GitHub Desktop for pushing.

Give Fable the first one if it needs to read code directly -- it has the
full V2 layer and the newest changes; both are equivalent in content as
of this handover.

## What the system currently is (ground truth, verified by running it)

### Runtime pipeline (implemented, 281 tests passing)

```text
customer_rows
  -> leonidas_security_review()          src/security.py
  -> pseudonymize_customer_rows()        src/pii_vault.py
  -> evaluate_activation_data_contract() src/data_contracts.py
  -> build_mece_hypotheses()             src/evidence.py
  -> evaluate_claim_permission()         src/claim_permissions.py
  -> ab_mean_difference_ci()             src/simulation.py   (only if treatment/control + numeric outcome present)
  -> build_experiment_design()           src/experiment_design.py  (only if evidence insufficient)
  -> policy_decision_for_person()        src/reward.py        (per row, capped -- see "Known blocker" below)
  -> evaluate_result_quality()           src/result_quality.py
  -> build_decision_report()             src/reporting.py
  -> build_audit_lineage()               src/audit_lineage.py
```
Entry point: `src/analysis_service.py::run_analysis()`.

### V2 layer (implemented and tested in isolation; not yet wired into the pipeline above)

`src/domain_v2.py` (versioned `BehavioralCase`), `src/schemas_v2.py`,
`src/input_adapters.py`, `src/case_builder.py`, `src/behavioral_math.py`
(temporal decay, pattern-support scoring), `src/behavioral_state.py`
(current-state/tendency derivation), `src/pattern_detection.py`,
`src/customer_models.py` (governed, DOI-sourced psychological model
registry), `src/agents_v2/`. Product-level target spec:
[`PRODUCT_VISION_V2.md`](./PRODUCT_VISION_V2.md). Mathematical target spec:
[`MATHEMATICAL_DECISION_MODEL_V2.md`](./MATHEMATICAL_DECISION_MODEL_V2.md).

### The decision model actually in production (`src/reward.py`)

Rewritten this session to implement the V2 math-model contract
(`action_fit` / `risk` / `effect_evidence` kept separate; `no_action`
always scored; `cold_start_score` vs `evidence_score` ranking modes
explicit in every result) instead of the prior version, which invented a
per-method effect size via a hard-coded uplift table -- exactly the
"treating correlation as intervention effect" shortcut the math-model doc
prohibits. `src/behavioral_methods.py::behavioral_fit_score()` supplies
the `mechanism_barrier_fit` component via a structured
`FIT_SCORE_COEFFICIENTS` table (one weight per context signal per
method).

## Formula and scientific-grounding audit (already done -- read before re-deriving)

Full inventory, file-by-file, math-correctness and citation findings:
[`FORMULA_AUDIT_FABLE_BRIEFING.md`](./FORMULA_AUDIT_FABLE_BRIEFING.md)
(now at revision 3). Headline facts so Fable doesn't have to re-grep the
codebase for them:

- **Every** behavioral method (`behavioral_methods.py`) and **every**
  active cognitive heuristic (`behavioral_heuristics.py`, 24 entries) now
  carries a `mechanism_citations` field pointing to a real primary source
  (e.g. loss aversion -> Kahneman & Tversky 1979/1992; reciprocity ->
  Gouldner 1960; default effect -> Johnson & Goldstein 2003). These were
  compiled from the preparer's own knowledge, deliberately without
  fabricated DOI strings, and are **not yet independently verified against
  the original papers** -- that verification is explicitly part of what
  this Fable session should do. One heuristic, `normalcy_bias`, is
  self-flagged `citation_confidence = "low_confidence_needs_verification"`
  because no crisp landmark paper could be found for it the way there was
  for the other 23.
- Citing the *mechanism* is a different, weaker claim than validating the
  *numeric weight*. No study determines that, say, `simplification`
  should weight `friction_signal` at 0.75 and `resistance_signal` at
  0.10. Every such weight in the codebase is disclosed as
  `*_calibration_status = "expert_prior_not_validated"` in its output.
  **This is the open question Fable's formula review should focus on**:
  not "is loss aversion real" (it is, and is now cited), but "is this
  specific linear combination a defensible translation of that effect, or
  does it need to change."
- One concrete statistical finding: `src/simulation.py::ab_mean_difference_ci`
  uses a normal/z critical value instead of a t-distribution with
  Welch-Satterthwaite degrees of freedom. Fine for large samples, produces
  a falsely narrow CI for small pilot-scale samples. Worth Fable's
  attention given this project explicitly expects to run on small
  customer datasets early on.
- `src/formulas.py` declares CATE/DR-OPE/CUPED formula *metadata* (used
  only as a governance checklist by `src/orchestrator.py`) -- nothing in
  the codebase actually computes these. Don't review them as if they were
  implemented math; they're a future-work placeholder.
- A governed, synthetic-data-only scaffold for eventually calibrating the
  expert-prior weights against real logged outcomes now exists
  (`src/outcome_store.py`, `src/offline_learning.py`), implementing the
  seven-step "Offline Learning" contract from
  `MATHEMATICAL_DECISION_MODEL_V2.md` section 12. It is proven not to
  silently touch any live weight (see that file's test suite). This is
  infrastructure for *after* a real pilot runs, not something that
  changes today's numbers.

## The Gorse integration point (concrete, not hypothetical)

[`RECOMMENDER_ARCHITECTURE_CONCEPT.md`](./RECOMMENDER_ARCHITECTURE_CONCEPT.md)
proposes Gorse as a "who" pre-filter in front of the existing "how"
Framing Engine. The actual code already has a seam for exactly this, with
one real gap Fable's architecture decision should resolve:

- `src/reward.py::rank_actions_for_person(person, actions=None)` and
  `policy_decision_for_person(person, actions=None)` already accept a
  restricted candidate-action list instead of scoring against the full
  `POLICY_ACTION_SET`. This is precisely where a Gorse-filtered candidate
  set would plug in.
- `src/analysis_service.py::_policy_decisions()` already threads an
  `actions` override through from `run_analysis()`'s `config` dict
  (`config.get("actions")`) -- **but it is currently one global list
  applied to every row in the run**, not a per-customer candidate set.
  Wiring Gorse in for real means this needs to become per-row (e.g. each
  customer row carries its own pre-filtered candidate list, and
  `_policy_decisions()` passes `row.get("gorse_candidates") or
  config.get("actions")` instead of one shared list). Small change,
  but Fable should decide the exact contract (field name, who populates
  it, what happens when Gorse returns zero candidates for someone).
- **Known blocker, unrelated to Gorse but relevant to the 100k-customer
  goal**: `src/analysis_service.py` hard-caps policy processing at
  `MAX_POLICY_ROWS = 25` rows per `run_analysis()` call (used in both
  `_policy_decisions()` and `_segment_rows()`). This needs to become a
  real batch/queue mechanism before Gorse can hand this engine
  thousands of pre-filtered candidate sets per run. This is a plain
  engineering scaling question, not a modeling one -- flagging it so it
  doesn't get missed amid the behavioral-math discussion.
- PII boundary: Gorse needs user-item interaction data to train on. It
  must only ever see `subject_id` (post-`pii_vault.py` pseudonymization),
  the same boundary every other component in this codebase already
  respects. Worth an explicit line in whatever contract Fable defines for
  the Gorse <-> Framing Engine interface.

## What Fable is being asked to decide (not already decided here)

Per `RECOMMENDER_ARCHITECTURE_CONCEPT.md`'s own Arbeitspakete and "Offene
Fragen" sections, plus gaps this handover surfaced:

1. Sharpen requirements and acceptance criteria for the combined
   Gorse + Framing Engine system; decide build order.
2. Decide the exact Gorse <-> Framing Engine data contract (candidate-list
   field name/shape, per-row vs per-run, empty-candidate-set behavior).
3. Review `behavioral_methods.py` and `behavioral_heuristics.py`'s cited
   studies for accuracy, and form a view on whether the linear-weight
   translations of those studies are defensible as-is or need rework
   (see "Formula and scientific-grounding audit" above).
4. Whether `src/simulation.py`'s z-vs-t confidence-interval choice needs
   fixing before any pilot with realistic (small) sample sizes.
5. Whether "Framing Engine" is in fact the right rename, and what that
   implies for `PRODUCT_VISION_V2.md`'s existing terminology.
6. From `RECOMMENDER_ARCHITECTURE_CONCEPT.md`'s open questions: expected
   per-customer data/token volume (cost estimation), current state of
   customer-data/coupon-catalog structuring, and whether content framing
   should actually vary per person in the first release or whether v1
   scope is targeting-only.

## Where everything lives

- Product/architecture spec: `docs/PRODUCT_VISION_V2.md`, `docs/ARCHITECTURE.md`
- Math model target contract: `docs/MATHEMATICAL_DECISION_MODEL_V2.md`
- Formula audit (this session): `docs/FORMULA_AUDIT_FABLE_BRIEFING.md`
- Recommender/Gorse concept (this session, Johannes's own doc):
  `docs/RECOMMENDER_ARCHITECTURE_CONCEPT.md`
- Current implementation status: `docs/PROJECT_STATUS.md`, `docs/V2_BASELINE.md`
- Core decision logic: `src/reward.py`, `src/behavioral_methods.py`,
  `src/behavioral_heuristics.py`
- Gorse integration seam: `src/reward.py::rank_actions_for_person`,
  `src/analysis_service.py::_policy_decisions`
- Calibration scaffold (future work, not live): `src/outcome_store.py`,
  `src/offline_learning.py`
