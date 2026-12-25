# V2 Baseline

## Purpose

This document freezes the verified starting point for the individual-level,
agentic Nudge Engine v2. It prevents the target architecture from being
confused with capabilities that already exist in the runtime.

Baseline date: `2026-09-16`

## Repository Checkpoint

- Repository: `nudge-engine`
- Base branch: `main`
- V2 development branch: `codex/individual-nudge-agentic-core`
- Base commit: `760cf4d` (`checkpoint: strengthen guarded local prototype`)
- Remote: `https://github.com/johannesposcharnig-byte/nudge-engine.git`

The V2 branch is additive. Existing V1 entry points and tests remain the
compatibility baseline until a separately approved migration changes them.

## Verified Baseline

The following checks passed before V2 specification work began:

```bash
PYTHONPYCACHEPREFIX=/tmp/nudge_engine_pycache \
  python3 -m unittest discover -s tests -p 'test_*.py'
```

Result: `158 tests`, all passing.

```bash
PYTHONPYCACHEPREFIX=/tmp/nudge_engine_pycache \
  python3 -m compileall src tests scripts
```

Result: passed.

```bash
node --check dashboard/app.js
```

Result: passed.

The sample report JSON also passed structural validation.

## What V1 Actually Does

V1 is a local, deterministic, governance-oriented prototype. It can:

- validate a constrained activation-data contract;
- run security and PII checks;
- pseudonymize identity into `subject_id`;
- create generic MECE hypotheses;
- calculate an A/B mean difference and confidence interval when the required
  treatment, control and numeric outcome data are present;
- score registered heuristics and behavioral methods using rules;
- rank row-level action candidates with a deterministic reward function;
- retain `no_action` as a safe alternative;
- create experiment-design guidance when effect evidence is insufficient;
- generate result-quality, reporting and audit-lineage objects;
- expose the local flow through an API and a static dashboard;
- require governed identity resolution for outreach export.

## What V1 Does Not Do

V1 does not yet:

- use model-backed AI agents for behavioral interpretation;
- reconstruct an individual behavioral history across heterogeneous sources;
- distinguish robustly between current state and long-term tendency;
- infer hidden beliefs as facts;
- produce calibrated individual response probabilities for nudges;
- learn a validated individual treatment effect without suitable outcome data;
- generate three high-quality content variants through a real Content Agent;
- let an independent Behavioral Decision Reviewer select a test candidate;
- autonomously execute a nudge;
- provide production authentication, authorization, encrypted vault storage,
  monitoring or enterprise audit retention.

The existing classes called agents are deterministic Python reviewers. This is
not a defect in the safety core, but it is not the agentic target architecture.

## Data Safety Baseline

The following local artifacts must remain outside Git:

- `.DS_Store`
- caches and virtual environments
- `vault/` and PII payloads
- raw customer data
- local reports and outreach exports
- logs containing customer or operational data

Raw PII must not enter model context, ordinary reports, dashboard payloads or
normal audit-lineage output.

## Baseline Acceptance Rule

Every V2 change must preserve the V1 baseline unless the migration plan for
that change explicitly replaces it. A phase is not accepted merely because its
new tests pass; the complete regression suite, compile check and relevant
security checks must also pass.

## Current V2 Status

At this checkpoint V2 consists of specifications only. The following target
documents define what may be implemented next:

- `PRODUCT_VISION_V2.md`
- `BEHAVIORAL_CASE_SPEC.md`
- `AGENT_AUTHORITY_V2.md`
- `MATHEMATICAL_DECISION_MODEL_V2.md`
- `MIGRATION_PLAN_V2.md`

No target capability in those documents should be described as implemented
until the corresponding code, tests and acceptance evidence exist.
