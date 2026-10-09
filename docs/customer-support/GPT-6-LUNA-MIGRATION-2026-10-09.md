# Mira GPT-6 Luna production migration — 9 October 2026

Mira now selects `gpt-6-luna` through the existing ChatGPT subscription runtime. Deployed at 11:39:55 IST. This supersedes Sol 6.1 as the current model; Sol remains an approved rollback model. The selected model is shared by public customer turns, private panel requests, design preparation/review, engineering tasks, optional follow-up reasoning and read-only learning analysis. Reasoning levels are unchanged: customer/private/business/receipt/learning low, image preparation medium, engineering high. The separate image-generation tool and its approved design workflow are unchanged.

The actual installed Codex 0.160.1 model cache identifies `gpt-6-luna` as GPT-6 Luna, separate from the older `gpt-5.6-luna`; it lists text and image input and low through max reasoning levels. One isolated, synthetic no-send inference through Mira's worker returned schema-valid output in 4.1 seconds. This verifies model availability and the worker contract, not comparative answer quality or conversion lift.

The backend admission allowlists and subscription worker now recognize the new slug. Production model setting was changed atomically from `gpt-6.1-sol` to `gpt-6-luna`, preserving all other pilot settings. No customer messages, orders, payments or pickup changes were made. No broad transcript replay or full comparative quality benchmark was run.

Validation: Python compilation succeeded; schema compatibility, durable checkout/journey replay, forward-pickup routes/schema and WhatsApp inbox recovery preflights passed against both immutable candidate images and the final API image. The backend, queue worker and scheduler are healthy, their intended source hashes match, and the conversation, design and engineering host services pass startup and remain active. The live setting reads `gpt-6-luna`.

Checkpoint: `19d487b`, tag `codex/before-mira-gpt-6-luna-20261009`.

Release images:

- API: `sha256:b686925ad0664a84791ce78974996d0b2be78b392a3dfa255e979e470d3c717c`.
- Queue worker and scheduler: `sha256:dbe3d01dfe4f8afe6bd59a2e1bbf2afa5904b5a63acb15082bcb6b85f5c504ad`.

Rollback images are the exact prior live API `sha256:41ac604aad40d4d2dc44a41102df97423045ef4ee401b3fb98fe2464123110ed` and queue/scheduler `sha256:3f39c91cf39566f89f48f4ffa3b1cecf22314a32a763094fd634e54ec2d8382c`. The private deployment bundle under `output/customer-support-pilot/gpt-6-luna-2026-10-09/` retains the exact compose/env snapshots, host worker backup, manifests and one-command rollback. Use the shared `/run/carboncraft-mira-release.lock`; the rollback merges only the model setting back to Sol and restores the saved worker/image set. Preserve customer, payment, order, pickup and conversation history.
