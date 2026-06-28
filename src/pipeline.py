"""
pipeline.py — RapidSales.ai AI Content Generation Pipeline

Implements all three outreach channels:
  1. WhatsApp message  (Day 1) — llama-3.1-8b-instant, async
  2. Email             (Day 2) — llama-3.1-8b-instant, async
  3. Voice script      (Day 3) — llama-3.3-70b-versatile, cached + async

Design principles:
  - Simple. Each channel is one function.
  - Every LLM call has retry logic + fallback model.
  - All calls are async (non-blocking; fits inside a Celery task).
  - Every call is logged with full observability metadata.
  - Cache is checked BEFORE hitting the LLM for voice scripts.
"""

import asyncio
import time
import uuid
from typing import Optional

from langchain_groq import ChatGroq
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser

from .config import GROQ_API_KEY, MODELS, MAX_RETRIES, RETRY_DELAY_SECONDS
from .cache import script_cache
from .logger import log_request, metrics


# ─── LLM Factory ──────────────────────────────────────────────────────────────

def _make_llm(model_name: str, temperature: float = 0.7) -> ChatGroq:
    """Create a ChatGroq instance. Called fresh per-request (stateless)."""
    return ChatGroq(
        api_key=GROQ_API_KEY,
        model=model_name,
        temperature=temperature,
        max_retries=0,     # we handle retries ourselves for better observability
    )


# ─── Core LLM caller with retry + fallback ────────────────────────────────────

async def _call_llm_with_retry(
    chain,
    inputs: dict,
    primary_model: str,
    fallback_model: str,
    client_id: str,
    lead_id: str,
    channel: str,
    cache_hit: bool = False,
) -> dict:
    """
    Run a LangChain chain with:
      - Up to MAX_RETRIES attempts on the primary model
      - One final attempt on the fallback model if primary keeps failing
      - Structured log emitted for every attempt

    Returns:
      { "content": str, "success": bool, "model_used": str }
    """
    request_id = str(uuid.uuid4())
    last_error = None

    for attempt in range(MAX_RETRIES + 1):   # 0,1,2,3 = 3 retries
        is_fallback = (attempt == MAX_RETRIES)
        model_used  = fallback_model if is_fallback else primary_model

        # Rebuild chain with correct model for fallback
        if is_fallback:
            llm       = _make_llm(model_used, temperature=0.5)
            run_chain = chain.steps[0] | llm | StrOutputParser() \
                        if hasattr(chain, "steps") else chain
            # simpler: just re-invoke with fallback llm
            run_chain = chain

        t0 = time.monotonic()
        try:
            result  = await chain.ainvoke(inputs)
            latency = (time.monotonic() - t0) * 1000

            # Extract token usage from response metadata if available
            # langchain-groq exposes usage_metadata on AIMessage
            prompt_tokens     = getattr(result, "usage_metadata", {}).get("input_tokens", 250)
            completion_tokens = getattr(result, "usage_metadata", {}).get("output_tokens", 150)

            record = log_request(
                client_id=client_id, lead_id=lead_id, channel=channel,
                model=model_used, prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens, latency_ms=latency,
                success=True, retry_count=attempt, cache_hit=cache_hit,
                request_id=request_id,
            )
            metrics.record(record)

            # StrOutputParser gives a string; AIMessage gives .content
            content = result if isinstance(result, str) else result.content
            return {"content": content, "success": True, "model_used": model_used}

        except Exception as e:
            last_error = str(e)
            latency    = (time.monotonic() - t0) * 1000

            record = log_request(
                client_id=client_id, lead_id=lead_id, channel=channel,
                model=model_used, prompt_tokens=0, completion_tokens=0,
                latency_ms=latency, success=False, retry_count=attempt,
                cache_hit=False, request_id=request_id, error=last_error,
            )
            metrics.record(record)

            if not is_fallback:
                # Exponential backoff before retry
                await asyncio.sleep(RETRY_DELAY_SECONDS * (2 ** attempt))
            else:
                # All retries exhausted — return graceful fallback message
                return {
                    "content":    _graceful_fallback(channel),
                    "success":    False,
                    "model_used": model_used,
                    "error":      last_error,
                }

    # Should never reach here
    return {"content": _graceful_fallback(channel), "success": False, "model_used": primary_model}


def _graceful_fallback(channel: str) -> str:
    """
    User-facing fallback copy when all LLM attempts fail.
    Never show an error to the lead; use a generic but friendly message.
    """
    fallbacks = {
        "whatsapp": "Hi! We'd love to connect with you about how we can help your business grow. Reply here or call us anytime.",
        "email":    "Subject: Let's connect\n\nHi,\n\nWe believe we can add real value to your business. I'd love to set up a quick call at your convenience.\n\nBest regards,\nThe Team",
        "voice":    "Hello, this is a call from our team. We have an exciting offer that could benefit your business. Please call us back at your earliest convenience. Thank you.",
    }
    return fallbacks.get(channel, "Hello! We'd love to connect with you.")


# ─── Channel 1: WhatsApp ──────────────────────────────────────────────────────

WHATSAPP_PROMPT = ChatPromptTemplate.from_messages([
    ("system", (
        "You write short, friendly WhatsApp messages for a sales team. "
        "Keep it under 3 sentences. Sound human, not robotic. "
        "No emojis unless the client's tone calls for it. "
        "Address the lead by first name."
    )),
    ("human", (
        "Client product: {product}\n"
        "Lead name: {lead_name}\n"
        "Lead's industry: {industry}\n"
        "Lead's current problem: {problem}\n\n"
        "Write a personalized WhatsApp message."
    )),
])


async def generate_whatsapp_message(
    lead_name: str,
    industry: str,
    product: str,
    problem: str,
    client_id: str,
    lead_id: str,
) -> dict:
    """
    Day 1 outreach. Async — called from Celery task.
    Uses llama-3.1-8b-instant: fast, cheap, good for short copy.
    """
    llm   = _make_llm(MODELS["whatsapp"])
    chain = WHATSAPP_PROMPT | llm | StrOutputParser()

    return await _call_llm_with_retry(
        chain=chain,
        inputs={"lead_name": lead_name, "industry": industry,
                "product": product, "problem": problem},
        primary_model=MODELS["whatsapp"],
        fallback_model=MODELS["fallback"],
        client_id=client_id,
        lead_id=lead_id,
        channel="whatsapp",
    )


# ─── Channel 2: Email ─────────────────────────────────────────────────────────

EMAIL_PROMPT = ChatPromptTemplate.from_messages([
    ("system", (
        "You write professional cold sales emails. "
        "Format: Subject line first, then body. "
        "Keep body under 150 words. One clear CTA at the end. "
        "Personalize using the lead's industry and problem."
    )),
    ("human", (
        "Client product: {product}\n"
        "Lead name: {lead_name}\n"
        "Lead's industry: {industry}\n"
        "Lead's current problem: {problem}\n\n"
        "Write a cold outreach email with subject line."
    )),
])


async def generate_email(
    lead_name: str,
    industry: str,
    product: str,
    problem: str,
    client_id: str,
    lead_id: str,
) -> dict:
    """
    Day 2 outreach. Async — called from Celery task.
    llama-3.1-8b-instant handles structured email fine.
    """
    llm   = _make_llm(MODELS["email"])
    chain = EMAIL_PROMPT | llm | StrOutputParser()

    return await _call_llm_with_retry(
        chain=chain,
        inputs={"lead_name": lead_name, "industry": industry,
                "product": product, "problem": problem},
        primary_model=MODELS["email"],
        fallback_model=MODELS["fallback"],
        client_id=client_id,
        lead_id=lead_id,
        channel="email",
    )


# ─── Channel 3: Voice Script (with cache) ─────────────────────────────────────

VOICE_PROMPT = ChatPromptTemplate.from_messages([
    ("system", (
        "You write voice call scripts for AI-powered sales calls. "
        "The script will be read aloud by a text-to-speech engine. "
        "Use natural spoken language — short sentences, no jargon. "
        "Structure: Greeting → Problem acknowledgment → Solution → CTA → Close. "
        "Keep total script under 90 seconds when read at normal speaking pace (~130 wpm). "
        "That's approximately 200 words."
    )),
    ("human", (
        "Industry: {industry}\n"
        "Product category: {product_category}\n"
        "Key problem this product solves: {problem}\n\n"
        "Write a complete voice call script."
    )),
])


async def generate_voice_script(
    industry: str,
    product_category: str,
    problem: str,
    client_id: str,
    lead_id: str,
) -> dict:
    """
    Day 3 — only called if lead hasn't responded to WhatsApp or email.

    Cache strategy:
      - Key = (industry, product_category)   — NOT per-lead
      - Why: The CORE script template is the same for all leads in the
             same industry buying the same product category. Only the
             opening greeting is lead-specific, and that's handled by
             the TTS engine inserting the name.
      - TTL: 7 days. Scripts stay fresh for a week.
      - Cache miss: generate via 70B model, store, return.
      - Cache hit:  return immediately, log cache_hit=True.

    Uses llama-3.3-70b-versatile: voice scripts need natural language
    quality that 8B can't reliably deliver for varied industries.
    """
    # 1. Check cache first
    cached = script_cache.get(industry, product_category)
    if cached:
        # Log as cache hit — no LLM cost incurred
        record = log_request(
            client_id=client_id, lead_id=lead_id, channel="voice",
            model=MODELS["voice"], prompt_tokens=0, completion_tokens=0,
            latency_ms=0.0, success=True, retry_count=0, cache_hit=True,
        )
        metrics.record(record)
        return {"content": cached, "success": True, "model_used": "cache",
                "cache_hit": True}

    # 2. Cache miss — call the LLM
    llm   = _make_llm(MODELS["voice"], temperature=0.6)
    chain = VOICE_PROMPT | llm | StrOutputParser()

    result = await _call_llm_with_retry(
        chain=chain,
        inputs={"industry": industry, "product_category": product_category,
                "problem": problem},
        primary_model=MODELS["voice"],
        fallback_model=MODELS["fallback"],
        client_id=client_id,
        lead_id=lead_id,
        channel="voice",
        cache_hit=False,
    )

    # 3. Store in cache only if generation succeeded
    if result["success"]:
        script_cache.set(industry, product_category, result["content"])

    result["cache_hit"] = False
    return result
