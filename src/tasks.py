"""
tasks.py — Celery task definitions for RapidSales.ai

WHY ASYNC (Celery)?

  WhatsApp / Email — fire and forget.
    The API endpoint queues the task and returns 200 immediately.
    Lead doesn't need the message in the next 100ms; they need it
    in the next few minutes. Celery handles it in the background.
    This lets the API handle thousands of concurrent requests without
    blocking or timing out.

  Voice script — same pattern, but we also pre-warm the cache.
    The script is generated asynchronously BEFORE Day 3 if possible
    (e.g. on Day 2 after email is sent). Cache is warm by the time
    the voice call fires.

SYNC use cases (not in this file):
  - Real-time webhook replies (lead responds to WhatsApp mid-flow)
  - Immediate client dashboard queries
  These don't hit the LLM; they read from DB or cache.

HOW TO RUN:
  celery -A src.tasks worker --loglevel=info --concurrency=4
"""

import asyncio
from celery import Celery
from .config import REDIS_URL
from .pipeline import generate_whatsapp_message, generate_email, generate_voice_script


# Redis doubles as both the Celery broker and result backend
celery_app = Celery(
    "rapidsales",
    broker=REDIS_URL,
    backend=REDIS_URL,
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_acks_late=True,           # don't ack until task succeeds
    worker_prefetch_multiplier=1,  # one task at a time per worker slot
    task_max_retries=3,
)


def _run(coro):
    """Run an async coroutine inside a sync Celery task."""
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            # If already inside a running loop (rare in Celery), create a new one
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(asyncio.run, coro)
                return future.result()
        return loop.run_until_complete(coro)
    except RuntimeError:
        return asyncio.run(coro)


# ─── Task: Day 1 WhatsApp ─────────────────────────────────────────────────────

@celery_app.task(bind=True, max_retries=2)
def send_whatsapp_task(self, lead_name, industry, product, problem, client_id, lead_id):
    """
    Queue this on Day 1.
    Example:
      send_whatsapp_task.delay("Priya", "EdTech", "LMS Platform",
                               "Manual fee tracking", "client_42", "lead_007")
    """
    result = _run(generate_whatsapp_message(
        lead_name=lead_name, industry=industry, product=product,
        problem=problem, client_id=client_id, lead_id=lead_id,
    ))

    if not result["success"]:
        # Celery-level retry is a last resort after pipeline's own retries
        raise self.retry(countdown=60, exc=Exception(result.get("error")))

    # In real code: send via WhatsApp Business API here
    print(f"[WhatsApp] lead={lead_id}\n{result['content']}\n")
    return result


# ─── Task: Day 2 Email ────────────────────────────────────────────────────────

@celery_app.task(bind=True, max_retries=2)
def send_email_task(self, lead_name, industry, product, problem, client_id, lead_id):
    """Queue this on Day 2 if no WhatsApp reply."""
    result = _run(generate_email(
        lead_name=lead_name, industry=industry, product=product,
        problem=problem, client_id=client_id, lead_id=lead_id,
    ))

    if not result["success"]:
        raise self.retry(countdown=60, exc=Exception(result.get("error")))

    # In real code: send via SendGrid / Mailgun here
    print(f"[Email] lead={lead_id}\n{result['content']}\n")
    return result


# ─── Task: Day 3 Voice ────────────────────────────────────────────────────────

@celery_app.task(bind=True, max_retries=2)
def send_voice_task(self, industry, product_category, problem, client_id, lead_id):
    """
    Queue this on Day 3 if no WhatsApp or email reply.
    Voice task also pre-warms cache for future leads in same industry+product.
    """
    result = _run(generate_voice_script(
        industry=industry, product_category=product_category,
        problem=problem, client_id=client_id, lead_id=lead_id,
    ))

    if not result["success"]:
        raise self.retry(countdown=120, exc=Exception(result.get("error")))

    # In real code: pass script to LiveKit / Twilio TTS here
    cache_status = "HIT" if result.get("cache_hit") else "MISS"
    print(f"[Voice] lead={lead_id} cache={cache_status}\n{result['content']}\n")
    return result


# ─── Pre-warm cache task (run this proactively on Day 2) ─────────────────────

@celery_app.task
def prewarm_voice_cache(industry, product_category, problem, client_id, lead_id):
    """
    Call this at the end of Day 2 email processing.
    Generates and caches the voice script BEFORE Day 3 needs it.
    Result: near-zero latency on Day 3 voice calls (cache will be warm).
    """
    _run(generate_voice_script(
        industry=industry, product_category=product_category,
        problem=problem, client_id=client_id, lead_id=lead_id,
    ))
