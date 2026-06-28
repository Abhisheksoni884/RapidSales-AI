# RapidSales.AI

> AI-powered multi-channel sales outreach pipeline — WhatsApp · Email · Voice — built on Groq + LangChain.  
> Generates hyper-personalized messages for every lead at ~99% lower cost than GPT-4o.

**Stack:** Python · LangChain · Groq (Llama 3) · Redis · Celery

---

## What It Does

RapidSales.AI automates a 3-day outreach sequence for every sales lead:

| Day | Channel | What it sends |
|-----|---------|---------------|
| Day 1 | **WhatsApp** | Short, personalized 3-sentence message |
| Day 2 | **Email** | Professional cold email (subject + body + CTA) |
| Day 3 | **Voice Script** | Natural-language call script for a TTS engine |

Each step only fires if the lead has not replied to the previous one. All messages are personalized to the lead's name, industry, and the specific problem your product solves.

## Quick Start

### Prerequisites

- Python 3.10+
- A free [Groq API key](https://console.groq.com)
- Redis (optional — the pipeline falls back to in-memory cache without it)

### 1. Clone & create a virtual environment

```bash
git clone <your-repo-url>
cd RapidSales.AI

python -m venv rapid

# Windows
rapid\Scripts\activate

# macOS / Linux
source rapid/bin/activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure environment variables

```bash
cp .env.example .env
```

Open `.env` and set your values:

```env
# Required
GROQ_API_KEY=your_key_here

# Optional — defaults to local Redis
REDIS_URL=redis://localhost:6379
```

### 4. Run the demo

```bash
python demo.py
```

Runs the full 3-day pipeline for a sample lead with no Redis or Celery required. Outputs generated messages for all three channels, a cache-hit demonstration, and a metrics summary.

## Project Structure

```
RapidSales.AI/
├── src/
│   ├── config.py      # Model selection, TTLs, retry settings
│   ├── pipeline.py    # Core LLM calls (WhatsApp, Email, Voice) + retry logic
│   ├── cache.py       # Redis-backed voice script cache with in-memory fallback
│   ├── logger.py      # Structured JSON logging + in-process metrics
│   ├── alerts.py      # Threshold-based alerting
│   └── tasks.py       # Celery async task definitions
├── demo.py            # End-to-end demo (no infrastructure needed)
├── requirements.txt
├── .env.example
└── README.md
```

## Architecture

### Model Selection

| Channel | Model | Rationale |
|---------|-------|-----------|
| WhatsApp | `llama-3.1-8b-instant` | Short output, latency-sensitive, $0.05/1M input tokens |
| Email | `llama-3.1-8b-instant` | Structured format, no real-time pressure |
| Voice | `llama-3.3-70b-versatile` | Scripts must sound natural when read aloud by TTS; cost is offset by caching |
| Fallback | `llama-3.1-8b-instant` | Used if the primary model fails after all retries |

### Voice Script Caching

Voice scripts are expensive (70B model) but identical for all leads in the same industry and product category, so they are cached at the segment level — not per lead.

```
Cache key: voice:{industry}:{product_category}:{md5_suffix}
Example:   voice:edtech:lms_platform:a3f8b2c1
TTL:       7 days
```

- **Cache miss** — calls the 70B model, stores the result, returns the script
- **Cache hit** — returns immediately at zero LLM cost
- **Redis unavailable** — automatically falls back to an in-memory cache; the pipeline continues uninterrupted
- To force regeneration, call `script_cache.invalidate(industry, product_category)`

Expected cache hit rate once warm: ~93% across 60K voice calls over ~4K unique industry/product pairs.

### Failure Handling & Retries

Every LLM call uses exponential-backoff retry with a model fallback:

```
Attempt 1  Primary model     fail  wait 1.5 s
Attempt 2  Primary model     fail  wait 3.0 s
Attempt 3  Primary model     fail  wait 6.0 s
Attempt 4  Fallback model    fail  return hardcoded professional message
```

Leads never receive an error — a generic but professional message is always returned as a last resort. Every attempt is logged with a `retry_count` field.

### Async Architecture

| Task | Execution | Rationale |
|------|-----------|-----------|
| WhatsApp generation | Async (Celery) | Fire-and-forget; the API endpoint returns `200` immediately |
| Email generation | Async (Celery) | Email delivery is inherently non-real-time |
| Voice script pre-warm | Async (Celery) | Generated at end of Day 2 so Day 3 calls are always cache hits |
| Cache reads | Synchronous | Redis reads are sub-millisecond |

## Running in Production

### 1. Start Redis

```bash
docker run -d -p 6379:6379 redis:alpine
```

Or point `REDIS_URL` in `.env` to a managed Redis instance (e.g. Redis Cloud).

### 2. Start the Celery worker

```bash
celery -A src.tasks worker --loglevel=info --concurrency=4
```

### 3. Start Celery beat

Runs `check_alerts()` every 5 minutes.

```bash
celery -A src.tasks beat --loglevel=info
```

### 4. Enqueue tasks from your application

```python
from src.tasks import send_whatsapp_task, send_email_task, send_voice_task, prewarm_voice_cache

# Day 1
send_whatsapp_task.delay(
    "Priya Sharma", "EdTech", "AI-powered LMS",
    "Teachers spend 3+ hours on manual tracking", "client_42", "lead_001"
)

# Day 2
send_email_task.delay(
    "Priya Sharma", "EdTech", "AI-powered LMS",
    "Teachers spend 3+ hours on manual tracking", "client_42", "lead_001"
)
prewarm_voice_cache.delay(
    "EdTech", "LMS Platform",
    "Teachers spend 3+ hours on manual tracking", "client_42", "lead_001"
)

# Day 3
send_voice_task.delay(
    "EdTech", "LMS Platform",
    "Teachers spend 3+ hours on manual tracking", "client_42", "lead_001"
)
```

## Observability

### Structured JSON Logs

One log line is emitted per LLM call, compatible with CloudWatch, Datadog, and Grafana Loki.

```json
{
  "ts": "2026-06-28T11:08:36Z",
  "request_id": "45672047-4f9c-4649-ba12-4c42b1edda26",
  "cache_hit": false,
  "error": null
}
```

### Alert Thresholds

| Condition | Threshold | Severity |
|-----------|-----------|----------|
| LLM failure rate | > 5% | Critical |
| Average latency | > 3,000 ms | Critical |
| Cache miss rate | > 60% | Warning |
| Retry rate | > 10% | Warning |

Alerts are dispatched via `_send_alert()` in `src/alerts.py`. Replace the default logging stub with your Slack webhook, PagerDuty, or email integration.

### Key Metrics

| Metric | Target |
|--------|--------|
| AI Request Success Rate | > 95% |
| Average Response Latency | < 1,500 ms (alert at > 3,000 ms) |
| Cache Hit Rate | > 80% once warmed |
| Daily AI Cost (USD) | Monitor for spikes vs baseline |

## Cost Comparison

| Channel | GPT-4o | Groq + Cache | Savings |
|---------|--------|--------------|---------|
| WhatsApp | ~$560/mo | ~$3.64/mo | ~99% |
| Email | ~$900/mo | ~$5.85/mo | ~99% |
| Voice | ~$420/mo | ~$2.06/mo | ~99.5% |
| **Total** | **~$1,880/mo** | **~$11.55/mo** | **~99%** |

The voice channel cost is further reduced by caching — at a 93% cache hit rate, 93% of voice calls incur zero LLM cost.

## Configuration Reference

All settings are centralised in `src/config.py`.

| Setting | Default | Description |
|---------|---------|-------------|
| `GROQ_API_KEY` | from `.env` | Groq API key (required) |
| `REDIS_URL` | `redis://localhost:6379` | Redis connection string |
| `MODELS["whatsapp"]` | `llama-3.1-8b-instant` | Model for WhatsApp messages |
| `MODELS["email"]` | `llama-3.1-8b-instant` | Model for emails |
| `MODELS["voice"]` | `llama-3.3-70b-versatile` | Model for voice scripts |
| `CACHE_TTL["voice_script"]` | 604800 s (7 days) | Voice script cache duration |
| `MAX_RETRIES` | `3` | Retry attempts before switching to fallback model |
| `RETRY_DELAY_SECONDS` | `1.5` | Exponential backoff base delay |
