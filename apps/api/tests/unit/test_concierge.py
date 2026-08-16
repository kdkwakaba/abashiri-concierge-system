import pytest
from abashiri.agents.concierge import (
    Concierge,
    FoundryConnectionError,
    _FoundryExtractedConditions,
)
from abashiri.agents.framework import AgentFrameworkRunner
from abashiri.domain.models import TravelerProfile, TravelMode, WalkingLoad


def test_extract_uses_agent_framework(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}

    def fake_run_structured(**kwargs: object) -> _FoundryExtractedConditions:
        captured.update(kwargs)
        return _FoundryExtractedConditions(
            travel_modes=[TravelMode.TRANSIT, TravelMode.WALK],
            profile=TravelerProfile.FIRST_VISIT,
            interests={"view"},
            start_hour=10,
            end_hour=18,
            budget_yen=5000,
            departure_location="網走駅",
            adults=2,
            children=1,
            adult_age_range="50代前半",
        )

    monkeypatch.setenv("AZURE_FOUNDRY_ENDPOINT", "https://example.services.ai.azure.com/openai/v1/responses")
    monkeypatch.setenv("AZURE_FOUNDRY_MODEL_DEPLOYMENT", "abashiri-chat")
    monkeypatch.setattr(AgentFrameworkRunner, "run_structured", fake_run_structured)

    conditions = Concierge().extract("車なしで景色を見て18時までに戻りたいです")

    assert captured["name"] == "abashiri_concierge"
    assert "構造化" in captured["instructions"]
    assert captured["message"] == "車なしで景色を見て18時までに戻りたいです"
    assert captured["response_format"] is _FoundryExtractedConditions
    assert conditions.start_hour == 10
    assert conditions.end_hour == 18
    assert conditions.travel_month is None
    assert conditions.travel_days is None
    assert conditions.interests == {"view"}
    assert conditions.departure_location == "網走駅"
    assert conditions.adults == 2
    assert conditions.children == 1


def test_foundry_response_schema_does_not_use_unique_items() -> None:
    properties = _FoundryExtractedConditions.model_json_schema()["properties"]
    assert all(
        "uniqueItems" not in properties[property_name]
        for property_name in ("travel_modes", "interests", "avoided_meal_tags")
    )


def test_foundry_empty_travel_modes_fall_back_to_the_prompt_transport_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_run_structured(**_: object) -> _FoundryExtractedConditions:
        return _FoundryExtractedConditions(travel_modes=[])

    monkeypatch.setenv("AZURE_FOUNDRY_ENDPOINT", "https://example.services.ai.azure.com/openai/v1/responses")
    monkeypatch.setenv("AZURE_FOUNDRY_MODEL_DEPLOYMENT", "abashiri-chat")
    monkeypatch.setattr(AgentFrameworkRunner, "run_structured", fake_run_structured)

    conditions = Concierge().extract("車は使いません。景色を見たいです")

    assert conditions.travel_modes == {TravelMode.WALK, TravelMode.TRANSIT}


def test_rule_extraction_reads_departure_and_party() -> None:
    conditions = Concierge._extract_with_rules(
        "北見駅から20代前半の学生4人と小学生の子ども2人で景色を見たいです"
    )

    assert conditions.departure_location == "北見駅"
    assert conditions.adults == 4
    assert conditions.adult_age_range == "20代前半"
    assert conditions.children == 2
    assert conditions.child_age_range == "小学生"


def test_rule_extraction_reads_season_and_stay_duration() -> None:
    conditions = Concierge._extract_with_rules("冬に網走へ2泊3日で行きます")

    assert conditions.travel_month == 2
    assert conditions.travel_days == 3


def test_rule_extraction_reads_a_short_walking_preference() -> None:
    conditions = Concierge._extract_with_rules("あまり歩けないので、歩く距離を短くしてください")

    assert conditions.walking_load is WalkingLoad.SHORT


def test_rule_extraction_reads_changed_start_and_return_times() -> None:
    conditions = Concierge._extract_with_rules("出発を11時に変更して、19時に戻りたいです")

    assert conditions.start_hour == 11
    assert conditions.end_hour == 19


def test_rule_extraction_distinguishes_requested_and_avoided_seafood() -> None:
    requested = Concierge._extract_with_rules("食事を海鮮に変更してください")
    avoided = Concierge._extract_with_rules("海鮮は避けてください")

    assert requested.required_meal_tags == {"seafood"}
    assert requested.avoided_meal_tags == set()
    assert requested.replace_meal_preferences
    assert avoided.avoided_meal_tags == {"seafood"}


def test_rule_extraction_reads_a_specific_dish_preference() -> None:
    conditions = Concierge._extract_with_rules("ランチをラーメンに変更してください")

    assert conditions.requested_meal_terms == {"ラーメン"}
    assert conditions.replace_meal_preferences


def test_rule_extraction_normalizes_dish_name_variants() -> None:
    conditions = Concierge._extract_with_rules("ランチはお寿司がいいです")

    assert conditions.requested_meal_terms == {"寿司"}


@pytest.mark.parametrize(
    ("message", "period"),
    [
        ("お昼ご飯を肉料理に変更してください", "lunch"),
        ("夕飯を肉料理に変更してください", "dinner"),
        ("夜ご飯を肉料理に変更してください", "dinner"),
    ],
)
def test_rule_extraction_normalizes_meal_period_variants(message: str, period: str) -> None:
    conditions = Concierge._extract_with_rules(message)

    assert {meal_period.value for meal_period in conditions.requested_meal_periods} == {period}
    assert conditions.replace_meal_preferences


def test_extract_raises_when_configured_foundry_call_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_run_structured(**_: object) -> None:
        raise OSError("network unavailable")

    monkeypatch.setenv("AZURE_FOUNDRY_ENDPOINT", "https://example.services.ai.azure.com/openai/v1/responses")
    monkeypatch.setenv("AZURE_FOUNDRY_MODEL_DEPLOYMENT", "abashiri-chat")
    monkeypatch.setattr(AgentFrameworkRunner, "run_structured", fail_run_structured)

    with pytest.raises(FoundryConnectionError, match="Foundry condition extraction failed"):
        Concierge().extract("景色を見たいです")