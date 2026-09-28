# Model selection and runtime inventory

**Update, 29 September 2026:** the founder-only pilot now uses `gpt-5.6-luna` at low effort after same-case comparisons and sequential replays. See [measured results and limits](PILOT-QUALITY-2026-09-29.md). The inventory and proposed evaluation below describe the earlier discovery stage.

29 September 2026. Read-only inventory plus proposed evaluation; no model inference benchmark or configuration change performed.

## Observed local inventory

Installed CLI: `codex-cli 0.153.4`. A short-lived local App Server received only `initialize`, `initialized`, and `model/list`; no thread or turn was created. Process was terminated after the response. The complete picker-visible response had no next page:

| Model ID | Reported default reasoning | Input modalities | Default model |
|---|---|---|---|
| `gpt-6-astra` | medium | text, image | yes |
| `gpt-5.6-sol` | low | text, image | no |
| `gpt-5.6-terra` | medium | text, image | no |
| `gpt-5.6-luna` | medium | text, image | no |
| `gpt-5.5` | medium | text, image | no |

This is discovery evidence, not a successful generation test, quota guarantee, or proof of every tool's availability. All returned model modalities were text/image; a working voice-note transcription path must be established separately.

## Official guidance versus local availability

Official guidance currently positions Astra for the most demanding work, Sol for complex/everyday agentic tasks, and Luna for focused repeatable work. It also documents GPT-6 Sol/Luna rollout and GPT-5.5 retirement from Codex on 14 October 2026. Those newly documented Sol/Luna IDs were not in this VPS's observed picker response; do not force an unavailable name or choose a near-retirement default. Source: [OpenAI model documentation](https://learn.chatgpt.com/docs/models).

App Server provides model discovery including supported effort and input modalities. Retrieve that inventory at controlled startup/reconfiguration, and record the actual model/effort on each run. Source: [App Server model/list](https://learn.chatgpt.com/docs/app-server).

## Proposed comparison

Use **GPT-6 Astra at low reasoning as the initial quality reference**, then compare the locally available Sol and Terra on the same sanitized customer cases at low/medium supported effort. Include Luna for narrowly specified extraction/classification only after its own tests. These are engineering hypotheses, not measured rankings for CarbonCraft or a production selection.

Score the same candidate outputs without showing reviewers the model name. Evaluate natural Hinglish, script preference, exact questions answered, visual grounding, quote/action accuracy, no unsupported promises, context retention, and correct escalation. Compare end-to-end response latency and subscription usage on short, long, multi-message, image, and tool-heavy cases. A fluent answer that calls the wrong order tool fails.

Keep the first pilot on one selected conversation model to simplify debugging. Add routing only when evidence shows a meaningful benefit: for example, deterministic order-status retrieval needs no model inference, while an ambiguous design request needs contextual reasoning. Avoid sending each turn through several models by default.

Pick the least resource-intensive configuration that meets the quality/action-safety floor. If Astra is materially better at the difficult cases and the measured quota/latency fits, use it. If another candidate passes equally well with lower latency/usage, use that. Do not promise performance before replay and shadow measurement.

Keep model/provider configuration separate from customer and order state. Pin a tested version/configuration where supported; record changes and replay regressions after model/tool updates. No automatic model change that bypasses the quality gate, and no paid API fallback in the subscription-only pilot.
