# Formula & Model Audit — Briefing for Fable

## Update log

- **2026-10-11, revision 4:** Phase 2 introduces `FIT_SCORE_SPEC_V2` with
  individually addressable enabler and dampener weights, the v3 decision
  model, explicit calibration acknowledgement, and the Welch-t interval.
  The complete ±25 % parameter check on 500 synthetic cases is recorded in
  [`SENSITIVITY_REPORT_decision_model_v3.md`](./SENSITIVITY_REPORT_decision_model_v3.md).
  Its highest measured Top-1 flip rate is 2.6 %, and no flip exceeds twice
  the 0.05 no-action margin in selected-reward difference. This is a
  synthetic stability check, not empirical calibration. The natural-progress
  prior and deadline-pressure window have no runtime path in Phase 2 and are
  marked unmeasurable until their later phases.

- **2026-10-09, revision 2:** `src/behavioral_methods.py` was upgraded after
  this audit's first pass. Every method in `BEHAVIORAL_METHOD_REGISTRY` now
  carries a `mechanism_citations` field pointing to a specific, real primary
  source for its named psychological mechanism (see Section 2.6, now
  revised). This closes the "zero citations" gap flagged below for the
  *mechanism labels*. It does **not** close the gap for the *numeric
  coefficients* (`0.75 * friction + 0.10 * resistance`, etc.) — those
  remain hand-picked expert priors; no study determines those specific
  weights, and the code now says so explicitly via
  `fit_score_calibration_status = "expert_prior_not_validated"` on every
  evaluation. `src/reward.py`'s weights (Section 2.8) are unchanged and
  still the least-reviewed part of the codebase.

- **2026-10-09, revision 3:** Two further changes.

  1. `src/behavioral_heuristics.py` received the same citation treatment as
     `behavioral_methods.py` (Section 2.7, revised): all 24
     `ACTIVE_HEURISTICS` entries now carry `mechanism_citations`
     (Tversky & Kahneman, Kahneman/Knetsch/Thaler, Zajonc, Cialdini et al.,
     Laibson, and others). One entry, `normalcy_bias`, is explicitly
     flagged `citation_confidence = "low_confidence_needs_verification"`
     because I could not find a crisp, widely-cited landmark experimental
     paper for it the way I could for the other 23 -- its best-available
     source is disaster-psychology practitioner literature, not a
     Kahneman/Tversky-style primary study. Same rule as before: no
     fabricated DOIs, citations given as author/year/title/venue only.

  2. `src/behavioral_methods.py::behavioral_fit_score()` was refactored
     from inline Python expressions into a structured
     `FIT_SCORE_COEFFICIENTS` table (behavior-preserving, verified by a new
     grid-sampled regression test against the exact old formulas). This
     makes every method's per-signal weight individually addressable, which
     is the prerequisite for the new **governed calibration scaffold**:
     `src/outcome_store.py` (new, PII-safe local logging of (context,
     action, outcome) rows -- infrastructure that did not exist before;
     `audit_lineage.py` explicitly never stored row-level data) and
     `src/offline_learning.py` (new, implements the seven-step contract
     from Section 12/Offline Learning end to end: load -> validate ->
     estimate -> diagnose -> propose -> three-gate approval -> publish).

     This is a **scaffold, proven only against synthetic data**
     (`tests/test_offline_learning.py`), not a claim that any live weight
     is now empirically calibrated. The most important test in that file,
     `test_full_pipeline_never_touches_live_weights`, asserts
     `ActionFitWeights()`, `RiskWeights()`, `DecisionWeights()` and the
     full `BEHAVIORAL_METHOD_REGISTRY` are byte-identical before and after
     a complete pipeline run -- nothing in this module can silently change
     a production weight, satisfying the model contract's explicit
     requirement ("No production weight is silently changed by an agent").
     Publishing a calibration version requires three independent gates
     (statistical, governance, and a human `approval.evaluate_approval()`
     call under a new `"calibration_update"` scope); even a fully-approved
     publish only writes a JSON record to `vault/calibration/versions/` --
     moving it into production remains a separate, manual code edit.

## Purpose

This document is a fact-based inventory of every numerical formula actually
present in the Nudge Engine codebase, prepared so a stronger model (Fable)
can verify mathematical correctness and scientific grounding without first
having to re-discover the codebase from scratch. It distinguishes three
things that are easy to conflate:

1. Formulas that are **implemented and run** in the pipeline today.
2. Formulas that are **declared as a target contract** in
   [`MATHEMATICAL_DECISION_MODEL_V2.md`](./MATHEMATICAL_DECISION_MODEL_V2.md)
   but not yet implemented.
3. Formulas that exist only as **registry metadata** for a human/agent review
   workflow and are never computed.

Every weight, threshold and coefficient below is, unless explicitly marked
otherwise, an **expert prior chosen by the development team, not derived
from or fitted to a cited study**. That is the central open question this
audit exists to resolve: which of these numbers are defensible as
transparent heuristics, and which need either a citation, a calibration
dataset, or removal.

## Codebase location note

Two local folders currently diverge:

- `Nudge Engine/Nudge Engine/` (this folder, git remote `nudge-engine`,
  branch `codex/individual-nudge-agentic-core`) — contains the full V1
  runtime **and** the in-progress V2 layer (`domain_v2.py`,
  `behavioral_math.py`, `behavioral_state.py`, `customer_models.py`,
  `pattern_detection.py`, etc.).
- `Behavioral Recommender Engine/` (git remote `behavioral-recommender-engine`,
  branch `main`) — V1 runtime only. None of the V2 files in sections 3.1,
  3.2 and 3.4 below exist in that folder.

If Fable is to review the V2 mathematics, it needs this folder, not
`Behavioral Recommender Engine/`.

## 1. Actual runtime pipeline (ground truth)

```text
customer_rows
  -> leonidas_security_review()          src/security.py
  -> pseudonymize_customer_rows()        src/pii_vault.py
  -> evaluate_activation_data_contract() src/data_contracts.py
  -> build_mece_hypotheses()             src/evidence.py
  -> evaluate_claim_permission()         src/claim_permissions.py
  -> ab_mean_difference_ci()             src/simulation.py   (only if treatment/control + numeric outcome present)
  -> build_experiment_design()           src/experiment_design.py  (only if evidence insufficient)
  -> policy_decision_for_person()        src/reward.py        (per row, capped — see Section 4.2)
  -> evaluate_result_quality()           src/result_quality.py
  -> build_decision_report()             src/reporting.py
  -> build_audit_lineage()               src/audit_lineage.py
```
Source: `src/analysis_service.py::run_analysis()`.

The V2 layer (`domain_v2.py`, `behavioral_math.py`, `behavioral_state.py`,
`pattern_detection.py`, `case_builder.py`, `customer_models.py`) is tested
independently (`tests/test_*_v2.py`) but **not yet wired into
`run_analysis()`**. It is a parallel, validated-in-isolation track.

## 2. Formula inventory

Each entry: what it computes, where, a math-correctness read, and a
scientific-grounding read.

### 2.1 Temporal decay — `src/behavioral_math.py::temporal_decay()`

```
decay = 0.5 ** (age_days / half_life_days)
```

- **Math:** Correct, standard exponential half-life decay. Monotonic,
  bounded `(0, 1]`, well-defined for `age_days >= 0`, raises on invalid
  `half_life_days`.
- **Grounding:** The *functional form* (exponential forgetting) is
  well-established in cognitive psychology (Ebbinghaus forgetting curve
  tradition). The specific **half-life values** used downstream (14 days
  for friction state, 90 days for abandonment tendency —
  `src/behavioral_state.py:52,104`) are not sourced from any study; they
  are engineering priors. Explicitly labelled
  `calibration_status="expert_prior_not_validated"` throughout — the code
  is honest about this, which is good practice, but the numbers themselves
  are unverified.
- **Action for Fable:** Confirm the functional form is appropriate for
  behavioral-state decay (vs. e.g. power-law decay, which some forgetting
  literature argues fits better than exponential at long horizons), and
  flag that half-life constants need either a citation or a calibration
  dataset before pilot use.

### 2.2 Pattern support index — `src/behavioral_math.py::score_pattern()`

```
support(p) = clip01(
    Σ weight_i * component_i   over available components only, renormalized
    - contradiction_penalty * contradiction_ratio
)
components = {frequency, recency, consistency, intensity, source_diversity}
default weights = {0.25, 0.20, 0.20, 0.15, 0.20}; contradiction_penalty = 0.35
```

- **Math:** Correct and well-engineered. Missing components are excluded
  and the remaining weights are renormalized (`available_weight`
  division) rather than imputed with a default value — this is the right
  way to handle missing data in a weighted index. Output is clipped to
  `[0, 1]`.
- **Structural note (not a bug, inherited from the spec itself):**
  `consistency = supporting_mass / total_mass` and
  `contradiction_ratio = contradicting_mass / total_mass` are
  complements (`consistency + contradiction_ratio == 1` whenever there is
  any mass). Contradiction is therefore penalized **twice**: once inside
  the weighted `consistency` component, and again via the separate
  `- contradiction_penalty * contradiction_ratio` term. This matches
  `MATHEMATICAL_DECISION_MODEL_V2.md` section 2 literally (which specifies
  both an `a_c * consistency_norm` term and a separate
  `- a_x * contradiction_norm` term) — so it's a **spec-level design
  choice**, not a code deviation. Worth Fable's attention: is
  double-weighting contradiction intentional (conservative-by-design) or
  an oversight in the original formula derivation?
- **Grounding:** The five components (frequency, recency, consistency,
  intensity, source diversity) are a reasonable, generic evidence-quality
  rubric; they are not derived from a specific cited methodology. No
  citation attached.

### 2.3 Current-state / tendency derivation — `src/behavioral_state.py`

```
level = Σ(pattern.support_score * decay_i) / Σ(decay_i)
uncertainty = 1 - evidence_coverage * current_weight
evidence_coverage (state)    = min(1, supporting_observation_count / 5)
evidence_coverage (tendency) = min(1, count/6) * min(1, span_days/30) * min(1, source_count/2)
```

Plus hard gates before a tendency is even derived: `>= 3` supporting
observations, `>= 14` day span, `>= 2` distinct sources
(`minimum_span_days`, `minimum_sources` in `derive_abandonment_tendency`).

- **Math:** The decay-weighted mean is correctly implemented (weighted
  average, division guarded). The `uncertainty` formula is a reasonable,
  bounded `[0, 1]` construction (lower coverage/recency → higher stated
  uncertainty), but it is a **heuristic**, not a statistically derived
  uncertainty (e.g. not a confidence interval or posterior variance) — it
  should not be read as a probability.
- **Grounding:** The minimum-evidence gates (3 observations, 14-day span,
  2 sources) encode a defensible general principle — "one episode is not
  a tendency" — directly from `PRODUCT_VISION_V2.md` ("A single episode
  cannot establish a stable tendency"). The specific numbers (3 / 14 / 2 /
  5 / 6 / 30) are unsourced engineering thresholds.

### 2.4 TIPI / Big Five scoring — `src/ocean.py::score_tipi()`

```
extraversion        = (item_1 + reverse(item_6)) / 2
agreeableness        = (reverse(item_2) + item_7) / 2
conscientiousness     = (item_3 + reverse(item_8)) / 2
emotional_stability   = (reverse(item_4) + item_9) / 2
openness              = (item_5 + reverse(item_10)) / 2
neuroticism            = 8 - emotional_stability
reverse(x) = 8 - x
```

- **Math:** Correct. I checked this item-by-item against the original
  instrument: Gosling, Rentfrow & Swann (2003), *"A very brief measure of
  the Big Five personality domains"*, Journal of Research in Personality
  (cited with DOI in `src/customer_models.py:104`). The item→trait
  mapping and reverse-scoring direction match the published TIPI scoring
  key exactly (items 2, 4, 6, 8, 10 are the reverse-keyed items; the code
  reverses exactly those five, matching the declared but otherwise unused
  `TIPI_REVERSE_ITEMS` constant). This is the **one formula in the
  codebase that is both mathematically correct and traceable to a
  specific, correctly-applied primary source.**
- **Grounding:** Strong — correctly implements a validated, citable
  instrument. Appropriately gated: requires explicit consent
  (`PermissionError` if not consented), capped at 10% ranking contribution
  via `customer_models.py`, and explicitly labelled `low_precision`,
  `hypothesis_only`. This is the standard the rest of the codebase should
  be held to.
- **Minor:** `TIPI_REVERSE_ITEMS` is declared but never referenced
  programmatically (reversal is hard-coded per item in `score_tipi`
  instead of driven by the set). Not a correctness issue, just an unused
  constant — worth a lint pass, not a priority for Fable.

### 2.5 Customer model governance registry — `src/customer_models.py`

Not a formula — a governed registry that caps each psychological model's
`ranking_contribution_cap` at `0.0`–`0.10` and requires a `source_records`
DOI/URL for every entry (COM-B, TIPI, IPIP, Regulatory Focus, lifestyle
typologies, trace-inferred personality — the last two explicitly marked
`research_candidate` / `prohibited_inference` and blocked from runtime
use). This is the most rigorously sourced file in the codebase and should
be the template for what "grounded" looks like elsewhere.

### 2.6 Behavioral-method fit scoring — `src/behavioral_methods.py::behavioral_fit_score()`

```
cognitive_ease        = max(friction, resistance)
simplification         = 0.75 * friction + 0.10 * resistance
social_proof            = peer_norm - 0.15 * resistance
gain_frame               = 0.55 + 0.20 * (1 - fatigue)
loss_frame                = deadline - 0.35 * fatigue
commitment                 = activation_gap - 0.10 * friction
reciprocity                  = trust_gap
timely_reminder                = deadline - 0.25 * fatigue
goal_setting                     = activation_gap - 0.10 * fatigue
progress_feedback                  = 0.70 * activation_gap - 0.15 * resistance
... (15 methods total)
```

- **Math:** Each formula is well-defined and bounded via the final
  `clip01`, but the per-method coefficients (`0.75`, `0.10`, `0.15`,
  `0.20`, `0.35`, `0.25`...) are **hand-picked, not fitted or cited**.
  There is no shared unit system across methods — e.g. `reciprocity` is a
  single raw signal with no shrinkage, while `simplification` is a
  two-term weighted sum — so fit scores are not comparable in magnitude
  across methods in any statistically meaningful way.
- **Grounding — revised after this audit (see Update log):** Each entry in
  `BEHAVIORAL_METHOD_REGISTRY` now carries a `mechanism_citations` field
  (e.g. `default` → Samuelson & Zeckhauser 1988 and Johnson & Goldstein
  2003; `loss_frame` → Kahneman & Tversky 1979 and Tversky & Kahneman
  1981; `reciprocity` → Gouldner 1960; `goal_setting` → Locke & Latham
  2002; full list in the source file). These are real, specific,
  checkable citations for the *named mechanism* — I verified each
  title/author/venue against my own knowledge of these landmark papers,
  but did not fetch a live copy of each one in this session, so Fable or
  a human should do a final spot-check before this is treated as settled.
  **What remains unchanged and still ungrounded:** the specific numeric
  coefficients (`0.75`, `0.10`, `0.15`, `0.35`...). None of the cited
  papers report a number that translates into "friction should be
  weighted 0.75 and resistance 0.10 for the simplification method" — that
  translation from a qualitative, well-established effect into a precise
  linear weight is a design choice this codebase makes on its own, and no
  citation can close that gap; only a calibration dataset or sensitivity
  testing can. The code is now honest about exactly this distinction via
  `fit_score_calibration_status = "expert_prior_not_validated"`, returned
  on every `evaluate_behavioral_method()` call alongside the citations.
  There is still no shared unit system across methods (e.g. `reciprocity`
  is a single raw signal with no shrinkage, while `simplification` is a
  two-term weighted sum), so fit scores remain not strictly comparable in
  magnitude across methods.

### 2.7 Cognitive heuristics registry — `src/behavioral_heuristics.py`

24 active heuristics (availability heuristic, present bias, loss aversion,
framing effect, social norms, decision fatigue, etc.), each with
`required_signals`, `compatible_methods`, `blocked_methods`, and a
`heuristic_support_score()` computed as an unweighted mean of 1–2 raw
context signals, e.g.:

```
loss_aversion support = mean(loss_salience, deadline_pressure)
status_quo_bias support = mean(default_available, switching_cost_signal)
```

- **Math:** Simple, correct arithmetic mean, consistently applied. The
  `0.65` threshold for "moderate" vs "weak" support
  (`behavioral_heuristics.py:475`) is an arbitrary cut point.
- **Grounding — revised after this audit (see Update log, revision 3):**
  `source_url` still points to `thedecisionlab.com` (practitioner-facing,
  not primary), but every entry now also carries `mechanism_citations`
  with a specific primary source (e.g. `loss_aversion` -> Kahneman &
  Tversky 1979/1992; `mere_exposure_effect` -> Zajonc 1968;
  `status_quo_bias` -> Samuelson & Zeckhauser 1988). 23 of the 24 are
  landmark, well-established citations I verified from my own knowledge
  (not fetched live in this session, so still worth a spot-check). The
  one exception is `normalcy_bias`, explicitly flagged
  `citation_confidence = "low_confidence_needs_verification"` rather than
  given a false sense of the same certainty as the rest -- its grounding
  in the academic literature is genuinely thinner than the others. **What
  remains unchanged:** the *support-score computation* itself (plain
  unweighted mean of whichever signals happen to be present) is still not
  derived from any measurement methodology for these biases — it is a
  proxy, explicitly labelled `hypothesis` claim type, never `observed`,
  and now additionally disclosed via
  `heuristic_support_calibration_status = "expert_prior_not_validated"`
  on every evaluation.
- **Separately:** `REFERENCE_ONLY_HEURISTICS` (27 items: Barnum effect,
  Dunning-Kruger, halo effect, etc.) and `EXCLUDED_HEURISTICS` (7 items:
  scarcity pressure, deceptive urgency, etc.) are correctly kept out of
  active scoring — good governance discipline, nothing to fix here.

### 2.8 Action fit / risk / decision score — `src/reward.py`

This is the module I rewrote in this session to follow
`MATHEMATICAL_DECISION_MODEL_V2.md` sections 5–9 (`action_fit`, `risk`,
`effect_evidence`, `cold_start_score`, `no_action` utility, eligibility
gate). Flagging this explicitly because **it is the newest code and
carries the same grounding gap as 2.6, now compounded**:

```
action_fit = clip01(
    0.40 * mechanism_barrier_fit     (= behavioral_fit_score(), i.e. 2.6's ungrounded numbers)
  + 0.15 * current_state_fit          (mean of compatible-heuristic support scores, i.e. 2.7)
  + 0.10 * journey_fit
  + 0.10 * channel_fit
  + 0.25 * historical_response_fit
  + min(0.10 * trait_proxy_fit, 0.10 * non_proxy_fit)   (10% cap, correctly enforced)
  - 0.35 * contradiction_penalty
)
risk = clip01(0.10*autonomy + 0.25*manipulation + 0.25*vulnerability + 0.25*fatigue + 0.10*social_pressure + 0.05*uncertainty)
cold_start_score = action_fit - 0.75*risk - 0.03*contact_cost - 0.18*uncertainty_penalty
```

- **Math:** Internally consistent, correctly bounded, correctly separates
  `effect_evidence` (returns `null`/`unknown` unless real treatment/control
  samples are supplied — never a fabricated number), correctly enforces
  the 10% trait-proxy cap from the spec, correctly keeps `no_action` as an
  always-present alternative with its own utility function. I verified
  this against the full test suite (257 tests, all passing).
- **Grounding — important caveat I want to be explicit about:** The
  top-level weights (`0.40`, `0.15`, `0.10`, `0.10`, `0.25`, risk weights
  `0.10/0.25/0.25/0.25/0.10/0.05`, `risk_penalty=0.75`,
  `burden_cost=0.03`) were **not derived from any study**. I calibrated
  `risk_penalty` specifically so that the existing unit tests (e.g. "a
  high-fatigue gain_frame nudge must lose to no_action") kept passing.
  That is test-driven calibration, not scientific calibration — it proves
  the code satisfies the *qualitative* behavior the team already agreed
  on, it does not prove the *quantitative* weighting is correct. This
  module most needs Fable's review, precisely because it is new and has
  not yet been checked by anyone but the test suite.

### 2.9 Confidence intervals / A-B comparison — `src/simulation.py`

```
ab_mean_difference_ci:
  SE = sqrt(var(treatment)/n_treatment + var(control)/n_control)
  margin = z_(1-alpha/2) * SE          (normal/Wald approximation)

bootstrap_mean_difference_ci:
  percentile bootstrap, 500 resamples, default confidence_level=0.90
```

- **Math — correct with one caveat worth flagging:** `ab_mean_difference_ci`
  correctly implements Welch's standard error (unequal-variance,
  unequal-n two-sample SE — `sqrt(s1²/n1 + s2²/n2)` is the right
  formula). However it uses the **normal (z) critical value**
  (`NormalDist().inv_cdf`) rather than a **t-distribution with
  Welch–Satterthwaite degrees of freedom**. For large samples these
  converge, but for small samples the z-interval is **narrower than it
  should be**, meaning the CI can look more confident (tighter) than it
  actually is. Given the engine explicitly supports small pilot-scale
  customer rows, this should be reviewed: either document a minimum
  sample-size threshold below which the function must not be used for a
  significance claim, or switch to a t-based interval.
- The percentile bootstrap is a reasonable, standard baseline method, but
  known to have worse coverage than BCa (bias-corrected and accelerated)
  bootstrap for skewed statistics; acceptable given it is explicitly
  reserved for `confidence_level=0.90` *"exploratory"* use only
  (consistent with `MATHEMATICAL_DECISION_MODEL_V2.md` section 11: "A
  0.90 interval may be used only for explicitly exploratory analysis").
- **Grounding:** Standard inferential statistics, textbook-correct
  formulas (modulo the z-vs-t point above). No behavioral-science
  grounding needed here — this is pure statistics, not a modeled
  construct.

### 2.10 Claim permission gating — `src/claim_permissions.py`

Rule-based, not a scoring formula: requires complete CI fields, `CI`
excluding the null, `confidence_level >= 0.95` before a significance claim
is allowed; requires `evidence_level >= quasi_causal (4)` before a causal
claim is allowed. Implementation is logically correct and matches the
stated policy in `MATHEMATICAL_DECISION_MODEL_V2.md` section 11
line-for-line. Nothing to flag mathematically; this is the module that
should make the z-vs-t issue in 2.9 less dangerous in practice, since
`significance_claim_allowed` depends on the (slightly too narrow) CI
already computed.

### 2.11 Data readiness score — `src/data_contracts.py:283`

```
score = clip01(required_score * 0.75 + optional_score * 0.25 - penalty)
```

Pure data-engineering heuristic (not behavioral science) gating whether a
dataset is structurally ready for analysis. Math is simple and correct.
The `0.75/0.25` split and `0.25` prohibited-field penalty are unsourced
engineering choices; low priority for Fable, since this gates data
quality, not behavioral claims.

### 2.12 Declared-but-unimplemented formulas — `src/formulas.py`

`FORMULA_REGISTRY` documents formula strings for **CATE**
(`tau_a(x) = E[Y(a) - Y(0) | X=x]`), **DR-OPE** (doubly robust
off-policy evaluation), **CUPED**, and sigmoid outcome models for
**Renewal/NPS/Upsell**. I grep'd the full codebase: **none of these are
actually computed anywhere.** They exist solely as metadata consumed by
`src/orchestrator.py`'s review-gate logic (e.g. "if `formula_key ==
dr_ope`, require `overlap_check`, `propensity_clipping`,
`cross_fitting`, `support_check` in context before approving"). This is
correct and safe as-is — the orchestrator cannot be tricked into approving
a `dr_ope` claim without the right assumption checklist — but Fable should
know these are **governance checklists for a future implementation**, not
code to mathematically review today. Reviewing them now would be
reviewing specifications, not running code.

## 3. Findings ranked by what to check first

1. **`src/reward.py`** (2.8) — now the single largest open item. Newest
   code, weights calibrated against tests not science, and unlike 2.6 it
   has not yet had a citation pass. Top priority precisely because it has
   had the least independent review of anything in the codebase.
2. **`src/behavioral_methods.py::behavioral_fit_score()`** (2.6) and
   **`src/behavioral_heuristics.py`** (2.7) — mechanism labels now cited
   for both (see Update log, revisions 2 and 3); the per-method/per-
   heuristic coefficients are still expert priors, now explicitly labelled
   as such in the output. `behavioral_fit_score()` was also refactored
   into a structured `FIT_SCORE_COEFFICIENTS` table specifically so it can
   be addressed by the new calibration scaffold (`src/offline_learning.py`,
   see below). Second priority: verify the citations are accurate (one,
   `normalcy_bias`, is already self-flagged as low-confidence) and decide
   whether real outcome data should be routed through the new scaffold
   before pilot use, or whether disclosure alone is sufficient for now.
2b. **`src/outcome_store.py` / `src/offline_learning.py`** (new, not yet
   present when this audit started) — a governed scaffold for eventually
   calibrating the above against real logged outcomes, implementing the
   Section 12 "Offline Learning" contract end to end but proven only on
   synthetic data so far. Nothing in it is wired to live weights; see the
   Update log (revision 3) for what it does and does not prove. Next step
   here is connecting it to a real `LocalOutcomeStore` feed once a pilot
   actually runs, not further code work in the abstract.
3. **`src/simulation.py::ab_mean_difference_ci`** (2.9) — concrete,
   fixable statistical precision issue (z vs t) with a clear mechanism:
   could produce a falsely tight CI for small-sample pilots.
4. **`src/behavioral_math.py` / `behavioral_state.py`** (2.1–2.3) —
   mathematically sound, half-life and evidence-threshold constants
   unsourced but the code is honest about that (`calibration_status`
   field everywhere) and the architecture already supports swapping in
   calibrated values later without a redesign.
5. **`src/ocean.py`** (2.4) and **`src/customer_models.py`** (2.5) — no
   action needed; these are the parts of the codebase already meeting the
   bar the others should be held to.
6. **`src/formulas.py`** (2.12) — no action needed now; these are
   forward-looking governance checklists, not implemented math.

## 4. Scale blocker for the 100k-customer plan

`src/analysis_service.py:41`: `MAX_POLICY_ROWS = 25`. The reward/policy
layer currently processes a hard-capped 25 rows per `run_analysis()` call
(`src/analysis_service.py:133,421,440`). This is unrelated to the formula
questions above but is a concrete architectural blocker for the Gorse
pre-filter integration described in
`nudge-engine-recommender-architektur.md`: before Gorse can hand 100,000
candidate sets to this engine, the row cap needs to become a real batch/
queue mechanism rather than a silent truncation to the first 25 rows.

## 5. What this document is not

This is not a verdict that the engine's math is wrong. Everything audited
here is **internally consistent, bounded, fail-closed, and honest about
its own uncertainty** (claim types, calibration-status fields, evidence
gates) — which is the right engineering posture for a system that must
not overclaim. What is missing is the next layer: turning named
behavioral-economics mechanisms into specific, cited, or at minimum
sensitivity-tested numeric weights, instead of plausible-looking expert
priors.
