# Phase 5 Code Review - 2026-09-16

## Confirmed Defects

Findings are ordered by severity. Line references are to the reviewed files as they
exist on 2026-09-16.

### High: The evidence-pack boundary can be bypassed after the deterministic gate

BehavioralEvidencePack is a frozen dataclass, but its nested dictionaries and the
dictionaries inside its tuple fields remain mutable (src/evidence_pack_v2.py:38-65).
The builder computes security_review and dispatch_allowed once
(src/evidence_pack_v2.py:176-215), while BehavioralEvidenceAnalyst.run only checks
the type and the stored boolean before serializing the current pack
(src/agents_v2/evidence_analyst.py:98-128). A caller can therefore mutate an
already-admissible pack's observation phase, claim permissions, source metadata,
or evidence collections without rerunning validation, and the mutated content is
sent to the provider. A caller can also construct the public dataclass directly
with dispatch_allowed=True; there is no __post_init__ authority or integrity check
on the pack.

This is an authority-boundary and mutable-object bypass, not merely a typing issue.
The existing mutation test mutates the case before pack creation and does not
exercise mutation of the pack or request after the gate
(tests/test_evidence_pack_v2.py:98-114).

### High: Raw identifiers and derived text are copied past the pack redaction boundary

Only observation value receives recursive safe-token handling
(src/evidence_pack_v2.py:240-266). content_excerpt_ref is copied directly
(src/evidence_pack_v2.py:240-254), provenance metadata is copied by key without
value validation (src/evidence_pack_v2.py:276-277), and allow-listed derived and
hypothesis fields include free-form statement and other text
(src/evidence_pack_v2.py:280-324). The case-level PII check is not a sufficient
replacement: it does not identify ordinary names, and these fields are not
redacted again here. A pack can therefore expose a name or raw note through an
excerpt reference, metadata such as owner, or a derived statement.

The security call also asserts "pii_pseudonymized": True unconditionally
(src/evidence_pack_v2.py:176-181), which disables the downstream PII pattern scan
rather than proving that the pack is safe. The focused test covers only a free-form
observation value (tests/test_evidence_pack_v2.py:98-107), not these other outbound
fields.

### High: Treatment leakage remains possible through derived collections

The builder filters the observation collection to pre and checks pattern support
and contradiction IDs (src/evidence_pack_v2.py:91-119). It does not perform the
equivalent check for states, tendencies, or existing hypotheses, yet it includes
all of them in the outbound pack (src/evidence_pack_v2.py:137-140). A state or
hypothesis whose supported_by or supporting_evidence points to a treatment or post
observation can therefore accompany a dispatchable pack even though that
observation is absent from pack.observations. The analyst's _allowed_evidence_ids
also makes the derived object ID available to the model
(src/agents_v2/evidence_analyst.py:302-309).

The test checks only that the direct observation collection contains pre items
(tests/test_evidence_pack_v2.py:59-67); it does not check derived state, tendency,
or hypothesis references.

### High: Claim-safety and output-privacy checks are incomplete

Prohibited-language scanning is applied only to summary and reasoning_summary
(src/agents_v2/evidence_analyst.py:166-169) and the hypothesis statement
(src/agents_v2/evidence_analyst.py:252-255). The other hypothesis prose fields are
only bounded and non-empty (src/agents_v2/evidence_analyst.py:271-276), while
clarification questions, unknowns, and MECE rationales are similarly accepted
without claim or PII screening (src/agents_v2/evidence_analyst.py:187-202,
src/agents_v2/evidence_analyst.py:280-327). The prohibited patterns are also
mostly English, with only one narrow German diagnostic pattern
(src/agents_v2/evidence_analyst.py:37-44). German causal or effect wording such as
verursacht, beweist, or signifikant can pass, as can an email address in a question
or a hypothesis decision-impact field.

The result is returned as complete after these checks
(src/agents_v2/evidence_analyst.py:127-140); there is no output PII/raw-text
redaction. The current German/English test localizes only the hypothesis statement
and otherwise uses English safe-path text (tests/test_evidence_analyst_v2.py:54-90).

### Medium: Evidence-ID validation does not establish evidentiary authority

The analyst correctly rejects an unknown evidence ID
(src/agents_v2/evidence_analyst.py:240-244), but the allow-list treats IDs of
patterns, states, tendencies, and existing hypotheses as evidence
(src/agents_v2/evidence_analyst.py:302-309). In particular, an existing hypothesis
can be cited as supporting evidence without recording whether it is a human
assessment, a prior model output, or an independent observation. The validator
checks membership, not the underlying observation links, source quality, treatment
phase, or independence. Thus model agreement or a prior derived claim can be
mistaken for new evidence, and a derived object with bad internal references can
still be cited by its own ID. This is a semantic fabricated-citation risk even
though random unknown IDs are rejected.

### Medium: The declared context budget is an observation-count cap, not a context budget

max_observations limits only the selected observation tuple
(src/evidence_pack_v2.py:113-120, src/evidence_pack_v2.py:164-170). All patterns,
states, tendencies, hypotheses, metadata, clarification text, and policy fields
are still included without item, character, or token limits
(src/evidence_pack_v2.py:123-175). The analyst then places the complete pack in the
provider request (src/agents_v2/evidence_analyst.py:115-126).
full_context_allowed=False is descriptive metadata; it is not an enforced
input-size budget. A large derived collection can therefore exceed the provider
context or produce truncation/malformed-output behavior while the pack reports a
minimal context mode.

## Design Risks

### Medium: Provider response validation is split and incomplete

The callable adapter verifies only that the callable returned a dict
(src/model_provider.py:179-187); it does not validate the request's output_schema.
Shape validation happens later and only for the evidence analyst
(src/agents_v2/evidence_analyst.py:160-203). The response finish_reason is
accepted as any non-empty string (src/model_provider.py:117-131) and is ignored
by the analyst (src/agents_v2/evidence_analyst.py:127-140). A provider can report
length/truncation while the analyst still returns status="complete". Usage metadata
is type-checked but not checked for total-token consistency
(src/model_provider.py:104-114).

### Low: The defensive provider mapping is not deeply immutable for arbitrary values

_freeze_value recursively freezes only dictionaries, lists, and tuples
(src/model_provider.py:37-62). Sets, bytearrays, and custom mutable objects remain
shared and mutable. _FrozenDict also inherits dict; direct base-class operations
such as dict.__setitem__ and dict.__ior__ bypass the overridden mutator methods.
This is a defense-in-depth risk for provider callbacks and should not be treated as
a complete immutability guarantee.

### Positive control: External execution is default-off

CallableProviderAdapter defaults enabled=False and rejects calls until explicitly
enabled (src/model_provider.py:170-187). The focused test covers the default-off
path (tests/test_model_provider_v2.py:59-62). No defect was found in that specific
default behavior; the risk is that callers must still treat explicit enablement as
a separate deployment decision.

## Test Gaps

- Pack mutation after construction: nested observation, policy, metadata, derived-item, and exclusion dictionaries; direct construction with forged dispatch_allowed; and provider-request mutation.
- PII/raw-text cases for content_excerpt_ref, provenance values, derived statements, names without email/phone patterns, nested structures, and model output fields.
- Treatment leakage through state, tendency, and existing-hypothesis references, including mixed pre/treatment/post cases.
- Referential integrity for every derived evidence reference, support-versus-counterevidence disjointness, and provenance/independence of cited evidence.
- Model-agreement handling: a prior hypothesis or second model output must not count as independent evidence without explicit provenance and policy.
- Actual context-size tests using large derived collections and metadata, plus a hard failure or deterministic truncation policy.
- Malformed provider responses with missing required fields, wrong nested types, extra fields, non-stop finish reasons, inconsistent usage totals, and provider implementations that do not use the callable adapter.
- German claim-safety tests for causal, effect, significance, diagnostic, and recommendation wording across every returned text field; matching output-PII tests in both locales.
- Tests that confirm model_tier, locale, claim permissions, and evidence-pack version are authoritative rather than caller-forgeable fields.

## Verification And Scope

The focused command
python3 -m unittest tests.test_model_provider_v2 tests.test_evidence_pack_v2 tests.test_evidence_analyst_v2
passed: 22 tests. Passing tests do not close the defects above.

This review makes no claim about scientific validity, calibration, psychological
validity, causal validity, or effectiveness. It covers only the six requested files
and the behavior they exercise.

## Phase 5 Decision

**HOLD for Phase 5 provider/evidence-pack integration.** The default-off provider
control is present, but the mutable-pack authority bypass, raw-text/PII leakage
paths, treatment leakage through derived evidence, and incomplete claim/output
validation should be closed before Phase 5 proceeds. This decision is only for
Phase 5 and is not a production approval or a claim of scientific validity.
