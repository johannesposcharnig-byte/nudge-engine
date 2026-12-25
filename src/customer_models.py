"""Governed registry for customer models used by Nudge Engine V2.

The registry separates behavioral hypothesis frameworks from measured
psychological signals and prohibited inferences. Registration does not make a
model or a claim scientifically valid.
"""

from __future__ import annotations

from dataclasses import dataclass


MODEL_STATUSES = {
    "active_hypothesis_framework",
    "measured_signal_only",
    "research_candidate",
    "reference_only",
    "prohibited_inference",
}
DECISION_SCOPES = {"individual_nudge", "product_fit_segment"}
MODEL_CLAIM_TYPES = {"behavioral_hypothesis", "data_inferred"}


@dataclass(frozen=True)
class CustomerModelDefinition:
    model_id: str
    name: str
    purpose: str
    status: str
    permitted_measurement_modes: tuple[str, ...]
    permitted_scopes: tuple[str, ...]
    permitted_claim_types: tuple[str, ...]
    ranking_contribution_cap: float
    requires_explicit_consent: bool
    governance_review_required: bool
    licensing_status: str
    source_records: tuple[str, ...]
    allowed_uses: tuple[str, ...]
    blocked_uses: tuple[str, ...]

    def __post_init__(self) -> None:
        if self.status not in MODEL_STATUSES:
            raise ValueError(f"Unsupported customer model status: {self.status}")
        if not 0.0 <= self.ranking_contribution_cap <= 0.10:
            raise ValueError("Customer model ranking cap must be between 0.0 and 0.10.")
        if not self.source_records:
            raise ValueError("Every customer model requires at least one source record.")
        if not set(self.permitted_scopes).issubset(DECISION_SCOPES):
            raise ValueError("Customer model contains an unsupported decision scope.")
        if not set(self.permitted_claim_types).issubset(MODEL_CLAIM_TYPES):
            raise ValueError("Customer model contains an unsupported claim type.")


@dataclass(frozen=True)
class CustomerModelUseDecision:
    model_id: str
    allowed: bool
    status: str
    blockers: tuple[str, ...]
    allowed_claim_type: str | None
    ranking_contribution_cap: float
    human_review_required: bool


CUSTOMER_MODEL_REGISTRY: dict[str, CustomerModelDefinition] = {
    "com_b": CustomerModelDefinition(
        model_id="com_b",
        name="COM-B",
        purpose="Structure hypotheses about capability, opportunity and motivation barriers.",
        status="active_hypothesis_framework",
        permitted_measurement_modes=("evidence_based_hypothesis",),
        permitted_scopes=("individual_nudge", "product_fit_segment"),
        permitted_claim_types=("behavioral_hypothesis",),
        ranking_contribution_cap=0.0,
        requires_explicit_consent=False,
        governance_review_required=True,
        licensing_status="framework_citation_required",
        source_records=("https://doi.org/10.1186/1748-5908-6-42",),
        allowed_uses=(
            "organize barrier hypotheses",
            "identify missing evidence",
            "map hypotheses to candidate intervention functions",
        ),
        blocked_uses=(
            "claim that a barrier is observed without supporting case evidence",
            "diagnose a person",
            "approve an intervention without evidence and governance review",
        ),
    ),
    "tipi_big_five": CustomerModelDefinition(
        model_id="tipi_big_five",
        name="Ten-Item Personality Inventory",
        purpose="Provide a brief, consented self-report Big Five signal.",
        status="measured_signal_only",
        permitted_measurement_modes=("validated_questionnaire",),
        permitted_scopes=("individual_nudge",),
        permitted_claim_types=("behavioral_hypothesis",),
        ranking_contribution_cap=0.10,
        requires_explicit_consent=True,
        governance_review_required=True,
        licensing_status="author_permits_use; preserve instrument provenance",
        source_records=(
            "https://gosling.psy.utexas.edu/scales-weve-developed/ten-item-personality-measure-tipi/",
            "https://doi.org/10.1016/S0092-6566(03)00046-1",
        ),
        allowed_uses=(
            "optional hypothesis generation from complete self-report responses",
            "candidate moderator for a separately governed experiment",
        ),
        blocked_uses=(
            "infer scores from tickets, clicks, text or journey events",
            "standalone strategy approval",
            "personality diagnosis or vulnerability targeting",
        ),
    ),
    "ipip_big_five": CustomerModelDefinition(
        model_id="ipip_big_five",
        name="International Personality Item Pool Big Five scales",
        purpose="Candidate public-domain questionnaire family for later measured traits.",
        status="research_candidate",
        permitted_measurement_modes=("validated_questionnaire",),
        permitted_scopes=("individual_nudge",),
        permitted_claim_types=("behavioral_hypothesis",),
        ranking_contribution_cap=0.10,
        requires_explicit_consent=True,
        governance_review_required=True,
        licensing_status="public_domain_items; exact scale and translation still require review",
        source_records=(
            "https://www.ipip.ori.org/",
            "https://doi.org/10.1016/j.jrp.2005.08.007",
        ),
        allowed_uses=("future validated questionnaire option after instrument selection",),
        blocked_uses=(
            "runtime use before scale, language, norms and scoring are versioned",
            "infer scores from behavioral traces",
        ),
    ),
    "regulatory_focus": CustomerModelDefinition(
        model_id="regulatory_focus",
        name="Regulatory Focus",
        purpose="Research promotion/prevention fit for gain and prevention-oriented framing.",
        status="research_candidate",
        permitted_measurement_modes=("validated_questionnaire", "controlled_experiment"),
        permitted_scopes=("individual_nudge",),
        permitted_claim_types=("behavioral_hypothesis",),
        ranking_contribution_cap=0.10,
        requires_explicit_consent=True,
        governance_review_required=True,
        licensing_status="instrument and implementation rights require review before activation",
        source_records=(
            "https://www.columbia.edu/cu/psychology/higgins/papers/higginsetal2001.pdf",
            "https://doi.org/10.1016/j.jcps.2013.11.004",
        ),
        allowed_uses=("design a gain-versus-prevention framing experiment",),
        blocked_uses=(
            "infer a stable orientation from sparse customer traces",
            "automatically route gain or loss framing before local validation",
        ),
    ),
    "zukunftsinstitut_lifestyles": CustomerModelDefinition(
        model_id="zukunftsinstitut_lifestyles",
        name="Zukunftsinstitut Lebensstile",
        purpose="Reference a market-level lifestyle typology for future product-fit research.",
        status="reference_only",
        permitted_measurement_modes=("licensed_segment_research",),
        permitted_scopes=("product_fit_segment",),
        permitted_claim_types=("behavioral_hypothesis",),
        ranking_contribution_cap=0.0,
        requires_explicit_consent=False,
        governance_review_required=True,
        licensing_status="proprietary publication and assignment method; license review required",
        source_records=(
            "https://www.zukunftsinstitut.de/zukunftsthemen/lebensstile-eine-neue-sicht-auf-kunden-und-ihre-beduerfnisse",
        ),
        allowed_uses=("future segment-level product-fit research with licensed data",),
        blocked_uses=(
            "individual Nudge Engine routing",
            "assign a lifestyle from tickets or product events",
        ),
    ),
    "inferred_big_five_from_digital_traces": CustomerModelDefinition(
        model_id="inferred_big_five_from_digital_traces",
        name="Big Five inferred from digital traces",
        purpose="Record an explicitly prohibited V2 inference path.",
        status="prohibited_inference",
        permitted_measurement_modes=(),
        permitted_scopes=(),
        permitted_claim_types=(),
        ranking_contribution_cap=0.0,
        requires_explicit_consent=True,
        governance_review_required=True,
        licensing_status="not_applicable",
        source_records=(
            "https://doi.org/10.1073/pnas.1218772110",
            "https://doi.org/10.1037/bul0000430",
        ),
        allowed_uses=("research risk reference only",),
        blocked_uses=(
            "derive personality from support tickets, clicks, text or usage telemetry",
            "psychological targeting",
            "strategy ranking or content personalization",
        ),
    ),
}


def get_customer_model(model_id: str) -> CustomerModelDefinition:
    try:
        return CUSTOMER_MODEL_REGISTRY[model_id]
    except KeyError as exc:
        raise ValueError(f"Unknown customer model: {model_id}") from exc


def evaluate_customer_model_use(
    model_id: str,
    *,
    measurement_mode: str,
    decision_scope: str,
    claim_type: str,
    consent: bool,
    ranking_contribution: float = 0.0,
) -> CustomerModelUseDecision:
    """Return a fail-closed decision for a requested customer-model use."""

    model = get_customer_model(model_id)
    blockers: list[str] = []

    if decision_scope not in DECISION_SCOPES:
        blockers.append("unsupported_decision_scope")
    if model.status in {"research_candidate", "reference_only", "prohibited_inference"}:
        blockers.append(f"model_status_{model.status}")
    if measurement_mode not in model.permitted_measurement_modes:
        blockers.append("measurement_mode_not_permitted")
    if decision_scope not in model.permitted_scopes:
        blockers.append("decision_scope_not_permitted")
    if claim_type not in model.permitted_claim_types:
        blockers.append("claim_type_not_permitted")
    if model.requires_explicit_consent and consent is not True:
        blockers.append("explicit_consent_required")
    if not isinstance(ranking_contribution, (int, float)) or isinstance(ranking_contribution, bool):
        blockers.append("invalid_ranking_contribution")
    elif ranking_contribution < 0.0 or ranking_contribution > model.ranking_contribution_cap:
        blockers.append("ranking_contribution_exceeds_cap")

    return CustomerModelUseDecision(
        model_id=model_id,
        allowed=not blockers,
        status=model.status,
        blockers=tuple(dict.fromkeys(blockers)),
        allowed_claim_type=claim_type if not blockers else None,
        ranking_contribution_cap=model.ranking_contribution_cap,
        human_review_required=model.governance_review_required,
    )
