"""Anfragen an Claude ueber die Anthropic Batch API (guenstiger, Antwort innerhalb von Minuten).

Wird nur fuer die woechentliche Einordnung gebraucht (app/pipeline/brief.py). Modell: BRIEF_MODEL.
"""
import logging
import time

from app.config import get_settings

logger = logging.getLogger(__name__)


def submit_and_wait(requests: list, poll_interval: int = 15, timeout: int = 3600) -> dict:
    """requests: [{"custom_id", "system", "messages", "max_tokens"}]. Ergebnis: Text je custom_id
    (None bei Fehler). Ohne ANTHROPIC_API_KEY: leeres Ergebnis mit Warnung."""
    if not requests:
        return {}
    import anthropic
    from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
    from anthropic.types.messages.batch_create_params import Request

    s = get_settings()
    if not s.anthropic_api_key:
        logger.warning("ANTHROPIC_API_KEY fehlt -- Anfragen an Claude uebersprungen.")
        return {}
    client = anthropic.Anthropic(api_key=s.anthropic_api_key)
    batch = client.messages.batches.create(requests=[
        Request(custom_id=r["custom_id"], params=MessageCreateParamsNonStreaming(
            model=r.get("model") or s.brief_model, max_tokens=r["max_tokens"],
            system=r.get("system"), messages=r["messages"]))
        for r in requests
    ])
    logger.info("Batch eingereicht: %s (%d Anfragen, Modell %s)", batch.id, len(requests), s.brief_model)
    waited = 0
    while True:
        batch = client.messages.batches.retrieve(batch.id)
        if batch.processing_status == "ended":
            break
        if waited >= timeout:
            logger.warning("Batch-Timeout nach %ds.", timeout)
            return {}
        time.sleep(poll_interval)
        waited += poll_interval
    results = {}
    for entry in client.messages.batches.results(batch.id):
        if entry.result.type == "succeeded":
            results[entry.custom_id] = "".join(b.text for b in entry.result.message.content if b.type == "text")
        else:
            logger.warning("Batch-Eintrag %s fehlgeschlagen: %s", entry.custom_id, entry.result.type)
            results[entry.custom_id] = None
    return results
