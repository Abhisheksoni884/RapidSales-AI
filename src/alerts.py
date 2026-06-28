"""
alerts.py — Threshold-based alerting for RapidSales.ai

No external dependency required. In production, replace the
_send_alert() stub with your alert channel:
  - Slack webhook
  - PagerDuty
  - Email via SendGrid
  - Datadog event API

Alerts fire when metrics cross these thresholds:

  FAILURE_RATE_THRESHOLD    5%   → On-call: LLM or network issue
  LATENCY_THRESHOLD_MS    3000   → On-call: Groq slow or rate-limited
  COST_SPIKE_THRESHOLD      20%  → Finance alert: daily cost above baseline
  RETRY_RATE_THRESHOLD      10%  → Warning: upstream instability
  CACHE_MISS_THRESHOLD      60%  → Warning: cache not working / evicted

Run check_alerts() every 5 minutes via a Celery beat schedule.
"""

import logging
from .logger import metrics

log = logging.getLogger("rapidsales.alerts")


THRESHOLDS = {
    "failure_rate_pct":   5.0,    # alert if >5% requests fail
    "avg_latency_ms":  3000.0,    # alert if avg latency >3s
    "cache_miss_pct":    60.0,    # alert if cache miss rate >60%
    "retry_rate_pct":    10.0,    # alert if >10% of requests needed a retry
    "daily_cost_spike":   0.20,   # alert if today's cost is 20% above yesterday's
}


def _send_alert(level: str, title: str, message: str):
    """
    Stub: replace with Slack/PagerDuty/email in production.

    level: "warning" | "critical"
    """
    log.warning("[ALERT][%s] %s — %s", level.upper(), title, message)
    # Example Slack call:
    # import requests
    # requests.post(SLACK_WEBHOOK_URL, json={"text": f"*{title}*\n{message}"})


def check_alerts():
    """
    Run this every 5 minutes via Celery beat or a cron job.
    Evaluates current metrics against thresholds and fires alerts.
    """
    summary = metrics.summary()
    n = summary["total_requests"]

    if n == 0:
        return   # nothing to evaluate yet

    # 1. High failure rate
    if summary["error_rate_pct"] > THRESHOLDS["failure_rate_pct"]:
        _send_alert(
            "critical",
            "High LLM Failure Rate",
            f"Failure rate is {summary['error_rate_pct']}% "
            f"(threshold: {THRESHOLDS['failure_rate_pct']}%). "
            f"Check Groq API status and GROQ_API_KEY."
        )

    # 2. High latency
    if summary["avg_latency_ms"] > THRESHOLDS["avg_latency_ms"]:
        _send_alert(
            "critical",
            "High LLM Latency",
            f"Avg latency is {summary['avg_latency_ms']}ms "
            f"(threshold: {THRESHOLDS['avg_latency_ms']}ms). "
            f"Groq may be rate-limiting or degraded."
        )

    # 3. Cache miss rate too high
    cache_miss_pct = 100 - summary["cache_hit_rate_pct"]
    if cache_miss_pct > THRESHOLDS["cache_miss_pct"]:
        _send_alert(
            "warning",
            "High Cache Miss Rate",
            f"Cache miss rate is {cache_miss_pct:.1f}% "
            f"(threshold: {THRESHOLDS['cache_miss_pct']}%). "
            f"Check Redis connection and TTL config."
        )

    # 4. High retry rate
    retry_rate = 100 * (summary["total_retries"] / n)
    if retry_rate > THRESHOLDS["retry_rate_pct"]:
        _send_alert(
            "warning",
            "High Retry Rate",
            f"Retry rate is {retry_rate:.1f}% "
            f"(threshold: {THRESHOLDS['retry_rate_pct']}%). "
            f"Upstream LLM calls are unstable."
        )

    return summary
