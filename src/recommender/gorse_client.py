"""Small, authenticated Gorse REST client with bounded retries."""

from __future__ import annotations

import json
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

from ..pii_vault import analytics_rows_are_pii_safe


class GorseError(RuntimeError):
    """A Gorse request failed; response bodies and credentials are never exposed."""


_PAYLOAD_FIELDS = frozenset({
    "UserId", "ItemId", "Labels", "Categories", "IsHidden", "Timestamp",
    "FeedbackType", "Value", "Comment",
})
_BULK_SIZE = 500


class GorseClient:
    def __init__(self, base_url: str, api_key: str, *, timeout_s: float = 10.0, retries: int = 3) -> None:
        url = urlsplit(base_url)
        if (url.scheme != "https" and not (url.scheme == "http" and url.hostname in {
            "localhost", "127.0.0.1",
        })) or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError("Gorse base_url must be HTTPS or local HTTP without credentials")
        if not api_key:
            raise ValueError("GORSE_API_KEY is required")
        if timeout_s <= 0 or retries < 0:
            raise ValueError("timeout_s must be positive and retries nonnegative")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout_s = timeout_s
        self.retries = retries

    def _request(self, method: str, path: str, payload: object | None = None,
                 *, version_2: bool = False) -> object:
        data = None if payload is None else json.dumps(payload, separators=(",", ":")).encode("utf-8")
        headers = {"X-API-Key": self.api_key, "Accept": "application/json"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        if version_2:
            headers["X-API-Version"] = "2"
        request = Request(self.base_url + path, data=data, headers=headers, method=method)
        for attempt in range(self.retries + 1):
            try:
                with urlopen(request, timeout=self.timeout_s) as response:
                    body = response.read()
                    if not body:
                        return None
                    try:
                        return json.loads(body)
                    except json.JSONDecodeError:
                        if path == "/api/health/ready":
                            return body.decode("utf-8", errors="replace")
                        raise GorseError(f"Gorse {method} returned invalid JSON") from None
            except HTTPError as exc:
                if attempt == self.retries or exc.code < 500:
                    raise GorseError(f"Gorse {method} failed (HTTP {exc.code})") from None
            except (URLError, TimeoutError, OSError) as exc:
                if attempt == self.retries:
                    raise GorseError(f"Gorse {method} transport failure ({type(exc).__name__})") from None
            time.sleep((0.5, 1.0, 2.0)[min(attempt, 2)] * 2 ** max(0, attempt - 2))
        raise AssertionError("unreachable")

    @staticmethod
    def _validated(rows: list[dict], required: set[str]) -> list[dict]:
        for row in rows:
            if not isinstance(row, dict) or set(row) != required or row.keys() - _PAYLOAD_FIELDS:
                raise ValueError("invalid_gorse_payload")
            if row.get("Comment") != "":
                raise ValueError("Gorse Comment must be empty")
            if not analytics_rows_are_pii_safe([row]):
                raise ValueError("PII in Gorse payload")
            if "UserId" in row:
                GorseClient._validate_user_id(row["UserId"])
        return rows

    @staticmethod
    def _validate_user_id(user_id: str) -> None:
        if not isinstance(user_id, str) or not re.fullmatch(r"sub_[0-9a-f]{16}", user_id):
            raise ValueError("Gorse UserId must be a stable pseudonymous subject_id")

    def ready(self) -> bool:
        try:
            result = self._request("GET", "/api/health/ready")
            return bool(result["Ready"]) if isinstance(result, dict) and "Ready" in result else True
        except GorseError:
            return False

    def upsert_users(self, users: list[dict]) -> int:
        rows = self._validated(users, {"UserId", "Labels", "Comment"})
        for start in range(0, len(rows), _BULK_SIZE):
            self._request("POST", "/api/users", rows[start:start + _BULK_SIZE])
        return len(rows)

    def upsert_items(self, items: list[dict]) -> int:
        rows = self._validated(items, {"ItemId", "IsHidden", "Categories", "Labels", "Timestamp", "Comment"})
        for start in range(0, len(rows), _BULK_SIZE):
            self._request("POST", "/api/items", rows[start:start + _BULK_SIZE])
        return len(rows)

    def hide_item(self, item_id: str) -> None:
        self._request("PATCH", f"/api/item/{quote(item_id, safe='')}", {"IsHidden": True})

    def upsert_feedback(self, feedback: list[dict]) -> int:
        rows = self._validated(feedback, {"FeedbackType", "UserId", "ItemId", "Value", "Timestamp", "Comment"})
        for start in range(0, len(rows), _BULK_SIZE):
            self._request("PUT", "/api/feedback", rows[start:start + _BULK_SIZE])
        return len(rows)

    def recommend(self, user_id: str, *, n: int,
                  categories: list[str] | None = None) -> list[tuple[str, float | None]]:
        self._validate_user_id(user_id)
        if n <= 0:
            raise ValueError("n must be positive")
        params = {"n": n}
        if categories:
            if len(categories) != 1:
                raise ValueError("Gorse recommendation accepts one target category")
            params["category"] = categories[0]
        path = f"/api/recommend/{quote(user_id, safe='')}?{urlencode(params)}"
        response = self._request("GET", path, version_2=True)
        if not isinstance(response, list):
            raise GorseError("Gorse recommendation response is not a list")
        result = []
        for item in response:
            if isinstance(item, str):
                result.append((item, None))
            elif isinstance(item, dict) and isinstance(item.get("Id"), str):
                result.append((item["Id"], float(item["Score"]) if item.get("Score") is not None else None))
            else:
                raise GorseError("Gorse recommendation item has invalid shape")
        return result[:n]

    def list_user_feedback(self, user_id: str) -> list[dict]:
        self._validate_user_id(user_id)
        response = self._request("GET", f"/api/user/{quote(user_id, safe='')}/feedback")
        if isinstance(response, list):
            return response
        if isinstance(response, dict) and isinstance(response.get("Feedback"), list):
            return response["Feedback"]
        raise GorseError("Gorse feedback response has invalid shape")

    def user_has_feedback(self, user_id: str) -> bool:
        return bool(self.list_user_feedback(user_id))

    def delete_feedback(self, user_id: str, item_id: str) -> None:
        self._validate_user_id(user_id)
        self._request("DELETE", f"/api/feedback/{quote(user_id, safe='')}/{quote(item_id, safe='')}")

    def delete_user(self, user_id: str) -> None:
        self._validate_user_id(user_id)
        self._request("DELETE", f"/api/user/{quote(user_id, safe='')}")
