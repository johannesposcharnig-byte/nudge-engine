# V2 Input Adapters And Case Builder

## Status

Implemented on `codex/individual-nudge-agentic-core` as an additive V2 boundary.
The V1 analysis API is not yet routed through these adapters.

## Purpose

The adapter layer converts heterogeneous, pseudonymized input into one isolated
`BehavioralCase` per person. It performs data normalization and validation only.
It does not infer barriers, beliefs, personality or nudge recommendations.

## Supported Inputs

- CSV text or file
- JSON text, object or list
- already parsed API objects
- structured free-text observations
- XLSX files when the optional `openpyxl` dependency is installed

Excel support is implemented but not enabled in the current dependency-free
local environment. Without `openpyxl`, the adapter fails with an explicit error
and recommends CSV or JSON rather than silently degrading the data.

## Privacy Boundary

Adapters accept only pseudonymous `subject_id` values beginning with `sub_`.
Direct identity fields such as name, email, phone, customer ID, user ID, CRM ID
or address are rejected. Raw free text is security-scanned but is not retained
inside a normalized case. The adapter stores only a keyed HMAC reference and
requires a local secret; an unkeyed content hash is not used.

Raw customer data must first pass through the existing PII pseudonymization and
vault boundary. The adapter layer must never be used to bypass the vault.

## SourceConfig

Every source has an explicit mapping:

- `source_id`
- `source_type`
- `timestamp_field`
- one or more `value_fields`
- `event_type_field` or `default_event_type`
- optional journey step, unit and treatment-time fields
- source confidence, validation status and evidence level
- default timezone
- explicit value types

The adapter does not guess important field semantics. Ambiguous, missing or
contradictory mappings fail closed.

Example:

```python
from src.input_adapters import SourceConfig, adapt_csv_file

config = SourceConfig(
    source_id="onboarding_events",
    source_type="journey_event",
    timestamp_field="event_time",
    event_type_field="event_type",
    value_fields=("step", "completed"),
    journey_step_field="step",
    field_types={"step": "string", "completed": "boolean"},
    default_timezone="Europe/Vienna",
)

source = adapt_csv_file("pseudonymized_events.csv", config)
```

Do not point this example at raw customer exports containing direct identity.

## Case Builder Behavior

The Case Builder:

- groups observations by `subject_id`;
- combines multiple sources for the same person;
- keeps different people fully isolated;
- determines the actual observation window chronologically;
- generates a non-identifying label such as `Profile P-4711`;
- preserves source provenance and audit lineage;
- asks for target behavior instead of inventing one;
- asks for missing consent and BrandProfile information;
- flags possible duplicate cross-source observations;
- rechecks Security & Integrity Gate status and source identity.

A possible duplicate is not silently removed. The result becomes
`review_required` until the conflict is resolved.

## Manual Text Observations

An operator may provide a statement such as "The user abandoned step 3 three
times." The raw text remains outside the Behavioral Case. A keyed reference
enters the system as low-level, `draft` source evidence so a later local,
redacted evidence-pack step can resolve it under an explicit trust boundary.
The statement is not automatically considered verified telemetry and cannot
become a psychological fact merely because it is written in natural language.

`adapt_text_observation()` therefore requires a local `secret_key` of at least
32 characters. Production must obtain that key from managed secrets storage;
it must never be committed. The adapter does not itself implement a quarantine
store. It records `external_quarantine_required=true`, so the caller must own
that separate protected storage boundary.

Generic source mappings reject common unstructured prose fields such as
`text`, `note`, `message`, `ticket_text` and `transcript`. These fields must use
the protected text path rather than being copied into `value`.

## Security Controls

Before adaptation, the layer checks:

- prompt injection and governance-bypass attempts;
- secret or PII exposure;
- direct identity fields;
- malformed timestamps;
- unsafe source status;
- out-of-range normalized signals;
- non-finite numeric values;
- inconsistent source/provenance identities.

Missing identity lifecycle status defaults to `unknown`, not `active`, and
creates a clarification question before test approval or outreach.

The Case Builder repeats the security status check so that a manually created
`NormalizedSource` cannot bypass the adapter gate.

## Current Limits

- No automatic raw-identity mapping is performed in V2 adapters.
- XLSX requires optional `openpyxl` installation.
- Product and journey metadata currently use the same explicit source mapping;
  dedicated metadata schemas come in a later phase.
- The layer does not yet detect behavioral patterns or hypotheses.
- V2 cases are not yet connected to `POST /analyze` or the dashboard.
