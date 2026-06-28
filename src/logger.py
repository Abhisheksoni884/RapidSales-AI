"""
logger.py — Structured logging for RapidSales.ai

Every log line is a JSON dict so you can grep, filter, and pipe into
any monitoring tool (Datadog, Grafana Loki, CloudWatch, etc).

Fields logged per request:
  client_id, lead_id, request_id, channel, model, prompt_tokens,
  completion_tokens, latency_ms, cost_usd, success, retry_count,
  cache_hit, error (if any)
"""

import json
import time
import uuid
import logging
from typing import Optional

# ─── Pricing table (USD per 1M tokens) ───────────────────────────────────────
# Source: groq.com/pricing — verified June 2026
TOKEN_COST = {
    "llama-3.1-8b-instant":    {"input": 0.05,  "output": 0.08},
    "llama-3.3-70b-versatile": {"input": 0.59,  "output": 0.79},
}

logging.basicConfig(
    level=logging.INFO,
    format="%(message)s",       # raw JSON — no extra prefix
)
logger = logging.getLogger("rapidsales")


def calculate_cost(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    """Return cost in USD for a single API call."""
    pricing = TOKEN_COST.get(model, {"input": 0.59, "output": 0.79})
    cost = (prompt_tokens / 1_000_000) * pricing["input"] + \
           (completion_tokens / 1_000_000) * pricing["output"]
    return round(cost, 8)


def log_request(
    client_id: str,
    lead_id: str,
    channel: str,          # "whatsapp" | "email" | "voice"
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    latency_ms: float,
    success: bool,
    retry_count: int = 0,
    cache_hit: bool = False,
    request_id: Optional[str] = None,
    error: Optional[str] = None,
):
    """Emit one structured log line per LLM request."""
    cost = calculate_cost(model, prompt_tokens, completion_tokens) if success else 0.0

    record = {
        "ts":               time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "request_id":       request_id or str(uuid.uuid4()),
        "client_id":        client_id,
        "lead_id":          lead_id,
        "channel":          channel,
        "model":            model,
        "prompt_tokens":    prompt_tokens,
        "completion_tokens": completion_tokens,
        "latency_ms":       round(latency_ms, 1),
        "cost_usd":         cost,
        "success":          success,
        "retry_count":      retry_count,
        "cache_hit":        cache_hit,
        "error":            error,
    }
    logger.info(json.dumps(record))
    return record


# ─── In-memory metrics accumulator (replace with Prometheus in prod) ──────────

class MetricsStore:
    """
    Simple in-process counter. For a real deployment, swap this for
    prometheus_client counters or push metrics to Datadog/Grafana.
    """

    def __init__(self):
        self.reset()

    def reset(self):
        self._data = {
            "total_requests":     0,
            "total_failures":     0,
            "total_cost_usd":     0.0,
            "total_latency_ms":   0.0,
            "cache_hits":         0,
            "cache_misses":       0,
            "total_retries":      0,
        }

    def record(self, log_record: dict):
        d = self._data
        d["total_requests"]   += 1
        d["total_cost_usd"]   += log_record.get("cost_usd", 0)
        d["total_latency_ms"] += log_record.get("latency_ms", 0)
        d["total_retries"]    += log_record.get("retry_count", 0)

        if not log_record["success"]:
            d["total_failures"] += 1
        if log_record["cache_hit"]:
            d["cache_hits"] += 1
        else:
            d["cache_misses"] += 1

    def summary(self) -> dict:
        d = self._data
        n = d["total_requests"] or 1   # avoid div-by-zero
        return {
            "success_rate_pct":       round(100 * (1 - d["total_failures"] / n), 2),
            "avg_latency_ms":         round(d["total_latency_ms"] / n, 1),
            "total_cost_usd":         round(d["total_cost_usd"], 6),
            "cache_hit_rate_pct":     round(100 * d["cache_hits"] / n, 2),
            "error_rate_pct":         round(100 * d["total_failures"] / n, 2),
            "total_requests":         d["total_requests"],
            "total_retries":          d["total_retries"],
        }


# Global metrics instance
metrics = MetricsStore()
