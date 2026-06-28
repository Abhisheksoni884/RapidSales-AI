"""
config.py — Central configuration for RapidSales.ai AI Pipeline
All model choices and reasoning are documented here.
"""

import os
from dotenv import load_dotenv

load_dotenv()

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")

# ─── MODEL SELECTION REASONING ───────────────────────────────────────────────
#
# WhatsApp:  llama-3.1-8b-instant  → Short messages (~150 tokens output).
#            Speed matters; user opens message in seconds. 8B is fast enough
#            for template-style personalization. Cost: $0.05/$0.08 per 1M.
#
# Email:     llama-3.1-8b-instant  → Longer output (~400 tokens) but still
#            structured. 8B handles professional email well at low cost.
#            Email is async — no real-time pressure.
#
# Voice:     llama-3.3-70b-versatile → Script must sound natural when read
#            aloud by TTS. Requires nuance, tone variation, industry-specific
#            phrasing. 70B justifies the cost. We offset with caching.
#            Cost: $0.59/$0.79 per 1M. Cache hits = $0.
#
# Fallback:  llama-3.1-8b-instant  → If 70B fails for voice, use 8B with a
#            simpler prompt. Better to send something than nothing.
# ─────────────────────────────────────────────────────────────────────────────

MODELS = {
    "whatsapp": "llama-3.1-8b-instant",
    "email":    "llama-3.1-8b-instant",
    "voice":    "llama-3.3-70b-versatile",
    "fallback": "llama-3.1-8b-instant",
}

# Cache TTL in seconds
CACHE_TTL = {
    "voice_script": 7 * 24 * 3600,   # 7 days — industry+product combos are stable
    "whatsapp":     24 * 3600,        # 1 day
    "email":        24 * 3600,        # 1 day
}

# Retry settings
MAX_RETRIES = 3
RETRY_DELAY_SECONDS = 1.5   # exponential backoff base
