from collections.abc import Iterator

from abashiri.domain.models import ConversationResponse


def event_stream(response: ConversationResponse) -> Iterator[str]:
    yield "event: progress\ndata: 条件を整理しました\n\n"
    yield "event: progress\ndata: モックカタログを検索しました\n\n"
    yield f"event: itinerary\ndata: {response.model_dump_json()}\n\n"