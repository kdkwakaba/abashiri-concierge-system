from functools import cache
from importlib.resources import files


@cache
def load_instruction(agent_name: str) -> str:
    if not agent_name.replace("_", "").isalnum():
        raise ValueError(f"Invalid agent instruction name: {agent_name}")

    instruction = files("abashiri.agents.instructions").joinpath(f"{agent_name}.md")
    try:
        return instruction.read_text(encoding="utf-8")
    except FileNotFoundError as error:
        raise ValueError(f"Unknown agent instruction: {agent_name}") from error