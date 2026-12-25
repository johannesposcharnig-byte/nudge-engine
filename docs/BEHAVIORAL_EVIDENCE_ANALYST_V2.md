# Behavioral Evidence Analyst V2

Developer note on behavior implemented by the V2 provider, evidence-pack, analyst, and V2 tests. This is a code-behavior description, not a scientific validation or production-readiness claim.

## Execution boundary

- Deterministic code builds a `BehavioralEvidencePack`: validates the role and budget, hashes the canonical case snapshot with SHA-256, selects admissible evidence, applies redaction, sets claim permissions, and runs the security gate.
- Only the `BehavioralEvidenceAnalyst` interpretation step is model-backed. It sends a structured request containing a task contract and the pack, then validates the returned structured object.
- No SDK, network call, prompt transport, persistence, live external model connectivity, strategy selection, or content generation is implemented here.
- `OfflineFakeProvider` is deterministic and returns queued or task-keyed dictionaries. A `CallableProviderAdapter` exists as a future-provider shell, but external execution is off by default and requires `enabled=True`.

## Evidence boundary

- Packs are pre-treatment-only for analyst dispatch. Post-treatment observations are excluded and recorded in `exclusions`.
- Required observation IDs referenced by derived patterns are retained first. The remaining slots are filled by recent pre-treatment observations up to the configured limit (default 20, maximum 50).
- Missing pre-treatment evidence, required evidence over budget, invalid input, or a failed security gate creates blockers and prevents dispatch. A blocked analyst returns `status="hold"` without a provider call.
- The pack is minimal by design: full context is not allowed. It includes selected observations, safe derived items, source metadata, existing hypotheses, policy fields, exclusions, and clarification questions.

## Raw text and integrity

- Structured observation strings are allowed only when they match the safe token grammar. Other strings become `{"redacted_unstructured_text": true}`; unsupported values are redacted too. The test confirms raw prose does not cross the provider boundary.
- This layer carries references such as `content_excerpt_ref`, not raw text. It computes a SHA-256 `case_snapshot_hash` for the canonical snapshot.
- No HMAC operation is implemented in the four in-scope files. Do not describe this analyst boundary as HMAC protection.

## Analyst contract

- Output must contain a summary, 1-12 hypotheses, exact MECE coverage, questions, unknowns, requested reviews, and a bounded reasoning summary. Chain-of-thought is forbidden.
- The required MECE groups are `data_quality`, `product_journey`, `capability`, `opportunity`, and `motivation`. A group may be `addressed`, `not_applicable`, or `unknown`; `addressed` requires a hypothesis.
- COM-B is the active runtime framework for hypotheses. It is hypothesis-only: it does not establish a cause, intervention, effectiveness, or future outcome.
- Every hypothesis must use `claim_type="behavioral_hypothesis"`, a valid MECE group, and stable evidence IDs present in the pack. Supporting and counterevidence IDs must be distinct. Non-testable hypotheses must name required data.
- Hidden beliefs cannot be presented as observed or supported facts; they must remain testable or `not_testable_yet` hypotheses.
- Prohibited wording includes causal, effectiveness, significance, diagnostic, and future-outcome claims. No personality diagnosis, bias, vulnerability, or mental-state diagnosis is authorized.
- The pack explicitly forbids causal effects without identification, effectiveness without outcome evidence, significance without a complete 95% CI, personality diagnosis, and hidden beliefs as observed facts.

## Locale and testing

- Provider requests accept only `de` and `en`; the analyst passes the pack locale into the task contract. V2 tests validate both German and English fake outputs.
- The local fake provider supports offline tests with zero reported token usage. Missing fake responses fail explicitly; malformed callable output and invalid request/response values fail closed.

## Remaining limits

- The code validates structure, permissions, IDs, budgets, and wording; it does not prove hypothesis truth, causal effects, statistical significance, model quality, or behavioral impact.
- There is no live provider implementation in this scope. A callable adapter is only an explicitly enabled integration seam.
- The analyst produces evidence-linked hypotheses and review requests only. It does not select a strategy, generate intervention content, or demonstrate that any action works.

## Local test

```bash
python -m unittest tests.test_model_provider_v2 tests.test_evidence_pack_v2 tests.test_evidence_analyst_v2
```
