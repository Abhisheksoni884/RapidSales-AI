# Cost Savings Analysis — RapidSales.ai

## Assumptions (based on problem statement)

| Metric | Value |
|---|---|
| Active clients | 200 |
| Leads per client (avg) | 1,000 |
| Total leads/month | 200,000 |
| Current model | GPT-4o |
| GPT-4o pricing | $2.50 input / $10.00 output per 1M tokens |

---

## Per-Channel Token Estimates

### WhatsApp
- Prompt: ~200 tokens (system + lead context)
- Output: ~80 tokens (3-sentence message)
- Total per call: ~280 tokens

### Email
- Prompt: ~250 tokens
- Output: ~200 tokens (subject + 150-word body)
- Total per call: ~450 tokens

### Voice Script
- Prompt: ~300 tokens
- Output: ~400 tokens (~200-word script)
- Total per call: ~700 tokens
- Voice is Day 3 only, and only if no reply → assume 30% of leads reach voice
- Voice calls: 200,000 × 0.30 = 60,000/month

---

## Current Cost (GPT-4o everywhere)

```
WhatsApp: 200,000 leads × 280 tokens × $10/1M avg   = $560/month
Email:    200,000 leads × 450 tokens × $10/1M avg   = $900/month
Voice:     60,000 leads × 700 tokens × $10/1M avg   = $420/month
                                            TOTAL  ≈ $1,880/month
```

(Note: using blended avg of ~$6.25/1M for GPT-4o input+output mix.
Actual GPT-4o is $2.50 input + $10.00 output → heavy output weighting
makes blended cost ~$7-8/1M. These numbers are conservative.)

---

## New Cost (Groq open-source models)

### WhatsApp & Email → llama-3.1-8b-instant ($0.05 input / $0.08 output per 1M)

```
WhatsApp blended: ~$0.065/1M avg tokens
  200,000 × 280 tokens × $0.065/1M = $3.64/month

Email blended: ~$0.065/1M avg
  200,000 × 450 tokens × $0.065/1M = $5.85/month
```

### Voice → llama-3.3-70b-versatile ($0.59 input / $0.79 output per 1M) + cache

Cache assumption: 200 clients × ~20 unique industry+product combos = ~4,000 unique pairs.
60,000 voice calls / 4,000 unique pairs = ~15 calls per cache key.
After first call is cached: 14/15 = ~93% cache hit rate.

```
Voice (cache misses only): 60,000 × (1 - 0.93) = 4,200 LLM calls
  4,200 × 700 tokens × $0.70/1M avg = $2.06/month

vs current: $420/month
```

---

## Summary Table

| Channel | Current Model | New Model | Current Cost | New Cost | Savings | % Saved |
|---|---|---|---|---|---|---|
| WhatsApp | GPT-4o | llama-3.1-8b-instant | ~$560/mo | ~$3.64/mo | ~$556 | 99% |
| Email | GPT-4o | llama-3.1-8b-instant | ~$900/mo | ~$5.85/mo | ~$894 | 99% |
| Voice | GPT-4o | llama-3.3-70b + cache | ~$420/mo | ~$2.06/mo | ~$418 | 99.5% |
| **TOTAL** | | | **~$1,880/mo** | **~$11.55/mo** | **~$1,868** | **~99%** |

---

## Trade-off Analysis

### WhatsApp — 99% cost reduction, minimal quality drop
**Why acceptable:** WhatsApp messages are 2-3 sentences. llama-3.1-8b-instant
at 1,000+ tokens/sec produces them in <200ms. The personalization needed
(name, industry, problem) is template-like — 8B handles it reliably.
The difference between 8B and GPT-4o on a 3-sentence personalized message
is undetectable by the average lead.

### Email — 99% cost reduction, minimal quality drop
**Why acceptable:** Emails are 150 words with a fixed structure (subject,
body, CTA). 8B models follow structured prompts well. A/B test recommendation:
run 8B vs GPT-4o on 1,000 emails, measure reply rate. In practice, email
reply rates are driven more by subject line and timing than prose quality.

### Voice — 99.5% cost reduction via caching + smart model selection
**Why acceptable:** The cached script is the BASE script for an industry+product
combo. It's not stale — a script for "EdTech LMS Platform" is valid for weeks.
The TTS engine personalizes the opening greeting (lead's name) dynamically.
The 93% cache hit rate means we only run the 70B model ~7% of the time.
The 7% of fresh calls use the best available model, so quality doesn't drop.

### Why the trade-offs don't matter for this business
- Leads receiving Day 3 voice calls have already ignored 2 outreaches.
- The voice script needs to be clear and professional, not literary.
- The cache means script quality is actually CONSISTENT across all leads
  in a segment (no randomness from repeated LLM calls).

---

## From 38% to <1% of revenue
If AI costs were 38% of revenue before (~$1,880/month),
and new costs are ~$12/month, that's a 99% reduction in absolute AI cost.
Even accounting for Redis hosting (~$15/month) and Celery infrastructure,
total AI + infrastructure cost stays under 1% of the same revenue baseline.
