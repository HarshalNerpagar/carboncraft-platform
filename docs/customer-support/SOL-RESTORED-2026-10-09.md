# GPT-6.1 Sol restored in production — 9 October 2026

Founder explicitly requested switching Mira back to Sol after the [matched Luna/Sol comparison](LUNA-SOL-BENCHMARK-2026-10-09.md). Restored at **14:46:26 IST**. The single shared model setting changed from `gpt-6-luna` to `gpt-6.1-sol`; conversations, private panel work, design orchestration/review, engineering and learning use that configured model. Existing reasoning levels are retained: low conversation/private/business/learning, medium image preparation, high engineering.

This is a configuration-only change on the current immutable release. No source, image, container, schema, website, checkout, greeting, scheduler, commercial rule, order, payment or context-reset change occurred. The checkout/journey and explicit model-recovery fixes remain installed. This is not a rollback to the older Sol container images.

The shared Mira release lock was held. Host workers were frozen only after active work drained, then checked again for a raced claim before updating the model. Any raced claim was allowed to finish by thawing rather than killing inference. New incoming customer turns remain queued while workers are frozen. The model was changed atomically under the settings row lock; every other pilot configuration value was checked equal immediately after the update. Workers were thawed and verified active/running.

A fresh synthetic no-send call through the exact deployed subscription worker selected the catalogue resource with Sol in **11.465 seconds**. Its proposal schema and trusted reply rendering passed. Production setting reads Sol, enabled/production with runtime ready. Backend, queue and scheduler are healthy; all three host units are active and unfrozen. No test customer message or commercial effect was created.

Current images retained:

- API `sha256:5520bdd6c679cae97db384b58aeb6fdfec359c0e2c9292b9a919f172c8a704f0`.
- Queue/scheduler `sha256:68da570955abe3092da5b9d766bcc3413ad9e2d5bd6ee617a4bc8f58a1640427`.

Checkpoint: `83385fe`, tag `codex/before-sol-restore-20261009`. Private config-before snapshot, exact synthetic smoke result and deployment record: ignored `output/customer-support-pilot/sol-restore-2026-10-09/`. A model rollback would merge only `model=gpt-6-luna` under the settings/release locks after draining workers; do not restore older images or whole historical configuration and erase concurrent work. Existing customer/payment/delivery history remains authoritative.

The independently diagnosed empty-preview-path classification and misleading generic correction notice remain a separate, unpatched backend issue; a model selection change is not a repair of that code. Do not claim the prior customer's preview was recovered or sent by this configuration change.
