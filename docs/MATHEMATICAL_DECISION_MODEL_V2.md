# Mathematical Decision Model V2

## Status

This document defines the target mathematical contract for V2. It deliberately
separates formulas that can be implemented now from quantities that require
calibration or real experimental data. It must not be cited as evidence that
the target model is already implemented or scientifically validated.

## Design Principles

1. Observed behavior has more authority than inferred traits.
2. Theoretical fit and measured effect are different quantities.
3. Missing effect evidence is unknown, not zero.
4. Every score exposes its components and model version.
5. Hard safety eligibility is applied before ranking.
6. `no_action` is always a candidate.
7. Individual treatment effects require suitable historical or experimental
   data; an LLM opinion is never a substitute.

## 1. Observation Weight

For observation `i` at decision time `t`:

```text
w_i(t) = q_i * p_i * exp(-lambda_k * age_i)
```

Where:

- `q_i` is source-quality weight in `[0, 1]`;
- `p_i` is provenance/validation weight in `[0, 1]`;
- `age_i` is elapsed time in the selected unit;
- `lambda_k` is the decay parameter for evidence class `k`.

Current states use faster decay than long-term tendencies. Decay parameters are
versioned model parameters and require calibration; initial values are expert
priors, not empirical truth.

## 2. Pattern Support

For a candidate pattern `p`:

```text
support(p) = clip01(
    a_f * frequency_norm
  + a_r * recency_norm
  + a_c * consistency_norm
  + a_i * intensity_norm
  + a_d * source_diversity_norm
  - a_x * contradiction_norm
)
```

All inputs are calculated from admissible observations. The `a_*` weights are
non-negative and normalized. Until calibrated, the output is a transparent
support index, not a probability that a psychological explanation is true.

If an optional component such as explicitly observed emotional intensity is
missing, it is not imputed. The score is normalized over the available
components and reports the missing component. Frequency is quality-weighted so
that draft manual evidence cannot count like approved telemetry.

Frequency and expressed intensity are separate. Ten neutral events and one
strongly expressed complaint must not be treated as identical evidence.

## 3. State And Tendency Scores

A current state score aggregates recent pattern evidence:

```text
state_s(t) = weighted_mean(sign_ip * w_i(t) * support_i)
```

`sign_ip` is positive for supporting and negative for contradicting evidence.

A tendency uses a longer window, slower decay and a minimum cross-time or
cross-context consistency rule. A single episode cannot establish a stable
tendency.

Both scores remain in `[0, 1]` with uncertainty and evidence-count metadata.
They are decision features, not diagnoses.

## 4. Trait Or Lifestyle Proxy

Proxy features may be derived only from documented behavioral indicators and
are represented as uncertain tendencies.

Their total contribution to ranking is capped:

```text
0 <= trait_proxy_contribution <= 0.10 * total_positive_fit
```

They cannot override a recent direct observation, a hard gate or material
counterevidence. A validated questionnaire score may be stored separately and
must not be conflated with an inferred proxy.

No customer typology becomes active until its scientific basis, operational
definition, licensing and validation method are reviewed.

## 5. Candidate Eligibility

Before scoring, candidate `a` must satisfy:

```text
eligible(a) =
    consent_ok
    AND security_ok
    AND privacy_ok
    AND method_allowed
    AND channel_allowed
    AND evidence_minimum_met
    AND frequency_cap_ok
    AND NOT vulnerable_user_block
```

An ineligible candidate is not rescued by a high fit score.

## 6. Separate Fit From Effect

### Action Fit

Action fit estimates contextual and theoretical suitability:

```text
action_fit(a, x) = clip01(
    b_m * mechanism_barrier_fit
  + b_s * current_state_fit
  + b_j * journey_fit
  + b_c * channel_fit
  + b_h * historical_response_fit
  + b_p * trait_proxy_fit
  - b_k * contradiction_penalty
)
```

`b_p` is constrained by the 10 percent proxy cap.

Action fit does not mean the action works.

### Effect Evidence

Effect evidence is a separate object:

```text
effect_evidence = {
  estimate,
  ci_lower,
  ci_upper,
  confidence_level,
  method,
  sample_size,
  support_status,
  causal_level,
  transportability_status
}
```

Without admissible outcome data, `estimate` is `null` and the status is
`unknown`. It must not be replaced with an LLM-generated number.

## 7. Individual Effect Models

The target quantity for action `a` and individual context `x` is:

```text
tau_a(x) = E[Y(a) - Y(no_action) | X = x]
```

This conditional average treatment effect is estimable only when data and
design support identification. Requirements include, depending on design:

- well-defined treatment and outcome;
- consistency/SUTVA assumptions or explicit interference handling;
- positivity/overlap;
- no unmeasured confounding for observational estimation;
- pre-treatment covariates only;
- calibrated propensity and outcome models;
- held-out evaluation or cross-fitting;
- uncertainty estimates and sample/support diagnostics.

In cold start, `tau_a(x)` remains unknown. The engine ranks a candidate for an
experiment based on fit, safety and prior evidence; it does not invent an
individual treatment effect.

## 8. Risk And Expected Decision Value

For eligible candidate `a`:

```text
risk(a, x) = clip01(
    c_aut * autonomy_risk
  + c_man * manipulation_risk
  + c_vul * vulnerability_risk
  + c_fat * fatigue_risk
  + c_soc * social_pressure_risk
  + c_unc * uncertainty_risk
)
```

The engine uses two explicit ranking modes. When effect evidence is unavailable,
it uses a cold-start score:

```text
cold_start_score(a, x) =
    action_fit(a, x)
  - risk_penalty(a, x)
  - burden_cost(a, x)
  - uncertainty_penalty(a, x)
```

When admissible effect evidence exists, it may use:

```text
evidence_score(a, x) =
    action_fit(a, x)
  + evidence_bonus(a, x)
  + expected_effect_utility(a, x)
  - risk_penalty(a, x)
  - burden_cost(a, x)
  - uncertainty_penalty(a, x)
```

Rules:

- `evidence_bonus` is bounded by evidence level.
- the effect term is absent, not set to a zero effect, in cold-start mode;
- ranking mode is displayed in every result;
- high uncertainty increases the penalty rather than becoming confidence.
- all coefficients are versioned and must be tested through sensitivity
  analysis before pilot use.

## 9. No-Action Baseline

`no_action` receives its own expected utility:

```text
U(no_action, x) = expected_natural_progress - delay_cost - unresolved_risk
```

An active action may be preferred only when it is eligible and its conservative
decision value exceeds `no_action` by a configured margin. At cold start this
is a decision-to-test comparison, not a proven outcome comparison.

`no_action` should become more competitive under high fatigue, resistance,
vulnerability, weak evidence or repeated exposure, but it is not selected by a
single hard-coded condition unless a hard safety gate requires it.

## 10. Gain Versus Loss And Other Frames

Frame selection is modelled as candidate comparison, not copywriter intuition.
Inputs may include:

- current state and pressure tolerance;
- prior response evidence;
- target behavior and consequence structure;
- truthfulness of gains or losses;
- fatigue and reactance risk;
- channel constraints;
- experimental evidence for similar contexts.

Loss framing requires human review and must be excluded when it relies on fear,
deception, fake scarcity or exploitation. Gain and loss variants should be
tested on a common underlying offer so that the mechanism difference is
interpretable.

## 11. Effect Validation

The default confirmatory confidence level is `0.95`. A `0.90` interval may be
used only for explicitly exploratory analysis.

A significance statement requires at minimum:

- a complete effect estimate and interval;
- `confidence_level >= 0.95`;
- a declared null value;
- interval bounds in valid order;
- the interval excludes the null under the registered decision rule;
- no unresolved multiplicity, contamination or support blocker.

For repeated hypotheses, multiplicity control such as Benjamini-Hochberg is
required. Clustered assignment requires cluster-aware uncertainty. CUPED may
be used only with pre-treatment covariates. Small samples require explicit
power/precision warnings and may remain `experiment_required`.

## 12. Offline Learning

V1 learning is offline and gated:

1. log decision, version, exposure and outcome;
2. validate data integrity and treatment assignment;
3. estimate aggregate and heterogeneous effects with uncertainty;
4. check calibration, overlap, drift and adverse outcomes;
5. propose parameter updates;
6. require Statistical, Governance and human approval;
7. publish a new version with rollback capability.

No production weight is silently changed by an agent.

## 13. Mathematical Acceptance Tests

Before pilot use, tests must prove:

- temporal decay behaves monotonically and by evidence class;
- contradictions reduce pattern and state support;
- trait proxies cannot exceed the 10 percent cap;
- ineligible actions never rank as executable;
- missing effect evidence remains `unknown`;
- `no_action` participates in every ranking;
- ranking components sum reproducibly to the final score;
- gain/loss candidates preserve truthful underlying facts;
- CI and claim gates reject invalid, incomplete or sub-95-percent confirmatory
  evidence;
- individual cases are isolated;
- reasonable parameter perturbations do not cause unexplained ranking flips;
- every parameter and output is versioned and auditable.

## Prohibited Mathematical Shortcuts

- Treating an LLM confidence value as a probability or confidence interval.
- Treating correlation as intervention effect.
- Treating absence of evidence as zero effect.
- Deriving personality certainty from text or usage traces.
- Optimizing on post-treatment variables.
- Selecting the highest score without hard eligibility and `no_action`.
- Calling expert-assigned weights empirically validated.
