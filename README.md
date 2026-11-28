# guadian

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/deploy-latency-dark.png">
  <img alt="Judge latency (median, p90, max) and eval accuracy per deployment round" src="docs/images/deploy-latency.png">
</picture>

<sub>Judge latency (median, p90, max) and eval accuracy per deployment round, cache disabled. The judge model was fixed to claude-haiku-4-5 throughout. Source: [History](docs/history.md)</sub>

guadian is a digital harm prevention service for seniors, built as the final project of the SKT FLY AI bootcamp. When a senior taps an ad on Android, the app sends the landing page URL to a judge server and blocks the page before it opens if it is dangerous. The app waits at most 12 seconds for a verdict.

My role was optimizing this LLM judge server. Without changing the model, I redesigned the judging architecture twice and tuned the request path over seven deployments, cutting median latency from **7.3s to 3.6s** while raising accuracy from 79% to 82%.

## Judging architecture: v1 → v2 → v3

| Version | Approach | Limitation (measured) | Outcome |
| :-- | :-- | :-- | :-- |
| v1 Fixed pipeline ([`main._ask_llm`](server/main.py#L1221)) | One code-defined sequence: fetch the page once → call the LLM once | Ends as "unverifiable" when the body is empty (JS rendering, intermediate redirect pages). Text signals alone cannot detect impersonation, e.g. `kb-star.top` displaying "KB Kookmin Bank" | Dropped |
| v2 Tool agent | The LLM decides which tools to call, how many, and in what order. Code enforces only a budget (3 tool calls, 7.5s), evidence grounding, and the output schema | 72 live requests (2026-08-23): 46% needed 2+ round trips. Most extra tool calls (`page_signals`, `domain_age`, `official_domain_of`) were deterministic lookups that could be prefetched | Kept for A/B comparison and fallback (`JUDGE_ONESHOT=0`) |
| v3 Single round trip + parallel prefetch | Page body, page signals, blocklist, prior verdict, official domain, and domain registration date are collected in parallel within a 4.5s budget and included in the first prompt. One LLM call | 42-case eval, cache disabled: agent 32/42, median 4.4s, p90 7.7s ↔ single round trip **33/42, 3.8s, 5.7s** | **Adopted (current)** |

```text
v2  url ─► LLM ─► tool ─► LLM ─► tool ─► LLM ─► verdict              (1–4 round trips, sequential)

v3  url ─┬─ page body ─────────┐
         ├─ page signals ──────┤
         ├─ blocklist ─────────┤  parallel, budget ≤ 4.5s
         ├─ prior verdict ─────┼─► LLM ─► _ground ─► verdict           (1 round trip)
         ├─ official domain ───┤
         └─ registration date ─┘
```

The design principle behind v2 → v3: anything the server can look up deterministically is prefetched, not requested through an LLM tool call. On the same server and eval set, switching only this mode cut median latency from 4.4s to 3.8s (−14%) and p90 from 7.7s to 5.7s (−26%).

## Seven deployments

All seven rounds were deployed on 2026-08-24 and measured with caching disabled. Rounds 1–3 tuned timeouts without instrumentation and regressed; the bottleneck only became visible after per-stage timing was added in round 4. Regressed rounds are kept in the record.

| Round | Change | Correct | Median | p90 | Max | > 12s | Failures | Assessment |
| :-- | :-- | :-: | :-: | :-: | :-: | :-: | :-- | :-- |
| 0 Baseline | — | 33/42 (79%) | 7.3s | 11.1s | 27.6s | 6/72 | — | Baseline |
| 1 | Global deadline, single-round-trip flag, streaming early notice | Not measurable | — | — | — | — | Streaming request hung 32s | Outage: every app verdict `UNKNOWN` |
| 2 | Streaming disabled, fallback path, connection reuse | 27/42 | 7.9s | 11.4s | 17.1s | 1 | `UNKNOWN` 9 | Tail improved; 4s LLM timeout too short, accuracy dropped |
| 3 | 1 retry, 3s per attempt, call timing logged | 30/42 | 8.0s | 12.3s | 42.9s | 7 | `UNKNOWN` 4, timeout 3 | 3s timeout < 3.4s verdict generation → regression |
| 4 | Judge call ≥ 4s, shorter output, per-stage ms in `/recent` | (n = 4) | 5–14s | — | — | — | — | Per-stage instrumentation → ~3s uninstrumented stage found |
| 5 Agent | Removed 260k-row scan, lxml, one-time DB schema init | 32/42 | 4.4s | 7.7s | 10.8s | 0 | `UNKNOWN` 3 | −40% latency vs. baseline, −1 correct |
| 5 Single round trip | `JUDGE_ONESHOT=1` | 33/42 (79%) | 3.8s | 5.7s | 7.2s | 0 | `UNKNOWN` 1 | Adopted |
| 6 | Judging criteria v2, eval 42 → 45 cases | 38/45 (84%) | 3.8s | 5.3s | 6.9s | 0 | `UNKNOWN` 1 | Adopted |
| 7 | Blocklist DB split, corruption self-recovery, pinned dependencies | **37/45 (82%)** | **3.6s** | **5.4s** | **7.3s** | **0** | `UNKNOWN` 1 | **Adopted, current.** 38 → 37 is a one-case swing from nondeterministic page fetches |

> Rounds 0–5 use 42 cases; from round 6 on, 45 (three login/sign-up cases added), so the denominators differ. Round 0's `6/72` is based on 72 live judgments, not the eval set.

### What the rounds revealed

- **A 3s timeout was shorter than verdict generation.** Claude needs 2.5–3.5s to write a verdict, so rounds 2–3 cut answers off and accuracy fell to 27/42. The LLM timeout floor is now 4s.
- **A 260k-row scan was hiding in an untimed stage.** Per-stage timing added in round 4 showed a ~3s blocklist query on every request. The blocklist now lives in memory and is swapped only on refresh.
- **Streaming calls stalled before any response arrived.** Round 1's outage came from streaming requests that hung for 32s. Streaming is off by default and falls back to a regular call when enabled.

Other changes: a total redirect timeout with a 300KB response cap, a faster HTML parser (lxml), background domain-age lookups, no SDK retries, and a 450-token output cap. The full list is in [History](docs/history.md#03-판정-속도-차수별-기록).

## Quick start

```bash
# Judge server
cd server && pip install -r requirements.txt
export ANTHROPIC_API_KEY=sk-ant-...
python -m uvicorn main:app --host 0.0.0.0 --port 8000

# Reproduce the tables above (cache disabled)
python eval.py --server http://127.0.0.1:8000 --fresh --stream
```

```bash
# Android app (requires app/google-services.json; after install, enable Settings > Accessibility > GuADian)
./gradlew assembleDebug && adb install -r app/build/outputs/apk/debug/app-debug.apk
```

The figure at the top is regenerated with `python scripts/make_figures.py`.

## More

[History](docs/history.md) · [Judging criteria](docs/judge.md) · [Risk-grade rationale](docs/risk-grade-rationale.md) · [Validation](docs/risk-grade-validation.md) · [Deployment](docs/deploy.md) · [Feature spec](docs/spec.md)
