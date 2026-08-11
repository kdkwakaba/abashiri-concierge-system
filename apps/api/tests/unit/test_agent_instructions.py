import pytest
from abashiri.agents.food import FoodAgent
from abashiri.agents.instruction_loader import load_instruction
from abashiri.agents.local_guide import LocalGuideAgent
from abashiri.agents.mobility import MobilityAgent
from abashiri.agents.weather_safety import WeatherSafetyAgent


@pytest.mark.parametrize(
    ("agent", "expected_role"),
    [
        (FoodAgent(), "食事制約"),
        (LocalGuideAgent(), "地域案内"),
        (MobilityAgent(), "移動条件"),
        (WeatherSafetyAgent(), "気象・安全"),
    ],
)
def test_specialist_agent_loads_packaged_instructions(
    agent: object, expected_role: str
) -> None:
    assert expected_role in agent.instructions  # type: ignore[attr-defined]


def test_concierge_instruction_is_packaged() -> None:
    assert "構造化" in load_instruction("concierge")