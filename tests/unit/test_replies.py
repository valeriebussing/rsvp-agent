import pytest

from rsvp_agent.agent.replies import (
    REPLY_TEMPLATES,
    build_safe_reply,
    get_reply_templates,
)
from rsvp_agent.agent.schemas import LLMResponse, RSVPUpdate
from rsvp_agent.rsvp_logic.event_config import EventConfig, EventDay
from rsvp_agent.rsvp_logic.guest_record import GuestRecord
from rsvp_agent.rsvp_logic.rules import apply_rsvp_update


@pytest.fixture
def event() -> EventConfig:
    return EventConfig(
        event_id="test-event",
        name="Test Wedding",
        days=[
            EventDay(id="fri", name="Friday", day_number=1),
            EventDay(id="sat", name="Saturday", day_number=2),
        ],
    )


@pytest.fixture
def guest() -> GuestRecord:
    return GuestRecord(
        name="Amelia Bennett",
        phone="+31612345678",
    )


def make_response(
    update: RSVPUpdate,
    clarification_needed: bool = False,
) -> LLMResponse:
    return LLMResponse(
        interpretation="Test interpretation",
        proposed_update=update,
        attendance_clarification_needed=clarification_needed,
        reply_draft="UNTRUSTED LLM REPLY",
    )


@pytest.mark.parametrize(
    ("language", "expected"),
    [
        ("en", "Thanks!"),
        ("nl", "Bedankt!"),
        ("nl-NL", "Bedankt!"),
        ("fr", "Merci !"),
        ("es", "¡Gracias!"),
        ("es-MX", "¡Gracias!"),
        ("unsupported", "Thanks!"),
    ],
)
def test_reply_templates_select_correct_language(language, expected):
    assert get_reply_templates(language)["thanks"] == expected


def test_all_languages_have_the_same_template_keys():
    expected_keys = set(REPLY_TEMPLATES["en"])

    for templates in REPLY_TEMPLATES.values():
        assert set(templates) == expected_keys


@pytest.mark.parametrize("language", ["en", "nl", "fr", "es"])
def test_reply_uses_guest_language(guest, event, language):
    guest.language = language

    response = make_response(RSVPUpdate(attendance={"fri": "yes"}))

    updated_guest = apply_rsvp_update(
        guest,
        response.proposed_update,
        event,
    )

    reply = build_safe_reply(response, guest, updated_guest, event)

    templates = REPLY_TEMPLATES[language]

    assert reply.startswith(templates["thanks"])
    assert templates["attending"].format(day="Friday") in reply
    assert templates["ask_attendance"].format(days="Saturday") in reply


def test_reply_does_not_use_untrusted_llm_draft(guest, event):
    response = make_response(RSVPUpdate(attendance={"fri": "yes"}))

    updated_guest = apply_rsvp_update(
        guest,
        response.proposed_update,
        event,
    )

    reply = build_safe_reply(response, guest, updated_guest, event)

    assert response.reply_draft not in reply
    assert "You're attending Friday." in reply


def test_ambiguous_attendance_triggers_clarification(guest, event):
    response = make_response(
        RSVPUpdate(),
        clarification_needed=True,
    )

    updated_guest = apply_rsvp_update(
        guest,
        response.proposed_update,
        event,
    )

    reply = build_safe_reply(response, guest, updated_guest, event)

    assert "Could you confirm" in reply
    assert "Friday" in reply
    assert "Saturday" in reply
    assert "You're attending" not in reply


def test_declined_guest_receives_no_additional_questions(guest, event):
    response = make_response(RSVPUpdate(attendance={"fri": "no", "sat": "no"}))

    updated_guest = apply_rsvp_update(
        guest,
        response.proposed_update,
        event,
    )

    reply = build_safe_reply(response, guest, updated_guest, event)

    assert updated_guest.rsvp_status == "declined"
    assert "?" not in reply
    assert "We'll miss you" in reply


def test_complete_guest_receives_no_additional_questions(guest, event):
    response = make_response(
        RSVPUpdate(
            attendance={"fri": "yes", "sat": "no"},
            plus_ones=0,
            food_allergies="none",
            hotel_needed="no",
        )
    )

    updated_guest = apply_rsvp_update(
        guest,
        response.proposed_update,
        event,
    )

    reply = build_safe_reply(response, guest, updated_guest, event)

    assert updated_guest.rsvp_status == "complete"
    assert "Your RSVP details are complete." in reply
    assert "?" not in reply


def test_cleared_field_is_requested_again(guest, event):
    guest.attendance = {"fri": "yes", "sat": "no"}
    guest.plus_ones = 1
    guest.food_allergies = "none"
    guest.hotel_needed = "no"
    guest.rsvp_status = "complete"

    response = make_response(RSVPUpdate(clear_fields=["plus_ones"]))

    updated_guest = apply_rsvp_update(
        guest,
        response.proposed_update,
        event,
    )

    reply = build_safe_reply(response, guest, updated_guest, event)

    assert updated_guest.plus_ones is None
    assert updated_guest.rsvp_status == "pending"
    assert "Will you bring any additional guests?" in reply
