import json

import pytest
from abashiri.agents.concierge import Concierge, FoundryConnectionError


class _FoundryResponse:
    def __init__(self, body: dict[str, object]) -> None:
        self._body = body

    def __enter__(self) -> "_FoundryResponse":
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def read(self, _: int = -1) -> bytes:
        return json.dumps(self._body).encode()


def test_extract_uses_foundry_responses_api(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}

    def fake_urlopen(request: object, timeout: int) -> _FoundryResponse:
        captured["url"] = request.full_url  # type: ignore[attr-defined]
        captured["body"] = json.loads(request.data)  # type: ignore[attr-defined]
        captured["headers"] = dict(request.header_items())  # type: ignore[attr-defined]
        captured["timeout"] = timeout
        return _FoundryResponse(
            {
                "output": [
                    {
                        "content": [
                            {
                                "text": json.dumps(
                                    {
                                        "travel_modes": ["transit", "walk"],
                                        "profile": "first_visit",
                                        "interests": ["view"],
                                        "avoided_meal_tags": [],
                                        "start_hour": 10,
                                        "end_hour": 18,
                                        "budget_yen": 5000,
                                        "departure_location": "網走駅",
                                        "adults": 2,
                                        "children": 1,
                                        "adult_age_range": "50代前半",
                                        "child_age_range": None,
                                    }
                                )
                            }
                        ]
                    }
                ]
            }
        )

    monkeypatch.setenv("AZURE_FOUNDRY_ENDPOINT", "https://example.services.ai.azure.com/openai/v1/responses")
    monkeypatch.setenv("AZURE_FOUNDRY_MODEL_DEPLOYMENT", "abashiri-chat")
    monkeypatch.setattr(Concierge, "_foundry_access_token", staticmethod(lambda: "test-token"))
    monkeypatch.setattr("abashiri.agents.concierge.urlopen", fake_urlopen)

    conditions = Concierge().extract("車なしで景色を見て18時までに戻りたいです")

    assert captured["url"] == "https://example.services.ai.azure.com/openai/v1/responses"
    assert captured["headers"] == {
        "Content-type": "application/json",
        "Authorization": "Bearer test-token",
    }
    assert captured["body"] == {
        "model": "abashiri-chat",
        "input": [
            {
                "role": "system",
                "content": [
                    {
                        "type": "input_text",
                        "text": (
                            "Extract the user's travel conditions. Use only the values "
                            "allowed by the response schema. Use null for unavailable "
                            "numeric values and empty arrays for unavailable lists. "
                            "Express hours in local 24-hour time. Extract a named "
                            "departure location when given; otherwise use null. Count "
                                "adults and children separately. Express age ranges in "
                                "Japanese, for example 20代前半 and 小学生; never return "
                                "English age-range labels."
                        ),
                    }
                ],
            },
            {
                "role": "user",
                "content": [
                    {"type": "input_text", "text": "車なしで景色を見て18時までに戻りたいです"}
                ],
            },
        ],
        "text": {
            "format": {
                "type": "json_schema",
                "name": "travel_conditions",
                "schema": {
                    "type": "object",
                    "properties": {
                        "travel_modes": {
                            "type": "array",
                            "items": {"type": "string", "enum": ["walk", "transit", "taxi", "car"]},
                        },
                        "profile": {
                            "type": "string",
                            "enum": ["first_visit", "revisitor", "local"],
                        },
                        "interests": {"type": "array", "items": {"type": "string"}},
                        "avoided_meal_tags": {"type": "array", "items": {"type": "string"}},
                        "start_hour": {"type": ["integer", "null"], "minimum": 0, "maximum": 23},
                        "end_hour": {"type": ["integer", "null"], "minimum": 0, "maximum": 23},
                        "budget_yen": {"type": ["integer", "null"], "minimum": 0},
                        "departure_location": {"type": ["string", "null"]},
                        "adults": {"type": "integer", "minimum": 0},
                        "children": {"type": "integer", "minimum": 0},
                        "adult_age_range": {"type": ["string", "null"]},
                        "child_age_range": {"type": ["string", "null"]},
                    },
                    "required": [
                        "travel_modes",
                        "profile",
                        "interests",
                        "avoided_meal_tags",
                        "start_hour",
                        "end_hour",
                        "budget_yen",
                        "departure_location",
                        "adults",
                        "children",
                        "adult_age_range",
                        "child_age_range",
                    ],
                    "additionalProperties": False,
                },
                "strict": True,
            }
        },
    }
    assert captured["timeout"] == 10
    assert conditions.start_hour == 10
    assert conditions.end_hour == 18
    assert conditions.interests == {"view"}
    assert conditions.departure_location == "網走駅"
    assert conditions.adults == 2
    assert conditions.children == 1


def test_rule_extraction_reads_departure_and_party() -> None:
    conditions = Concierge._extract_with_rules(
        "北見駅から20代前半の学生4人と小学生の子ども2人で景色を見たいです"
    )

    assert conditions.departure_location == "北見駅"
    assert conditions.adults == 4
    assert conditions.adult_age_range == "20代前半"
    assert conditions.children == 2
    assert conditions.child_age_range == "小学生"


def test_extract_raises_when_configured_foundry_call_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_urlopen(_: object, timeout: int) -> None:
        raise OSError("network unavailable")

    monkeypatch.setenv("AZURE_FOUNDRY_ENDPOINT", "https://example.services.ai.azure.com/openai/v1/responses")
    monkeypatch.setenv("AZURE_FOUNDRY_MODEL_DEPLOYMENT", "abashiri-chat")
    monkeypatch.setattr(Concierge, "_foundry_access_token", staticmethod(lambda: "test-token"))
    monkeypatch.setattr("abashiri.agents.concierge.urlopen", fail_urlopen)

    with pytest.raises(FoundryConnectionError, match="Foundry condition extraction failed"):
        Concierge().extract("景色を見たいです")