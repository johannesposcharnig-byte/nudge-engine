from __future__ import annotations

import unittest

from src.model_provider import (
    MAX_OUTPUT_TOKENS,
    CallableProviderAdapter,
    ExternalExecutionDisabledError,
    FakeProviderError,
    MalformedProviderOutputError,
    OfflineFakeProvider,
    StructuredModelRequest,
    StructuredModelResponse,
    UsageMetadata,
    ValidationError,
)


def request(**changes: object) -> StructuredModelRequest:
    values: dict[str, object] = {
        "task_id": "task-1",
        "role": "analyst",
        "model_tier": "small",
        "locale": "en",
        "evidence_pack": {"signal": "observed"},
        "output_schema": {"type": "object"},
        "max_output_tokens": 256,
    }
    values.update(changes)
    return StructuredModelRequest(**values)


class ModelProviderV2Tests(unittest.TestCase):
    def test_request_validation_and_immutability(self) -> None:
        with self.assertRaises(ValidationError):
            request(task_id="")
        with self.assertRaises(ValidationError):
            request(locale="fr")
        with self.assertRaises(ValidationError):
            request(model_tier="medium")
        with self.assertRaises(ValidationError):
            request(evidence_pack=[])
        with self.assertRaises(TypeError):
            request().evidence_pack["new"] = "value"

    def test_offline_fake_is_deterministic(self) -> None:
        provider = OfflineFakeProvider(responses=[{"label": "safe"}])
        response = provider.generate_structured(request())
        self.assertEqual(response.structured_output, {"label": "safe"})
        self.assertEqual(response.provider, "offline-fake")
        self.assertEqual(response.usage.total_tokens, 0)

    def test_offline_fake_supports_keyed_and_rejects_missing_output(self) -> None:
        provider = OfflineFakeProvider(keyed_responses={"task-1": {"ok": True}})
        self.assertEqual(provider.generate_structured(request()).structured_output, {"ok": True})
        with self.assertRaises(FakeProviderError):
            OfflineFakeProvider().generate_structured(request())

    def test_callable_is_disabled_by_default(self) -> None:
        adapter = CallableProviderAdapter(lambda _: {"ok": True})
        with self.assertRaises(ExternalExecutionDisabledError):
            adapter.generate_structured(request())

    def test_enabled_callable_receives_request_and_returns_structured_output(self) -> None:
        seen: list[StructuredModelRequest] = []

        def generate(payload: StructuredModelRequest) -> dict[str, object]:
            seen.append(payload)
            return {"decision": "continue"}

        response = CallableProviderAdapter(generate, enabled=True).generate_structured(request())
        self.assertEqual(seen, [request()])
        self.assertEqual(response.structured_output, {"decision": "continue"})

    def test_malformed_provider_response_fails_closed(self) -> None:
        with self.assertRaises(MalformedProviderOutputError):
            CallableProviderAdapter(lambda _: ["not", "structured"], enabled=True).generate_structured(request())  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            StructuredModelResponse("p", "m", {"ok": True}, "stop", {"total_tokens": -1})  # type: ignore[arg-type]

    def test_usage_and_token_bounds_are_validated(self) -> None:
        with self.assertRaises(ValidationError):
            request(max_output_tokens=0)
        with self.assertRaises(ValidationError):
            request(max_output_tokens=MAX_OUTPUT_TOKENS + 1)
        with self.assertRaises(ValidationError):
            UsageMetadata(output_tokens=-1)
        with self.assertRaises(ValidationError):
            UsageMetadata(total_tokens=True)
        with self.assertRaisesRegex(ValidationError, "must equal"):
            UsageMetadata(input_tokens=2, output_tokens=3, total_tokens=4)

    def test_non_json_mutable_values_are_rejected_at_provider_boundary(self) -> None:
        with self.assertRaisesRegex(ValidationError, "JSON-safe"):
            request(evidence_pack={"unsafe": {"mutable"}})
        with self.assertRaisesRegex(ValidationError, "JSON-safe"):
            StructuredModelResponse("p", "m", {"unsafe": bytearray(b"x")}, "stop", UsageMetadata())


if __name__ == "__main__":
    unittest.main()
