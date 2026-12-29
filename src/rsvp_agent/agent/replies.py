"""Construct localized RSVP replies from validated guest state"""

from rsvp_agent.agent.schemas import LLMResponse
from rsvp_agent.rsvp_logic.event_config import EventConfig
from rsvp_agent.rsvp_logic.guest_record import GuestRecord


REPLY_TEMPLATES = {
    "en": {
        "thanks": "Thanks!",
        "attending": "You're attending {day}.",
        "not_attending": "You're not attending {day}.",
        "plus_ones": "Number of additional guests: {count}.",
        "no_allergies": "You have no reported food allergies.",
        "allergies": "Your reported food allergies: {allergies}.",
        "hotel_yes": "You've requested hotel accommodation.",
        "hotel_no": "You don't need hotel accommodation.",
        "ask_attendance": "Could you confirm which of these days you'll attend: {days}?",
        "ask_plus_ones": "Will you bring any additional guests?",
        "ask_allergies": "Do you have any food allergies?",
        "ask_hotel": "Will you need hotel accommodation?",
        "complete": "Your RSVP details are complete.",
        "declined": "We'll miss you at the event.",
        "pending": "Could you share your remaining RSVP details?",
    },
    "nl": {
        "thanks": "Bedankt!",
        "attending": "Je bent aanwezig op {day}.",
        "not_attending": "Je bent niet aanwezig op {day}.",
        "plus_ones": "Aantal extra gasten: {count}.",
        "no_allergies": "Je hebt geen voedselallergieën gemeld.",
        "allergies": "Je gemelde voedselallergieën: {allergies}.",
        "hotel_yes": "Je hebt hotelaccommodatie aangevraagd.",
        "hotel_no": "Je hebt geen hotelaccommodatie nodig.",
        "ask_attendance": "Kun je aangeven op welke van deze dagen je aanwezig bent: {days}?",
        "ask_plus_ones": "Neem je extra gasten mee?",
        "ask_allergies": "Heb je voedselallergieën?",
        "ask_hotel": "Heb je hotelaccommodatie nodig?",
        "complete": "Je RSVP is compleet.",
        "declined": "We zullen je missen op het evenement.",
        "pending": "Kun je de overige RSVP-gegevens doorgeven?",
    },
    "fr": {
        "thanks": "Merci !",
        "attending": "Tu seras présent(e) le {day}.",
        "not_attending": "Tu ne seras pas présent(e) le {day}.",
        "plus_ones": "Nombre d'invités supplémentaires : {count}.",
        "no_allergies": "Tu n'as signalé aucune allergie alimentaire.",
        "allergies": "Allergies alimentaires signalées : {allergies}.",
        "hotel_yes": "Tu as demandé un hébergement à l'hôtel.",
        "hotel_no": "Tu n'as pas besoin d'hébergement à l'hôtel.",
        "ask_attendance": "Peux-tu préciser à quels jours tu participeras parmi les suivants : {days} ?",
        "ask_plus_ones": "Viendras-tu avec d'autres personnes ?",
        "ask_allergies": "As-tu des allergies alimentaires ?",
        "ask_hotel": "As-tu besoin d'un hébergement à l'hôtel ?",
        "complete": "Ta réponse à l'invitation est complète.",
        "declined": "Tu nous manqueras !",
        "pending": "Peux-tu nous communiquer les informations manquantes ?",
    },
    "es": {
        "thanks": "¡Gracias!",
        "attending": "Asistirás el {day}.",
        "not_attending": "No asistirás el {day}.",
        "plus_ones": "Número de invitados adicionales: {count}.",
        "no_allergies": "No has indicado ninguna alergia alimentaria.",
        "allergies": "Alergias alimentarias indicadas: {allergies}.",
        "hotel_yes": "Has solicitado alojamiento en un hotel.",
        "hotel_no": "No necesitas alojamiento en un hotel.",
        "ask_attendance": "¿Puedes confirmar a cuáles de estos días asistirás: {days}?",
        "ask_plus_ones": "¿Vendrás con algún acompañante?",
        "ask_allergies": "¿Tienes alguna alergia alimentaria?",
        "ask_hotel": "¿Necesitas alojamiento en un hotel?",
        "complete": "Tu respuesta a la invitación está completa.",
        "declined": "¡Te echaremos de menos!",
        "pending": "¿Puedes compartir los datos que faltan?",
    },
}


def get_reply_templates(language: str) -> dict[str, str]:
    """Select language templates, falling back to English"""

    language_code = language.strip().lower().replace("_", "-").split("-")[0]

    return REPLY_TEMPLATES.get(
        language_code,
        REPLY_TEMPLATES["en"],
    )


def build_safe_reply(
    llm_response: LLMResponse,
    previous_guest: GuestRecord,
    updated_guest: GuestRecord,
    event: EventConfig,
) -> str:
    """Construct a localized reply from validated RSVP information."""

    templates = get_reply_templates(updated_guest.language)
    update = llm_response.proposed_update

    statements: list[str] = []
    questions: list[str] = []

    # Acknowledge only attendance changes that were actually applied
    for day in event.days:
        before = previous_guest.attendance.get(day.id, "unknown")
        after = updated_guest.attendance.get(day.id, "unknown")

        if day.id not in update.attendance or before == after:
            continue

        if after == "yes":
            statements.append(templates["attending"].format(day=day.name))
        elif after == "no":
            statements.append(templates["not_attending"].format(day=day.name))

    # Acknowledge additional guests
    if (
        update.plus_ones is not None
        and updated_guest.plus_ones is not None
        and previous_guest.plus_ones != updated_guest.plus_ones
    ):
        statements.append(templates["plus_ones"].format(count=updated_guest.plus_ones))

    # Acknowledge reported food allergies
    if (
        update.food_allergies is not None
        and updated_guest.food_allergies is not None
        and previous_guest.food_allergies != updated_guest.food_allergies
    ):
        if updated_guest.food_allergies.lower() == "none":
            statements.append(templates["no_allergies"])
        else:
            statements.append(
                templates["allergies"].format(allergies=updated_guest.food_allergies)
            )

    # Acknowledge accommodation needs, without promising a booking
    if (
        update.hotel_needed is not None
        and previous_guest.hotel_needed != updated_guest.hotel_needed
    ):
        if updated_guest.hotel_needed == "yes":
            statements.append(templates["hotel_yes"])
        elif updated_guest.hotel_needed == "no":
            statements.append(templates["hotel_no"])

    unknown_days = [
        day.name
        for day in event.days
        if updated_guest.attendance.get(day.id, "unknown") == "unknown"
    ]

    # Resolve ambiguous attendance before collecting other details
    if llm_response.attendance_clarification_needed:
        days = unknown_days or [day.name for day in event.days]
        questions.append(templates["ask_attendance"].format(days=", ".join(days)))

    elif unknown_days:
        questions.append(
            templates["ask_attendance"].format(days=", ".join(unknown_days))
        )

    elif updated_guest.rsvp_status == "pending":
        # Ask only about the next relevant unanswered field
        required = event.required_fields

        if "plus_ones" in required and updated_guest.plus_ones is None:
            questions.append(templates["ask_plus_ones"])

        elif "food_allergies" in required and (
            updated_guest.food_allergies is None
            or updated_guest.food_allergies == "unknown"
        ):
            questions.append(templates["ask_allergies"])

        elif "hotel_needed" in required and updated_guest.hotel_needed == "unknown":
            questions.append(templates["ask_hotel"])

    # A completed or declined RSVP requires no additional questions
    if not questions:
        if updated_guest.rsvp_status == "complete":
            statements.append(templates["complete"])

        elif updated_guest.rsvp_status == "declined":
            statements.append(templates["declined"])

        elif not statements:
            questions.append(templates["pending"])

    return " ".join([templates["thanks"], *statements, *questions])
