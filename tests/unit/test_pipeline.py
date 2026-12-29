from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from rsvp_agent.agent.conversation import ConversationService
from rsvp_agent.agent.llm_client import OpenAILLMClient
from rsvp_agent.agent.schemas import LLMResponse, RSVPUpdate
from rsvp_agent.persistence.message_processing import (
    MessageAlreadyClaimedError,
    SQLiteMessageProcessingStore,
)
from rsvp_agent.persistence.outbound import SQLiteOutbox, send_pending
from rsvp_agent.rsvp_logic.event_config import EventConfig, EventDay
from rsvp_agent.rsvp_logic.guest_record import GuestRecord
from rsvp_agent.rsvp_logic.rules import apply_rsvp_update


class Repo:
    def __init__(self):
        self.guest = GuestRecord(name="Demo", phone="+31612345678")
        self.history = []

    def get_by_phone(self, phone):
        return self.guest

    def get_recent(self, phone, limit=3):
        return []

    def update(self, guest):
        self.guest = guest

    def append(self, phone, role, content, message_sid=None):
        self.history.append((role, content))


class LLM:
    def interpret(self, system_prompt, context):
        assert "phone" not in context["guest"]
        return LLMResponse(
            interpretation="yes",
            proposed_update=RSVPUpdate(attendance={"fri": "yes"}, hotel_needed="yes"),
            attendance_clarification_needed=False,
            reply_draft="UNSAFE",
        )


@pytest.fixture
def pipeline(tmp_path):
    repo = Repo()
    store = SQLiteMessageProcessingStore(tmp_path / "state.db")
    outbox = SQLiteOutbox(tmp_path / "state.db")
    event = EventConfig(
        event_id="demo",
        name="Demo",
        days=[EventDay(id="fri", name="Friday", day_number=1)],
    )
    return (
        repo,
        store,
        outbox,
        ConversationService(repo, repo, LLM(), store, event, "prompt", outbox),
    )


def test_turn_and_delivery(pipeline):
    repo, _store, outbox, service = pipeline
    result = service.process_message(repo.guest.phone, "yes", "SM1")
    assert result.guest.hotel_needed == "yes"
    assert "UNSAFE" not in result.reply
    assert len(repo.history) == 1
    with pytest.raises(MessageAlreadyClaimedError):
        service.process_message(repo.guest.phone, "yes", "SM1")
    assert send_pending(outbox, SimpleNamespace(send=lambda *a, **k: "SM2"))
    outbox.delivery("SM2", "delivered", repo)
    outbox.delivery("SM2", "delivered", repo)
    assert len(repo.history) == 2


def test_failure(pipeline):
    repo, _store, outbox, service = pipeline

    def fail(guest):
        raise RuntimeError("write failed")

    repo.update = fail
    with pytest.raises(RuntimeError):
        service.process_message(repo.guest.phone, "yes", "SM1")
    assert outbox.take() is None
    assert not repo.history


def test_atomic_claim(tmp_path):
    store = SQLiteMessageProcessingStore(tmp_path / "state.db")

    def claim(_):
        try:
            store.claim("SM1")
            return True
        except MessageAlreadyClaimedError:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(claim, range(20))) == 1
    with pytest.raises(MessageAlreadyClaimedError):
        SQLiteMessageProcessingStore(tmp_path / "state.db").claim("SM1")


def test_clear(pipeline):
    repo, _, _, service = pipeline
    guest = repo.guest.model_copy(update={"plus_ones": 2})
    assert (
        apply_rsvp_update(
            guest, RSVPUpdate(clear_fields=["plus_ones"]), service.event
        ).plus_ones
        is None
    )


def test_openai_adapter():
    response = LLM().interpret("", {"guest": {}})
    choice = SimpleNamespace(
        finish_reason="stop",
        message=SimpleNamespace(content=response.model_dump_json()),
    )
    client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=lambda **kw: SimpleNamespace(choices=[choice])
            )
        )
    )
    assert OpenAILLMClient("", "fake", client).interpret("prompt", {}) == response
