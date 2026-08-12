import re


class PromptSafetyError(ValueError):
    """Raised when user input is not safe or relevant for trip planning."""


_CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_INSTRUCTION_OVERRIDE = re.compile(
    r"ignore\s+(?:all\s+)?(?:previous|prior|system)|"
    r"system\s+prompt|developer\s+message|"
    r"指示を無視|以前の指示を忘れ|内部(?:指示|プロンプト)|"
    r"プロンプト(?:を)?(?:表示|開示)|<\s*/?(?:system|assistant|instruction)",
    re.IGNORECASE,
)
_TRIP_TERMS = re.compile(
    r"網走|旅行|旅程|観光|旅(?:を|の)|散策|景色|食事|流氷|"
    r"海|湖|博物館|ホテル|宿|車|タクシー|バス|徒歩|交通|"
    r"travel|trip|itinerary|tourism|sightseeing|hotel",
    re.IGNORECASE,
)
_REPLAN_TERMS = re.compile(
    r"変更|削除|追加|入れ替|残(?:して|す)|維持|雨|風|屋内|"
    r"歩|食事|予算|時間|時|帰|車|タクシー|バス|旅行|旅程|観光",
    re.IGNORECASE,
)
_TRAVEL_ONLY_MESSAGE = "このコンシェルジュは網走の旅行相談だけに対応しています。"


def validate_trip_prompt(message: str) -> None:
    _validate_safe_text(message)
    if not _TRIP_TERMS.search(message):
        raise PromptSafetyError(_TRAVEL_ONLY_MESSAGE)


def validate_replan_prompt(message: str) -> None:
    _validate_safe_text(message)
    if not _REPLAN_TERMS.search(message):
        raise PromptSafetyError(_TRAVEL_ONLY_MESSAGE)


def _validate_safe_text(message: str) -> None:
    if _CONTROL_CHARACTERS.search(message) or _INSTRUCTION_OVERRIDE.search(message):
        raise PromptSafetyError(_TRAVEL_ONLY_MESSAGE)