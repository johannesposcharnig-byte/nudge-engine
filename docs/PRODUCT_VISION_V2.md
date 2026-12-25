# Product Vision V2

## Product Purpose

The Nudge Engine is an evidence-gated decision-support system for understanding
an individual's observable behavior and selecting a suitable, ethical behavior
change experiment for a user-confirmed target behavior.

In business terms, it should answer:

1. What has this person observably done over time?
2. Which current states, barriers and motivations are consistent with that
   evidence?
3. Which alternative explanations remain plausible?
4. Which nudge or framing option is the best candidate to test now?
5. Why is it preferred, what is uncertain and when is `no_action` safer?
6. How should the candidate be expressed for the intended channel and brand?
7. What result would validate or falsify the decision?

## What The Product Is

- Individual-level behavioral decision support.
- A hybrid of deterministic safety/statistical controls and scoped AI agents.
- A system that ranks test candidates, not a machine that invents certainty.
- A governed workflow from evidence to hypothesis, strategy, content, human
  approval, experiment and offline learning.
- A product that can process several individuals in one run while maintaining
  a separate decision record for every `subject_id`.

## What The Product Is Not

- A psychological diagnosis engine.
- A system that knows a person's hidden beliefs from behavioral traces.
- A personality test inferred from clicks, tickets or text.
- An autonomous persuasion or message-delivery system.
- A causal-effect engine without experiments or defensible identification.
- A tool for exploiting vulnerability, fatigue, fear, shame or financial need.
- A replacement for human approval.

## Unit Of Decision

The decision unit is one pseudonymous individual and one confirmed target
behavior. Population and segment data may supply priors, benchmarks or effect
evidence, but the output remains an individual decision record.

Each individual is processed independently. Shared batch execution must not
allow observations, states, content or identity from one person to leak into
another person's result.

## Target Behavior Contract

The operator provides the primary target behavior for every decision run.

The engine may detect and suggest additional target behaviors. A suggestion is
not automatically optimized. It requires explicit operator confirmation and a
new or amended decision scope.

Examples:

- complete onboarding step 3;
- activate an unused feature;
- return to a previously started process;
- attend a booked appointment;
- respond to a customer-success request.

Targets that are vague, not measurable or outside the available journey must
trigger clarification rather than silent interpretation.

## Supported Input Classes

V2 should accept evidence through adapters for:

- event and clickstream sequences;
- funnel or journey-step data;
- product-usage data;
- support tickets and chat transcripts;
- survey or feedback responses;
- prior messages, exposures and responses;
- transaction or subscription events where legally permitted;
- CRM and account metadata;
- product, journey and channel metadata;
- already summarized observations such as "abandoned step 3 three times";
- CSV, Excel, JSON, text, API payloads and governed data connections.

Every input must preserve source, timestamp, subject linkage, provenance and
trust status. Raw text stays local by default. External model use is disabled by
default and may receive only the minimum PII-redacted evidence pack when a
governed provider is configured.

## Required Output Per Individual

Every accepted case should produce:

- a behavioral timeline;
- observed patterns with source and time window;
- current behavioral states;
- slower-changing behavioral tendencies;
- primary hypotheses and material alternative explanations;
- COM-B barriers and motivations where supported;
- a ranked strategy list including `no_action`;
- separate `action_fit` and `effect_evidence` values;
- three content variants when content generation is allowed;
- a Reviewer decision selecting one test candidate or issuing `hold`;
- uncertainty, counterevidence, risk tier and governance status;
- an experiment or measurement plan;
- required human approval;
- complete decision and evidence lineage.

## Behavioral Interpretation Rules

- Direct observations are not interpretations.
- Interpretations are hypotheses unless experimentally supported.
- Hidden beliefs may be proposed only as alternative, falsifiable hypotheses.
- An inferred trait or lifestyle tendency is a proxy, not a measured trait.
- Current state and long-term tendency must be represented separately.
- Old evidence remains in history but loses decision weight through explicit
  temporal decay unless new evidence supports it.
- Contradictory evidence must remain visible and lower confidence.

## Content Requirements

The Content Agent must support German and English and write channel-native copy
for:

- email;
- in-app messages;
- push notifications;
- SMS;
- chat;
- call guides;
- customer-success tasks.

There is no universal brand voice. Every company supplies a `BrandProfile`, or
the engine must ask for the minimum required voice, terminology and prohibited
language before content is approved.

The Content Agent creates three meaningfully different, mechanism-labelled
variants. It does not choose the final candidate. The independent Behavioral
Decision Reviewer does.

## Human Authority

The operator is the final human approver. The engine may recommend, rank,
question, block and design a test. It may not autonomously contact a customer.

Hard security, privacy, consent and prohibited-technique gates cannot be
overridden by an AI agent. Any permitted human override must be scoped,
reasoned and audited.

## V2 Safety Scope

V2 initially excludes active nudging in domains where an error could materially
harm health, legal rights, employment, credit, insurance or vulnerable users.
Video and biometric inference are outside the initial scope.

High-risk behavioral methods require human review. Prohibited methods include
deceptive urgency, fake scarcity, shame, fear exploitation, hidden defaults,
social exposure pressure and vulnerability targeting.

## Product Success Criteria

The first V2 release succeeds when a developer can run synthetic cases and show
that the engine:

1. keeps every individual isolated;
2. reconstructs traceable behavioral patterns across supported evidence;
3. labels interpretation as hypothesis rather than fact;
4. ranks multiple nudge/frame candidates plus `no_action`;
5. explains each score and uncertainty contribution;
6. generates three brand- and channel-constrained variants;
7. routes them through Critic, Governance and an independent Reviewer;
8. returns `hold` when evidence or safety is insufficient;
9. creates an experiment plan rather than claiming an unmeasured effect;
10. passes deterministic regression, security and acceptance tests.

Business success still requires real-world controlled testing. Synthetic
acceptance proves system behavior, not intervention effectiveness.

## Recommender and Framing Glossary

The **Recommender-Layer** selects relevant merchants and offers for one
pseudonymous person. This is the targeting step. The **Framing-Layer** then
checks eligibility, decides whether to act at all, chooses a behavioral
mechanism, and frames the resulting message. Its `no_action` choice is an
explicit decision. The decision unit is `(subject_id, offer_id, method)`;
an offer makes the confirmed target behavior concrete.
