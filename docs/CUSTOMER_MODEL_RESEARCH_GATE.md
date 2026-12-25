# Customer Model Research Gate

## Decision

Nudge Engine V2 does not assign a fixed persona or infer a psychological
profile from clicks, tickets, text or journey events. The active individual
decision unit remains a traceable behavioral case.

| Model | V2 status | Permitted role | Runtime ranking |
| --- | --- | --- | --- |
| COM-B | Active hypothesis framework | Structure evidence-linked barrier hypotheses | No direct numeric contribution |
| TIPI Big Five | Measured signal only | Optional consented self-report hypothesis | At most 10 percent and never standalone |
| IPIP Big Five | Research candidate | Future questionnaire option after scale and language validation | Blocked |
| Regulatory Focus | Research candidate | Design gain/prevention framing experiments | Blocked until locally validated |
| Zukunftsinstitut Lebensstile | Reference only | Future segment-level Product Fit research | Blocked for individual nudges |
| Big Five inferred from digital traces | Prohibited inference | Research-risk reference only | Hard blocked |

These statuses are enforced in `src/customer_models.py`.

## Why This Gate Exists

Behavioral data can support statements such as "this person repeatedly stopped
at step 3." It does not by itself establish a stable personality trait, a
hidden belief or the reason for the behavior.

The engine therefore separates:

- observed events;
- transparent pattern support;
- current state and longer-term tendency;
- behavioral hypotheses and alternatives;
- optional measured psychological signals;
- intervention-effect evidence.

No agreement between agents changes the evidence level.

## Model Reviews

### COM-B

COM-B organizes possible Capability, Opportunity and Motivation causes of a
specified behavior. It is useful for MECE-style hypothesis construction and
for identifying missing data. It is not a psychometric diagnosis and does not
show which cause is true for an individual without supporting evidence.

Allowed:

- classify a proposed barrier as a behavioral hypothesis;
- attach supporting evidence, counterevidence and a falsification condition;
- map an approved hypothesis to intervention-function research.

Blocked:

- present a COM-B category as observed fact;
- use the category alone to approve a nudge;
- replace product, journey or data-quality explanations with psychology.

Primary source:

- Michie, van Stralen and West (2011), Behaviour Change Wheel and COM-B:
  https://doi.org/10.1186/1748-5908-6-42

### TIPI Big Five

TIPI is a deliberately brief ten-item self-report instrument. Its original
authors describe it as less precise than longer instruments but useful when
time is limited. V2 permits it only when complete responses were deliberately
provided with explicit consent.

Allowed:

- retain a measured score with instrument and language provenance;
- use it as a low-precision behavioral hypothesis;
- treat it as a candidate moderator in a separately approved experiment.

Blocked:

- infer scores from tickets, clicks, usage or free text;
- use it as the sole reason for framing or strategy selection;
- label or diagnose a person;
- target vulnerability.

Sources:

- Official TIPI instrument and use note:
  https://gosling.psy.utexas.edu/scales-weve-developed/ten-item-personality-measure-tipi/
- Gosling, Rentfrow and Swann (2003):
  https://doi.org/10.1016/S0092-6566(03)00046-1

### IPIP Big Five

IPIP provides public-domain personality items and many scales. Public-domain
availability does not mean that an arbitrary item subset, translation or norm
is automatically valid for this product.

V2 status remains `research_candidate` until all of the following are fixed:

- exact scale and version;
- German and English language validation;
- scoring and missing-item policy;
- appropriate comparison norms;
- consent and retention rules;
- incremental value over direct behavioral evidence.

Sources:

- Official IPIP repository: https://www.ipip.ori.org/
- Goldberg et al. (2006): https://doi.org/10.1016/j.jrp.2005.08.007

### Regulatory Focus

Promotion/prevention focus and regulatory fit are relevant to gain and
prevention-oriented framing. The literature supports testing fit effects, but
it does not justify inferring a stable individual orientation from a few
support tickets or abandonment events.

V2 may use the theory to formulate a testable gain-versus-prevention framing
hypothesis. Automatic individual routing remains blocked until measurement,
local outcome data and governance review support it.

Sources:

- Higgins et al. (2001), Regulatory Focus Questionnaire:
  https://www.columbia.edu/cu/psychology/higgins/papers/higginsetal2001.pdf
- Motyka et al. (2014), regulatory-fit meta-analysis:
  https://doi.org/10.1016/j.jcps.2013.11.004

### Zukunftsinstitut Lebensstile

The model is a market and societal lifestyle typology. The public material
describes group-level, data-supported target-group work, but it does not expose
an open individual scoring contract suitable for this engine. The publication
and assignment method also require licensing review.

It may later inform a separate Behavioral Product Fit Engine at segment level.
It must not assign an individual profile from tickets or product events.

Source:

- Official overview:
  https://www.zukunftsinstitut.de/zukunftsthemen/lebensstile-eine-neue-sicht-auf-kunden-und-ihre-beduerfnisse

### Personality From Digital Traces

Research shows that personality-related signals can sometimes be predicted
from particular large digital datasets. Reported performance is dataset- and
domain-dependent, and the capability creates substantial privacy, validity and
psychological-targeting risks. It does not validate reverse inference from the
Nudge Engine's tickets or journey events.

This path is hard blocked in V2.

Sources:

- Kosinski, Stillwell and Graepel (2013):
  https://doi.org/10.1073/pnas.1218772110
- Hinds and Joinson (2024), systematic review and meta-analysis:
  https://doi.org/10.1037/bul0000430

## Allowed Profile Presentation

The dashboard may show a pseudonymous label such as `Profile P-4711` followed
by evidence-scoped statements:

- observed: repeated abandonment at step 3;
- data-inferred: currently elevated friction support;
- hypothesis: the pattern may be consistent with an Opportunity or Capability
  barrier;
- unknown: the underlying reason is not established;
- experiment required: compare approved variants to `no_action`.

It must not display statements such as "this person is low openness" unless a
governed instrument was actually administered. Even then, it must identify the
instrument, uncertainty and consented scope.

## Acceptance And Open Work

Research Gate V1 is accepted for architecture when:

- the registry fails closed for research, reference and prohibited models;
- COM-B produces hypotheses only;
- measured traits require explicit consent and a validated questionnaire;
- the ten-percent ranking cap is enforced;
- individual lifestyle assignment and trace-based personality inference are
  blocked;
- Governance review remains mandatory.

This gate does not validate any trait as a predictor of response. That requires
local experimental data, pre-registered outcomes, uncertainty estimates and a
separate approval before pilot use.
