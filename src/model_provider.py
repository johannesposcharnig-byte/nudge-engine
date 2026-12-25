"""Provider-neutral structured model interface for V2.

This module deliberately contains no SDK, network, prompt, or persistence code.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Callable, Mapping, Protocol


MAX_OUTPUT_TOKENS = 8192
SUPPORTED_LOCALES = frozenset({"de", "en"})
SUPPORTED_MODEL_TIERS = frozenset({"small", "strong"})


class ModelProviderError(Exception):
    """Base error for structured model provider failures."""


class ValidationError(ModelProviderError, ValueError):
    """Raised when a request or response value is invalid."""


class FakeProviderError(ModelProviderError):
    """Raised when an offline fake has no response available."""


class ExternalExecutionDisabledError(ModelProviderError):
    """Raised when the callable adapter is used without explicit enablement."""


class MalformedProviderOutputError(ModelProviderError):
    """Raised when a provider does not return the required structured shape."""


class _FrozenDict(dict[str, Any]):
    """A dict-shaped defensive copy that cannot be mutated after construction."""

    def __init__(self, values: Mapping[str, Any]) -> None:
        dict.__init__(self, {key: _freeze_value(value) for key, value in values.items()})

    def _immutable(self, *args: Any, **kwargs: Any) -> None:
        raise TypeError("value is immutable")

    __setitem__ = _immutable
    __delitem__ = _immutable
    clear = _immutable
    pop = _immutable
    popitem = _immutable
    setdefault = _immutable
    update = _immutable


def _freeze_value(value: Any) -> Any:
    if isinstance(value, dict):
        return _FrozenDict(value)
    if isinstance(value, list):
        return tuple(_freeze_value(item) for item in value)
    if isinstance(value, tuple):
        return tuple(_freeze_value(item) for item in value)
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float) and math.isfinite(value):
        return value
    raise ValidationError(f"structured values must be JSON-safe, got {type(value).__name__}")


def _require_text(name: str, value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{name} must be a non-empty string")
    return value


def _require_dict(name: str, value: Any) -> _FrozenDict:
    if not isinstance(value, dict):
        raise ValidationError(f"{name} must be a dict")
    return _FrozenDict(value)


@dataclass(frozen=True)
class StructuredModelRequest:
    task_id: str
    role: str
    model_tier: str
    locale: str
    evidence_pack: dict[str, Any]
    output_schema: dict[str, Any]
    max_output_tokens: int

    def __post_init__(self) -> None:
        _require_text("task_id", self.task_id)
        _require_text("role", self.role)
        if self.model_tier not in SUPPORTED_MODEL_TIERS:
            raise ValidationError("model_tier must be small or strong")
        if self.locale not in SUPPORTED_LOCALES:
            raise ValidationError("locale must be de or en")
        if isinstance(self.max_output_tokens, bool) or not isinstance(self.max_output_tokens, int):
            raise ValidationError("max_output_tokens must be an integer")
        if not 0 < self.max_output_tokens <= MAX_OUTPUT_TOKENS:
            raise ValidationError(
                f"max_output_tokens must be between 1 and {MAX_OUTPUT_TOKENS}"
            )
        object.__setattr__(self, "evidence_pack", _require_dict("evidence_pack", self.evidence_pack))
        object.__setattr__(self, "output_schema", _require_dict("output_schema", self.output_schema))


@dataclass(frozen=True)
class UsageMetadata:
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0

    def __post_init__(self) -> None:
        for name in ("input_tokens", "output_tokens", "total_tokens"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValidationError(f"{name} must be a non-negative integer")
        if self.total_tokens != self.input_tokens + self.output_tokens:
            raise ValidationError("total_tokens must equal input_tokens plus output_tokens")


@dataclass(frozen=True)
class StructuredModelResponse:
    provider: str
    model: str
    structured_output: dict[str, Any]
    finish_reason: str
    usage: UsageMetadata

    def __post_init__(self) -> None:
        _require_text("provider", self.provider)
        _require_text("model", self.model)
        _require_text("finish_reason", self.finish_reason)
        object.__setattr__(self, "structured_output", _require_dict("structured_output", self.structured_output))
        if not isinstance(self.usage, UsageMetadata):
            raise ValidationError("usage must be UsageMetadata")

    @property
    def usage_metadata(self) -> UsageMetadata:
        return self.usage


class StructuredModelProvider(Protocol):
    def generate_structured(self, request: StructuredModelRequest) -> StructuredModelResponse:
        """Generate one validated structured response."""


class OfflineFakeProvider:
    """Deterministic provider backed only by queued or task-keyed dictionaries."""

    def __init__(
        self,
        responses: list[dict[str, Any]] | tuple[dict[str, Any], ...] | None = None,
        keyed_responses: Mapping[str, dict[str, Any]] | None = None,
    ) -> None:
        if responses is not None and not isinstance(responses, (list, tuple)):
            raise ValidationError("responses must be a list or tuple")
        if keyed_responses is not None and not isinstance(keyed_responses, dict):
            raise ValidationError("keyed_responses must be a dict")
        self._queued = [_copy_structured(item) for item in (responses or ())]
        self._keyed = {key: _copy_structured(value) for key, value in (keyed_responses or {}).items()}

    def generate_structured(self, request: StructuredModelRequest) -> StructuredModelResponse:
        if not isinstance(request, StructuredModelRequest):
            raise ValidationError("request must be StructuredModelRequest")
        if request.task_id in self._keyed:
            output = self._keyed[request.task_id]
        elif self._queued:
            output = self._queued.pop(0)
        else:
            raise FakeProviderError(f"no offline response for task_id {request.task_id}")
        return StructuredModelResponse("offline-fake", request.model_tier, output, "stop", UsageMetadata())


class CallableProviderAdapter:
    """Future-provider shell; external execution requires explicit enablement."""

    def __init__(self, generate: Callable[[StructuredModelRequest], dict[str, Any]], *, enabled: bool = False) -> None:
        if not callable(generate):
            raise ValidationError("generate must be callable")
        self._generate = generate
        self._enabled = enabled

    def generate_structured(self, request: StructuredModelRequest) -> StructuredModelResponse:
        if not isinstance(request, StructuredModelRequest):
            raise ValidationError("request must be StructuredModelRequest")
        if not self._enabled:
            raise ExternalExecutionDisabledError("external execution is disabled")
        result = self._generate(request)
        if not isinstance(result, dict):
            raise MalformedProviderOutputError("callable must return a structured dict")
        return StructuredModelResponse("callable", request.model_tier, result, "stop", UsageMetadata())


def _copy_structured(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValidationError("structured response must be a dict")
    return dict(value)
