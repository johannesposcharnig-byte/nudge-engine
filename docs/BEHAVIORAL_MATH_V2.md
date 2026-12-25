# Behavioral Mathematics V2: Implemented Foundation

## Status

Implemented on `codex/individual-nudge-agentic-core` as an exploratory,
uncalibrated deterministic layer. It is not connected to the V1 API and must
not be described as a validated psychological or effect model.

## Current Scope

The implemented layer currently provides:

- exponential time decay with configurable half-life;
- a transparent pattern-support index;
- explicit supporting and contradicting evidence;
- quality-weighted event frequency;
- recency, consistency and source-diversity components;
- optional observed intensity without imputation;
- one strict detector for explicit repeated journey abandonment;
- a faster-decaying current friction state;
- a slower repeated-abandonment tendency requiring time span and source
  diversity;
- deterministic enrichment of a `BehavioralCase` up to `hypothesis_only`.

It does not yet provide a behavioral mechanism, barrier, hidden belief, trait,
nudge candidate or effect estimate.

## Pattern Support Index

The positive components are:

- quality-weighted frequency;
- recency;
- consistency in the presence of counterevidence;
- explicitly observed intensity, when available;
- source diversity.

The score subtracts an explicit contradiction penalty. Missing optional
intensity is not replaced with a guessed value; the positive score is
renormalized over the available components.

Every result includes:

- component values;
- supporting and contradicting counts;
- missing components;
- model version;
- calibration status;
- `is_probability = false`.

## Default Parameters

The current weights and half-lives are versioned expert priors used to test the
pipeline. They are not claimed as empirically calibrated coefficients.

Changing them requires:

- a new model version;
- sensitivity testing;
- Statistical/Evaluation review;
- evidence from pilot or experimental outcomes before operational use.

## Repeated Abandonment Rule

The detector requires at least two explicit abandonment observations for the
same journey step.

Accepted supporting evidence includes:

- `journey_abandonment`, `step_abandonment` or `funnel_abandonment` events;
- an explicit `abandoned=true` field;
- an explicit abandonment status.

`completed=false` alone is not considered abandonment. It may represent an
in-progress snapshot and would create a false positive.

A later explicit completion is retained as counterevidence and reduces pattern
support. The detector proposes product issues, interruption, instrumentation
error and unclear value as alternative data explanations instead of assigning
a psychological cause.

## State Versus Tendency

`current_friction` uses a shorter default half-life and may be created from a
recent repeated-abandonment pattern.

`repeated_abandonment_tendency` requires:

- at least three supporting observations;
- evidence spanning at least 14 days;
- at least two distinct sources;
- a slower default half-life.

Both outputs remain descriptive indices. Neither is a diagnosis or stable
personality classification.

## Known Limits

- Only repeated abandonment is implemented as a V2 detector.
- Default coefficients are not calibrated on customer outcomes.
- Source confidence is configured rather than learned.
- Product-cause and behavioral-cause separation is not yet automated.
- COM-B barriers and alternative hypotheses require the later Behavioral
  Evidence Analyst.
- No state or tendency currently influences a Nudge ranking.
- No causal or significance claim is produced.
