from __future__ import annotations

import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from src.recommender.gorse_client import GorseClient, GorseError


class _Response:
    def __init__(self, value):
        self.body = io.BytesIO(json.dumps(value).encode())

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self.body.read()


class GorseClientTests(unittest.TestCase):
    def test_outbound_payload_schema_is_minimal(self) -> None:
        sent = []

        def fake_open(request, **_kwargs):
            sent.append((request.full_url, request.get_method(),
                         json.loads(request.data) if request.data else None,
                         dict(request.header_items())))
            return _Response([])

        client = GorseClient("http://127.0.0.1:8088", "secret")
        with patch("src.recommender.gorse_client.urlopen", side_effect=fake_open):
            client.upsert_users([{"UserId": "sub_1111111111111111", "Labels": {}, "Comment": ""}])
            client.upsert_items([{"ItemId": "merchant", "IsHidden": False,
                                  "Categories": ["kino"], "Labels": {},
                                  "Timestamp": "2026-10-10T00:00:00Z", "Comment": ""}])
            client.upsert_feedback([{"FeedbackType": "purchase", "UserId": "sub_1111111111111111",
                                     "ItemId": "merchant", "Value": 1.0,
                                     "Timestamp": "2026-10-10T00:00:00Z", "Comment": ""}])
            client.recommend("sub_1111111111111111", n=5, categories=["kino"])
        allowed = {"UserId", "ItemId", "Labels", "Categories", "IsHidden", "Timestamp",
                   "FeedbackType", "Value", "Comment"}
        for _url, _method, payload, headers in sent[:3]:
            self.assertEqual(headers["X-api-key"], "secret")
            for item in payload:
                self.assertLessEqual(set(item), allowed)
                self.assertEqual(item["Comment"], "")
        self.assertIn("category=kino", sent[3][0])
        self.assertNotIn("write-back-type", sent[3][0])
        self.assertEqual(sent[3][3]["X-api-version"], "2")
        with self.assertRaises(ValueError):
            client.upsert_users([{"UserId": "sub_1111111111111111", "Labels": {},
                                  "Comment": "email@example.org"}])

    def test_recommend_accepts_scored_and_unscored_responses(self) -> None:
        client = GorseClient("https://gorse.example.invalid", "secret")
        with patch("src.recommender.gorse_client.urlopen", return_value=_Response([{"Id": "m", "Score": 0.7}])):
            self.assertEqual(client.recommend("sub_1111111111111111", n=2), [("m", 0.7)])
        with patch("src.recommender.gorse_client.urlopen", return_value=_Response(["m"])):
            self.assertEqual(client.recommend("sub_1111111111111111", n=2), [("m", None)])
        with patch("src.recommender.gorse_client.urlopen", return_value=_Response({"Ready": False})):
            self.assertFalse(client.ready())

    def test_errors_never_expose_api_key(self) -> None:
        client = GorseClient("https://gorse.example.invalid", "private-secret", retries=0)
        error = HTTPError("https://gorse.example.invalid/api/users", 403, "denied", {}, None)
        with patch("src.recommender.gorse_client.urlopen", side_effect=error):
            with self.assertRaises(GorseError) as caught:
                client.upsert_users([{"UserId": "sub_1111111111111111", "Labels": {}, "Comment": ""}])
        self.assertNotIn("private-secret", str(caught.exception))

    def test_retries_are_bounded_and_erasure_uses_delete_endpoints(self) -> None:
        client = GorseClient("http://localhost:8088", "secret", retries=3)
        with (patch("src.recommender.gorse_client.urlopen",
                    side_effect=[URLError("offline"), URLError("offline"),
                                 URLError("offline"), _Response([])]) as opened,
              patch("src.recommender.gorse_client.time.sleep") as slept):
            self.assertEqual(client.list_user_feedback("sub_1111111111111111"), [])
        self.assertEqual(opened.call_count, 4)
        self.assertEqual([call.args[0] for call in slept.call_args_list], [0.5, 1.0, 2.0])
        paths = []

        def fake_open(request, **_kwargs):
            paths.append((request.get_method(), request.full_url))
            return _Response(None)

        with patch("src.recommender.gorse_client.urlopen", side_effect=fake_open):
            client.delete_feedback("sub_1111111111111111", "merchant_1")
            client.delete_user("sub_1111111111111111")
        self.assertEqual([method for method, _url in paths], ["DELETE", "DELETE"])
        self.assertIn("/api/feedback/sub_1111111111111111/merchant_1", paths[0][1])
        self.assertIn("/api/user/sub_1111111111111111", paths[1][1])


if __name__ == "__main__":
    unittest.main()
