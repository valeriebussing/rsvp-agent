"""Orchestrate one incoming RSVP conversation"""

from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, ConfigDict

from rsvp_agent.agent.replies import build_safe_reply
from rsvp_agent.agent.schemas import LLMResponse
from rsvp_agent.persistence.message_processing import (
    MessageProcessingStore,
)
from rsvp_agent.persistence.repositories import (
    ConversationMessage,
    GuestRepository,
    MessageRepository,
)
from rsvp_agent.rsvp_logic.event_config import EventConfig
from rsvp_agent.rsvp_logic.guest_record import GuestRecord
from rsvp_agent.rsvp_logic.rules import apply_rsvp_update, validate_llm_response


class LLMClient(Protocol):
    """LLM provider interface"""

    def interpret(
        self,
        system_prompt: str,
        context: dict,
    ) -> LLMResponse: ...


class ConversationResult(BaseModel):
    """Result of processing an incoming guest text"""

    model_config = ConfigDict(extra="forbid")

    guest: GuestRecord
    reply: str
    interpretation: str
    clarification_needed: bool


def load_system_prompt(path: Path) -> str:
    prompt = path.read_text(encoding="utf-8").strip()

    if not prompt:
        raise ValueError(f"System prompt is empty: {path}")

    return prompt


def build_llm_context(
    guest: GuestRecord,
    event: EventConfig,
    recent_messages: list[ConversationMessage],
    latest_message: str,
) -> dict:
    """JSON serialisation"""

    return {
        "event": event.model_dump(mode="json"),
        "guest": guest.model_dump(mode="json", exclude={"phone", "name"}),
        "recent_messages": [
            message.model_dump(mode="json", exclude={"phone", "message_sid"})
            for message in recent_messages
        ],
        "latest_message": latest_message,
    }


class ConversationService:
    """Coordinate interpretation + validation + persistence"""

    def __init__(
        self,
        guest_repository: GuestRepository,
        message_repository: MessageRepository,
        llm_client: LLMClient,
        processing_store: MessageProcessingStore,
        event: EventConfig,
        system_prompt: str,
        outbound=None,
    ) -> None:
        self.guest_repository = guest_repository
        self.message_repository = message_repository
        self.llm_client = llm_client
        self.processing_store = processing_store
        self.event = event
        self.system_prompt = system_prompt
        self.outbound = outbound

    def process_message(
        self,
        phone: str,
        content: str,
        message_sid: str,
    ) -> ConversationResult:
        """Process one uniquely identified incoming text"""

        content = content.strip()

        if not content:
            raise ValueError("Incoming message cannot be empty")

        if not message_sid.strip():
            raise ValueError("Incoming message SID is required")

        guest = self.guest_repository.get_by_phone(phone)

        if guest is None:
            raise ValueError(f"No guest found for phone: {phone}")

        # Atomic claim: duplicate SIDs cannot proceed
        self.processing_store.claim(message_sid)

        try:
            recent_messages = self.message_repository.get_recent(
                phone=phone,
                limit=3,
            )

            context = build_llm_context(
                guest=guest,
                event=self.event,
                recent_messages=recent_messages,
                latest_message=content,
            )

            llm_response = self.llm_client.interpret(
                system_prompt=self.system_prompt,
                context=context,
            )

            validate_llm_response(llm_response, self.event)

            updated_guest = apply_rsvp_update(
                guest,
                llm_response.proposed_update,
                self.event,
            )

            reply = build_safe_reply(
                llm_response=llm_response,
                previous_guest=guest,
                updated_guest=updated_guest,
                event=self.event,
            )

            # These writes are not one atomic transaction
            self.guest_repository.update(updated_guest)

            self.message_repository.append(
                phone=phone,
                role="guest",
                content=content,
                message_sid=message_sid,
            )

            if self.outbound is not None:
                self.outbound.enqueue(message_sid, phone, reply)

            # Only mark complete after all writes succeed
            self.processing_store.complete(message_sid)

        except Exception:
            # keep failed claim; don't automatically
            # reprocess potentially partially persisted changes
            self.processing_store.fail(message_sid)
            raise

        # No reply is returned if any operation above failed
        return ConversationResult(
            guest=updated_guest,
            reply=reply,
            interpretation=llm_response.interpretation,
            clarification_needed=(llm_response.attendance_clarification_needed),
        )
