"""
demo.py — Run the full RapidSales.ai pipeline for one lead (no Celery needed)

Usage:
  export GROQ_API_KEY=your_key_here
  python demo.py

This shows:
  - Day 1: WhatsApp message generation
  - Day 2: Email generation
  - Day 3: Voice script generation (with cache demo)
  - Metrics summary at the end
  - Alert check
"""

import asyncio
import json
import sys
import os

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.pipeline import generate_whatsapp_message, generate_email, generate_voice_script
from src.logger import metrics
from src.alerts import check_alerts


# ─── Sample lead data ─────────────────────────────────────────────────────────

SAMPLE_LEAD = {
    "lead_name":        "Priya Sharma",
    "industry":         "EdTech",
    "product":          "AI-powered Learning Management System",
    "product_category": "LMS Platform",
    "problem":          "Teachers spend 3+ hours daily on manual attendance and fee tracking",
    "client_id":        "client_42",
    "lead_id":          "lead_001",
}


async def run_pipeline():
    print("=" * 60)
    print("RapidSales.ai — AI Pipeline Demo")
    print("=" * 60)

    lead = SAMPLE_LEAD

    # ── Day 1: WhatsApp ───────────────────────────────────────────
    print("\n[Day 1] Generating WhatsApp message...")
    wa_result = await generate_whatsapp_message(
        lead_name=lead["lead_name"],
        industry=lead["industry"],
        product=lead["product"],
        problem=lead["problem"],
        client_id=lead["client_id"],
        lead_id=lead["lead_id"],
    )
    print(f"  Model: {wa_result['model_used']}")
    print(f"  Status: {'OK' if wa_result['success'] else 'FAIL'}")
    print(f"  Message:\n{wa_result['content']}\n")

    # ── Day 2: Email ──────────────────────────────────────────────
    print("[Day 2] Generating Email...")
    email_result = await generate_email(
        lead_name=lead["lead_name"],
        industry=lead["industry"],
        product=lead["product"],
        problem=lead["problem"],
        client_id=lead["client_id"],
        lead_id=lead["lead_id"],
    )
    print(f"  Model: {email_result['model_used']}")
    print(f"  Status: {'OK' if email_result['success'] else 'FAIL'}")
    print(f"  Email:\n{email_result['content']}\n")

    # ── Day 3: Voice Script (first call — cache miss expected) ────
    print("[Day 3] Generating Voice Script (1st call — expect CACHE MISS)...")
    voice_result1 = await generate_voice_script(
        industry=lead["industry"],
        product_category=lead["product_category"],
        problem=lead["problem"],
        client_id=lead["client_id"],
        lead_id=lead["lead_id"],
    )
    print(f"  Model: {voice_result1['model_used']}")
    print(f"  Cache hit: {voice_result1.get('cache_hit', False)}")
    print(f"  Status: {'OK' if voice_result1['success'] else 'FAIL'}")
    print(f"  Script:\n{voice_result1['content']}\n")

    # ── Day 3: Voice Script (second call — cache hit expected) ────
    print("[Day 3] 2nd lead same industry+product (expect CACHE HIT)...")
    voice_result2 = await generate_voice_script(
        industry=lead["industry"],
        product_category=lead["product_category"],
        problem=lead["problem"],
        client_id=lead["client_id"],
        lead_id="lead_002",  # different lead, same industry+product
    )
    print(f"  Model: {voice_result2['model_used']}")
    print(f"  Cache hit: {voice_result2.get('cache_hit', False)}")
    print(f"  Status: {'OK' if voice_result2['success'] else 'FAIL'}")
    print(f"  Script (cached):\n{voice_result2['content'][:100]}...\n")

    # ── Metrics Summary ───────────────────────────────────────────
    print("=" * 60)
    print("METRICS SUMMARY")
    print("=" * 60)
    summary = metrics.summary()
    for k, v in summary.items():
        print(f"  {k}: {v}")

    # ── Alert Check ───────────────────────────────────────────────
    print("\nALERT CHECK")
    print("=" * 60)
    result = check_alerts()
    if result:
        no_alerts = (
            result["error_rate_pct"] <= 5.0 and
            result["avg_latency_ms"] <= 3000 and
            result["cache_hit_rate_pct"] >= 40
        )
        if no_alerts:
            print("  [OK] All metrics within thresholds -- no alerts.")
    print()


if __name__ == "__main__":
    asyncio.run(run_pipeline())
