"""Orchestrate one incoming RSVP conversation"""

from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, ConfigDict

from rsvp_agent.agent.schemas import LLMResponse
from rsvp_agent.persistence.repositories import (
    ConversationMessage,
    GuestRepository,
    MessageRepository,
)
from rsvp_agent.persistence.message_processing import (
    MessageProcessingStore,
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
        "guest": guest.model_dump(mode="json"),
        "recent_messages": [
            message.model_dump(mode="json") for message in recent_messages
        ],
        "latest_message": latest_message,
    }


def build_safe_reply(
    llm_response: LLMResponse,
    previous_guest: GuestRecord,
    updated_guest: GuestRecord,
    event: EventConfig,
) -> str:
    """Build a factual RSVP reply from Python-validated state
    rather than blindly trusting LLM draft as factual
    confirmation
    """

    update = llm_response.proposed_update
    statements: list[str] = []
    questions: list[str] = []

    # Confirm only attendance changes actually applied
    for day in event.days:
        before = previous_guest.attendance.get(day.id, "unknown")
        after = updated_guest.attendance.get(day.id, "unknown")

        if before != after and day.id in update.attendance:
            if after == "yes":
                statements.append(f"You're attending {day.name}.")
            elif after == "no":
                statements.append(f"You're not attending {day.name}.")

    if (
        update.plus_ones is not None
        and previous_guest.plus_ones != updated_guest.plus_ones
    ):
        count = updated_guest.plus_ones
        if count == 0:
            statements.append("You're not bringing additional guests.")
        elif count == 1:
            statements.append("You're bringing one additional guest.")
        else:
            statements.append(f"You're bringing {count} additional guests.")

    if (
        update.food_allergies is not None
        and previous_guest.food_allergies != updated_guest.food_allergies
    ):
        if updated_guest.food_allergies.lower() == "none":
            statements.append("You have no reported food allergies.")
        else:
            statements.append(
                f"Your reported food allergies are: {updated_guest.food_allergies}."
            )

    if (
        update.hotel_needed is not None
        and previous_guest.hotel_needed != updated_guest.hotel_needed
    ):
        if updated_guest.hotel_needed == "yes":
            statements.append("You've requested hotel accommodation.")
        elif updated_guest.hotel_needed == "no":
            statements.append("You don't need hotel accommodation.")

    # Never turn ambiguous attendance into a confirmation
    unknown_days = [
        day.name
        for day in event.days
        if updated_guest.attendance.get(day.id, "unknown") == "unknown"
    ]

    if llm_response.attendance_clarification_needed:
        days = ", ".join(unknown_days) or "the event days"
        questions.append(f"Could you clarify which days you'll attend ({days})?")
    elif unknown_days:
        questions.append(
            "Could you confirm whether you'll attend " + ", ".join(unknown_days) + "?"
        )

    # Ask for additional details only when at least one day
    # is confirmed and no attendance clarification is pending
    attending = any(
        updated_guest.attendance.get(day.id, "unknown") == "yes" for day in event.days
    )

    if attending and not questions:
        required = event.required_fields

        if "plus_ones" in required and updated_guest.plus_ones is None:
            questions.append("Will you bring any additional guests?")
        elif "food_allergies" in required and updated_guest.food_allergies is None:
            questions.append("Do you have any food allergies?")
        elif "hotel_needed" in required and updated_guest.hotel_needed == "unknown":
            questions.append("Will you need hotel accommodation?")

    if not statements and not questions:
        if updated_guest.rsvp_status == "complete":
            return "Thanks! Your RSVP details are complete."
        if updated_guest.rsvp_status == "declined":
            return "Thanks for letting us know."
        return "Thanks! Could you share your RSVP details?"

    return " ".join(["Thanks!", *statements, *questions])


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
    ) -> None:
        self.guest_repository = guest_repository
        self.message_repository = message_repository
        self.llm_client = llm_client
        self.processing_store = processing_store
        self.event = event
        self.system_prompt = system_prompt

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

            self.message_repository.append(
                phone=phone,
                role="assistant",
                content=reply,
            )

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
