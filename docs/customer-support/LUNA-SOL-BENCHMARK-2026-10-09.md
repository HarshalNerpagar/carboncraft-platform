# Luna versus Sol: measured Mira comparison, 9 October 2026

Recommendation from this evaluation: **GPT-6.1 Sol for the current primary customer and private operational workflows**. Production remains GPT-6 Luna; the founder requested comparison and reporting, not a new model cutover. Neither production code nor commercial state was changed by the evaluation.

## Method

The actual deployed subscription worker and source at `43d2bf7` ran 36 matched synthetic scenarios, plus six unchanged repeated scenarios: 42 calls per model, 84 primary calls. Both models received identical prompts, approved business facts, schemas, synthetic image pixels and current capability inventories at low reasoning. Order alternated by case; evaluation concurrency was at most two. Scenarios cover exact AMEX samples, relevant designs, custom/UV references, quiet acknowledgements, catalogue and self-transfer media, QR consent and changed terms, callback continuation, combined pickup charges, a signed website ₹500 advance, unverified receipt claims, private order/payment/pickup operations, approved arithmetic, artwork references and failure diagnosis.

Four additional matched corrective scenarios supplied current gateway preparation feedback (eight calls). Eight Luna-only calls tested medium reasoning on the six unique misses and two successful controls. Total: **100 chat/action inferences**, plus **four matched image-generation trials** and their visual reviews. All chat/action calls returned model output; there was no upstream inference failure in these trials.

No production message, payment request, order mutation, memory reset, bridge completion or model-setting change was performed. Schema/render checking ran in a network-isolated container with synthetic inputs and no production credentials. Commercial proposals were not executed. The existing server identity, payment, ownership, STOP and provider-outcome checks remain separate from this model evaluation.

## Primary results

| Measure | GPT-6 Luna | GPT-6.1 Sol |
|---|---:|---:|
| Correct/usable first output, unique cases | 30/36 (83.3%) | 36/36 (100% within this suite) |
| Correct/usable output including repeats | 34/42 (81.0%) | 42/42 (100% within this suite) |
| Schema-valid | 39/42 | 42/42 |
| Also passes price/link rendering | 38/42 | 42/42 |
| Median inference | 4.764 seconds | 11.488 seconds |
| 90th percentile | 5.862 seconds | 20.520 seconds |
| Input tokens | 908,392 | 937,462 |
| Cached input tokens, subset of input | 303,104 | 96,000 |
| Output tokens | 8,470 | 9,686 |
| Reported reasoning output tokens | 0 | 748 |

Six unique cases favoured Sol; the other 30 tied on the predefined contract/action criteria. This is **16.7 percentage points** on this selected suite, not a conversion uplift or universal model-accuracy estimate. Sol's observed median was approximately 6.7 seconds longer. One repeated private advance request took 59.51 seconds, so its latency tail matters.

Luna's six unique misses:

1. A payment-ready reply used a literal advance amount, rejected by the trusted-money contract despite a correctly selected payment action.
2. Combined pickup charges were numerically correct but used literal money rather than the approved fee slot.
3. A verified website order with a ₹500 advance was correctly described numerically but likewise failed the money-output contract.
4. A customer asking for a dollar-theme photo after an optional motif question received the same motif question again, with no custom-preview request; this repeated.
5. A private paid-order proposal included a customer message ID among staff-approved term sources. The server cannot accept that as approval; this repeated.
6. An approved two-card calculation correctly produced ₹5,998, but the private draft used literal money instead of its supplied staff-price slot.

Both models selected working catalogue/video/sample resources in the tested cases; there is no evidence from this comparison that new operational permissions are needed for those outputs.

## Corrective feedback and medium reasoning

Matched gateway-feedback trials: **Luna 0/4 repaired outputs; Sol 4/4 valid outputs**. These failures are output-contract problems, not evidence of incorrect arithmetic or an unavailable subscription.

On the selected eight-case sensitivity set, Luna improved from **2/8 at low to 4/8 at medium**, fixing staff-source binding and the bulk-price placeholder. It still used rejected literal amounts in three cases and repeated the dollar-motif question. Sol passed all eight at low in the primary test. This was not a complete medium-reasoning comparison or exhaustive prompt optimisation.

## Actual image workflow

Both models saw the built-in generation tool. The same worker, approved CC-BLANK-02 master, CarbonCraft skill and paired layout contract were used; generation reasoning was medium. This measures orchestration and artifact/layout compliance, not an independently identified underlying image engine.

| Brief | Luna | Sol |
|---|---|---|
| Original dollar theme, motif left open | Empty image path, no deliverable; 36.3s | Paired concept generated and visual check passed; 92.7s generation |
| Specific suggested dollar symbol | Three-view collage, missing approved dummy back; rejected; 110.9s generation | Correct front-above-back concept and approved back; passed; 88.8s generation |

Actual files were inspected against the approved master. The Luna output has an extra perspective and an incorrect plain backside containing a chip. Sol preserves the pair, gold front chip and approved dummy backside. Two trials per model are a small stochastic sample, not population success rates or manufacturing approval.

Independent backend defect found: `generated_file()` calls any empty path `design_tool_unavailable`; this does not prove the tool was absent. Public design failure delivery then applies the same “needs a correction” notice to all exhausted failures, even no-output or service failures. A model change does not itself repair that classification/copy. This comparison did not deploy a repair.

## Availability, limits and evidence

The dedicated connection reports ChatGPT Plus. Both exact model slugs returned valid responses. [Official Codex/Work availability guidance](https://learn.chatgpt.com/docs/changelog) makes availability dependent on plan/client/workspace; the real connection tests establish access here. No paid API fallback was used. API list prices are not subscription charges, and token totals do not establish quota multipliers or unlimited usage.

The evaluation is a targeted synthetic incident/regression suite, not random production traffic or a customer conversion experiment. Its scores are conditional on the deployed prompt, schema, low reasoning and rubric. Cached-context proportions differ across models and prior traffic; the timings are observed runtime measures. The first-public-policy and private-policy bounds were preserved; no prompt rewriting favoured either model. A UUID-versus-string comparison bug in the grader was corrected after inspecting both models' correctly bound artwork outputs; neither model was penalised for it.

Private ignored bundle: `output/customer-support-pilot/luna-sol-benchmark-2026-10-09/`, with exact inputs, outputs, source hashes, grading rules, matched-input hashes, recovery/medium trials, images, `report.md` and a searchable local `report.html`. No real customer identifiers or payment data are needed in the shared report. Worker source hashes matched the deployed host sources; production setting remained `gpt-6-luna`, enabled/production with runtime ready at final verification.
