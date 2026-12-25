# V2 Code Review - 2026-09-16

## Scope And Result

Reviewed `src/domain_v2.py`, `src/schemas_v2.py`, `src/input_adapters.py`,
`src/case_builder.py`, `src/behavioral_math.py`, `src/pattern_detection.py`,
`src/behavioral_state.py`, and the V2 tests in `tests/test_domain_v2.py`,
`tests/test_behavioral_math_v2.py`, and `tests/test_input_adapters_v2.py`.

The V2 test suite passes: 47 tests, all passing. No code was changed by this
review. High-severity defects were found, so the passing suite is not sufficient
for advancing the migration boundary.

The formulas in `behavioral_math.py` and the state/tendency derivations are
implemented expert priors and exploratory indices. This review makes no claim
of scientific validity, calibration, psychological validity, causal validity,
or effect validity for them.

## Confirmed Defects

Findings are ordered by severity.

### High: Treatment and post-treatment observations can drive pre-decision patterns

`src/domain_v2.py:230` validates that `pre_or_post_treatment` is one of the
allowed labels, but it does not enforce a decision-time eligibility policy.
`src/pattern_detection.py:28` iterates over every case observation and
`src/pattern_detection.py:52` scores all classified observations without
excluding `treatment` or `post`. The resulting patterns are then consumed by
`src/behavioral_state.py:53` and `src/behavioral_state.py:65` for current-state
derivation.

This permits an intervention outcome, or an event after treatment, to become
supporting evidence for the pattern and state used to decide behavior. It is
temporal leakage and violates the stated boundary that post-treatment data must
not silently become a pre-treatment feature. A direct probe with two explicit
`post` abandonment events returned one repeated-abandonment pattern.

Required remediation: define and enforce an explicit eligibility mode. For
pre-intervention reasoning, exclude `treatment` and `post` and decide separately
whether `unknown` is admissible. Add tests for post-only, mixed pre/post, and
post completion cases, including state and tendency derivation.

### High: Missing identity status is treated as active

`src/case_builder.py:123` defaults an omitted identity status to `"active"`.
That value is copied into the case at `src/case_builder.py:151`, while
`src/domain_v2.py:627` only blocks approval when the stored value is not
`"active"`. The case schema has no `unknown` identity status to represent an
unverified lifecycle state.

Consequently, a case with granted consent but no identity-lifecycle evidence can
look eligible for `approved_for_test`, even if the subject is deleted or
expired in the system of record. This is an unsafe privacy and outreach default:
absence of deletion evidence is not evidence of an active identity.

Required remediation: represent missing identity status as an explicit hold or
unknown state, ask for lifecycle confirmation, and make approval impossible
until the status is positively verified as active. Add a test for granted
consent with omitted identity status and an approval attempt.

### High: Raw free text crosses the normalized evidence boundary with incomplete PII protection

`src/input_adapters.py:291` places the supplied text directly into the
observation value, and `src/input_adapters.py:185` preserves that value in the
normalized observation. The adapter's direct-field check at
`src/input_adapters.py:354` only examines top-level field names. The available
PII scan is primarily email/phone pattern matching at `src/security.py:286`,
while the domain boundary similarly scans email/phone values at
`src/domain_v2.py:131` and direct PII-like keys at
`src/domain_v2.py:121`.

Names, addresses, account references, and other identifying content in free text
can therefore be retained in `NormalizedSource` and then in a case without a
reliable block. A probe using `"Alice Smith says the checkout is confusing."`
was accepted and retained verbatim. This is especially problematic because the
documented contract calls for an excerpt reference rather than unnecessary raw
text. The existing test explicitly expects raw text in the value at
`tests/test_input_adapters_v2.py:79`, but does not establish a safe redaction
boundary.

Required remediation: either accept only vault-backed excerpt references, or
route free text through a tested redaction/quarantine boundary before it becomes
agent-visible evidence. Add coverage for names, addresses, nested identity
fields, identifiers embedded in prose, and adversarial Unicode/obfuscated
contact data. Do not treat a regex pass as proof that free text is PII-free.

### High: Frozen dataclasses do not make validated cases immutable

The domain classes are declared frozen, but `BehavioralCase` still exposes
mutable dictionaries and lists at `src/domain_v2.py:482`,
`src/domain_v2.py:483`, `src/domain_v2.py:484`, and
`src/domain_v2.py:493`. The constructor checks run only during construction.
`src/schemas_v2.py:24` serializes the current mutable object without a second
validation pass.

After a case passes validation, a caller can mutate `case.consent_state`, clear
`case.observations`, append cross-subject objects, or alter lineage and then
serialize or pass the case onward. A direct probe changed
`identity_status` to `deleted` and cleared observations on a validated case
without an exception. This bypasses the privacy, isolation, provenance, and
approval invariants that the constructor is intended to enforce.

Required remediation: use deeply immutable value objects/tuples and defensive
copies, or revalidate at every trust-boundary serialization/dispatch. Add
post-construction mutation tests for every mutable field and verify that the
serialized case cannot diverge from validated state.

### Medium: Evidence references are not checked against the case

`src/domain_v2.py:565` checks child subject IDs and `src/domain_v2.py:569`
checks object-ID uniqueness, but the case validator does not verify that pattern
support/counterevidence IDs, state evidence IDs, hypothesis evidence IDs, or
variant decision evidence IDs refer to actual observations or derived objects.
It also does not reject an observation ID appearing in both support and
contradiction lists.

A manually constructed or buggy derived object can therefore carry a positive
claim with fabricated or unrelated evidence references while still producing a
valid `BehavioralCase`. Add referential-integrity and disjointness checks, plus
tests for unknown, cross-type, duplicate, and cross-subject references.

## Design Risks

These are important migration risks or contract weaknesses, but are separated
from the confirmed runtime defects above.

### Medium: Approval fields do not fully enforce the intended governance contract

`src/domain_v2.py:397` requires consent for an eligible non-`no_action`
candidate, and `src/domain_v2.py:460` requires critic and governance approval
for an approved variant. There is no corresponding requirement that an active
candidate has an experiment requirement, that an approved variant has an
experiment reference, or that `human_review_required` is true before
`approve_for_test`. `src/domain_v2.py:627` checks consent and identity only at
the case level.

The structure can therefore encode `approved_for_test` with incomplete review
metadata. This is a governance-state design risk even though the state name
does not claim a proven effect. Make the approval predicate explicit and test
each required field.

### Medium: Claim and content permission fields are mostly unconstrained strings

`src/domain_v2.py:169` validates effect status but does not constrain
`support_status`, `causal_level`, or `transportability_status`. At
`src/domain_v2.py:417`, content checks only that labels and
`prohibited_language_check` are non-empty; it does not require a passed check or
validate `claim_permissions_used`. These fields can describe a safe review
without mechanically representing one. Add enumerations and enforce the
relationship between claim type, permission, content risk, and decision state.

### Medium: Pseudonymization is asserted by prefix, not by a verifiable identifier contract

`src/input_adapters.py:144` and `src/domain_v2.py:499` accept any non-empty
string beginning with `sub_`. This is weaker than proving that the value is a
vault-issued pseudonym and permits human-readable or otherwise identifying
suffixes. The boundary should validate an explicit format and, where possible,
bind the subject ID to a vault-issued namespace without exposing the mapping.

### Medium: Lineage schema hash is too weak to identify the input contract

`src/case_builder.py:185` builds the hash signature from only source type/event
type pairs and source IDs, and `src/case_builder.py:193` hashes that signature.
Changes to field mappings, timezone assumptions, value types, provenance
metadata, or source versions can leave the schema hash unchanged. This weakens
replay and audit conclusions. Hash the normalized mapping and relevant source
configuration, not just the observed event labels.

### Medium: Scoring behavior has unvalidated parameter and weighting assumptions

`src/behavioral_math.py:45` sets a contradiction penalty and
`src/behavioral_math.py:134` through `src/behavioral_math.py:167` combine
frequency, decay, confidence, and source diversity using fixed expert-prior
weights. Frequency is not temporally decayed in the same way as the other
components, and repeated `EvidencePoint` IDs are not rejected by
`src/behavioral_math.py:99`. These may be intentional exploratory choices, but
they require sensitivity analysis, duplicate handling, and outcome-based
calibration before any operational interpretation. They must not be described
as scientifically valid or probabilistic merely because the score is in [0, 1].

### Low: Case time-zone contract is descriptive rather than validated

`src/case_builder.py:146` stores the literal
`"source_timezones_preserved"` rather than an actual timezone identifier.
Individual timestamps retain offsets, but consumers expecting the declared
`AnalysisWindow.timezone` to be an IANA zone may misinterpret the window. Define
whether this field is metadata or a real timezone and validate accordingly.

## Test Gaps

The current tests cover happy-path normalization, basic PII email rejection,
consent questions, duplicate warnings, simple scoring, and explicit
abandonment. They do not cover the following migration-critical cases:

- Treatment leakage: `tests/test_behavioral_math_v2.py:162` tests later
  completion as counterevidence, but not `pre`, `treatment`, and `post`
  eligibility or mixed-phase cases.
- Identity lifecycle: `tests/test_input_adapters_v2.py:174` tests missing
  consent and brand profile, but not omitted identity status with granted
  consent or an approval attempt.
- Free-text privacy: `tests/test_input_adapters_v2.py:69` through
  `tests/test_input_adapters_v2.py:81` asserts raw text retention and
  `tests/test_input_adapters_v2.py:83` tests prompt injection, but there are no
  name, address, nested-key, encoded-identifier, or Unicode-obfuscation cases.
- Deep immutability and revalidation after mutation of `consent_state`,
  lineage, observations, patterns, candidates, variants, or evidence values.
- Referential integrity for pattern/state/hypothesis/variant evidence IDs and
  duplicate support-versus-contradiction membership.
- Malformed schema payloads: missing nested fields, wrong collection types,
  unknown fields, invalid enum values, and PII introduced during round-trip.
- Governance completeness: approved variants without an experiment reference,
  false `human_review_required`, missing claim permissions, failed prohibited
  language checks, and eligible active candidates with unknown effect evidence.
- Adapter edge cases: unhashable values at `src/input_adapters.py:139`,
  missing Excel sheets, duplicate headers, extra CSV columns, invalid config
  types, and numeric timestamps with ambiguous units.
- Mathematical edge cases: duplicate evidence IDs, all-zero source confidence,
  contradictory support lists, zero-weight configurations, and sensitivity to
  half-life/penalty changes.

## Release Recommendation

Hold the next migration phase that would connect V2 cases to strategy selection,
content approval, experiments, or outreach. Keep this layer available as an
isolated exploratory overlay, and advance only after the four high-severity
defects are remediated, the temporal/privacy/governance tests above are added,
and a focused migration review confirms that post-treatment evidence and
unverified identities cannot cross the decision boundary. This recommendation
is for the next migration phase, not a production approval.

## Second Review After Remediation

This is the second and final review round. It is limited to the remediations for
the four original high-severity findings in the specified V2 source and test
files. The focused suite passes: 53 tests in `tests/test_domain_v2.py`,
`tests/test_input_adapters_v2.py`, and `tests/test_behavioral_math_v2.py`.

### 1. Treatment and post-treatment evidence leakage: mitigated with residual risk

The detector now defaults to pre-treatment evidence only at
`src/pattern_detection.py:23` and excludes every observation outside the
admissible phases at `src/pattern_detection.py:38`. The post-only regression at
`tests/test_behavioral_math_v2.py:200` verifies that the default returns no
pattern, and the mixed-phase regression at
`tests/test_behavioral_math_v2.py:217` verifies that only the two pre-treatment
events contribute.

The original silent-leakage route is closed for default pre-decision use.
Residual risk remains because callers can explicitly include `treatment`,
`post`, or `unknown` through the public parameter validated at
`src/pattern_detection.py:29`. A focused probe confirmed that the same post-only
case returns zero patterns by default and one pattern when invoked with
`admissible_treatment_phases=("post",)`. Phase 5 providers must assign an
explicit phase to every observation, and the pre-decision provider/evidence-pack
interface must not expose or widen this override. Unlabeled `unknown` evidence
correctly fails closed under the default.

### 2. Unknown identity lifecycle: resolved

`unknown` is now a valid lifecycle value at `src/domain_v2.py:67`.
`src/case_builder.py:123` defaults missing lifecycle evidence to `unknown`, and
`src/case_builder.py:131` adds a clarification question instead of asserting an
active identity. Approval remains fail-closed because
`src/domain_v2.py:631` requires an explicitly active identity for
`approved_for_test`.

The regression at `tests/test_input_adapters_v2.py:227` confirms that granted
consent does not turn a missing lifecycle status into `active`. A focused
approval probe with `identity_status="unknown"` was rejected with the expected
verified-active error. The original unsafe default is closed.

### 3. Raw text and HMAC references: mitigated with residual risk

The dedicated text adapter now requires a local secret at
`src/input_adapters.py:279`, rejects an empty secret at
`src/input_adapters.py:284`, derives an HMAC-SHA-256 reference at
`src/input_adapters.py:291`, and puts only `excerpt_ref` and `content_hash` into
the observation at `src/input_adapters.py:301`. It marks raw text as not retained
at `src/input_adapters.py:309`. The tests at
`tests/test_input_adapters_v2.py:70`, `tests/test_input_adapters_v2.py:89`, and
`tests/test_input_adapters_v2.py:102` cover raw-text absence, a person name, and
the required secret. A focused probe also confirmed that the HMAC helper emits
only reference values.

Residual privacy risk remains in two routes. First, the generic adapter still
copies configured string fields into `value` at `src/input_adapters.py:156` and
`src/input_adapters.py:186`; a focused probe using a generic `note` field
retained `Alice Smith says checkout is confusing.` verbatim. Second, the secret
check only requires a non-empty string, so a one-character HMAC key was
accepted. The provenance statement
`raw_text_storage="quarantined_outside_behavioral_case"` at
`src/input_adapters.py:310` is also declarative; this function does not implement
the external quarantine store.

For Phase 5, providers must route unstructured prose exclusively through the
HMAC text adapter or supply already redacted structured evidence. They must not
map notes, tickets, messages, or similar prose through generic string
`value_fields`. The provider boundary must supply a managed, adequately strong
secret and must own any actual quarantine/storage contract. The evidence pack
must contain references only.

### 4. Revalidation of mutated nested structures: mitigated with residual risk

Serialization now converts the case to a payload and reconstructs it at
`src/schemas_v2.py:24` through `src/schemas_v2.py:29`, which reruns domain
invariants before returning data. Pattern detection independently performs the
same trust-boundary check at `src/pattern_detection.py:33`. The domain now also
rejects an empty observation list at `src/domain_v2.py:515`. The regression at
`tests/test_domain_v2.py:280` confirms that a mutated deleted identity and a
cleared observation list both fail serialization.

This closes the demonstrated serialization and detector paths, but it does not
make the object graph deeply immutable. `consent_state`, provenance, lineage,
and the child collections remain mutable at `src/domain_v2.py:482` through
`src/domain_v2.py:493`; a consumer that reads the object directly or calls
`dataclasses.asdict` itself can bypass the new schema helper. Test coverage also
samples only two mutation classes. Phase 5 evidence-pack generation must use
`behavioral_case_to_dict` or `behavioral_case_to_json` as its mandatory export
boundary and must not pass mutable case internals directly to a provider.

### Final Phase 5 Recommendation

Phase 5 provider/evidence-pack plumbing may proceed as a constrained migration
step. It must preserve the four controls above: pre-only default evidence,
fail-closed unknown identity lifecycle, reference-only unstructured text with a
managed HMAC secret, and mandatory schema revalidation at every provider/export
boundary. The generic raw-string route and direct mutable-object route must not
be used by Phase 5 plumbing.

This approval is limited to provider and evidence-pack integration work. It is
not approval for production, outreach, strategy execution, or autonomous
decisioning, and it makes no scientific-validity, calibration, causal, effect,
or psychological-validity claim for the expert-prior formulas. No additional
agent review loop is requested.
