"""Explicit, opt-in reminder helper. Caller must supply consent and a unique campaign key."""


def send_reminder(
    settings, transport, store, guest, campaign_key, opted_in, dry_run=True
):
    if not settings.proactive or not opted_in or guest.rsvp_status != "pending":
        return False
    if not settings.reminder_sid:
        raise ValueError("Approved reminder Content SID required")
    if dry_run:
        return True
    key = f"reminder:{campaign_key}:{guest.phone}"
    store.claim(key)
    try:
        transport.send(
            guest.phone, content_sid=settings.reminder_sid, variables={"1": guest.name}
        )
        store.complete(key)
    except Exception:
        store.fail(key)
        raise
    return True
