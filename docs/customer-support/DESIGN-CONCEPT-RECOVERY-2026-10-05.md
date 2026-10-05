# Multiple-concept preview recovery — 5 October 2026

## Observed failure

The founder reported a customer requesting two logo concepts. The customer had supplied both the brown/gold carpentry emblem and an ivory Vishwakarma logo, and confirmed matching business lettering. Two public jobs on 5 October each exhausted their generation/correction attempts. The original references reached the worker correctly. Actual outputs and review evidence show that one attempt merged the logos and another omitted the carpentry option. The requested ivory colour treatment was also converted to gold.

The worker's stronger instructions required exactly one concept and one front/back pair, while the brief requested two distinct options. The finish description also imposed engraving colours on explicitly requested UV printing. Repeating those conflicting instructions could not reliably correct the result. The retry received error text, but not the rejected pixels to edit. The public brief's 900-character limit additionally encouraged an incomplete multi-option specification; the reported brief ended mid-sentence.

This was not a missing customer permission or an unjustified visual rejection. Removing the reviewer would have delivered the wrong designs.

## Mechanism

- A single output image can contain a comparison sheet with every requested distinct concept. The structured layout chooses the faces **per concept**, independently of concept count. A portrait and style reference can still describe one concept.
- The finish chooses the metal base/chip. Laser uses its engraving colour; explicitly requested UV decoration preserves the requested palette. Printed shading is distinguished from actual raised objects.
- Generation and independent review receive the same deliverable contract. The approved skill's single-pair default remains applicable to single-concept requests.
- A correction receives the previous rejected output as an additional, explicitly unapproved attachment. It can edit correct parts or rebuild the composition. The reviewer receives original references and the new output, not the failed output as a new authority.
- The correction source must match the exact job, brief, finish, layout, output kind, reference manifest and content hash. Missing archives fall back to original sources and error text. No additional permission round trip is introduced.
- Public briefs now share the existing 4,000-character private/worker limit. Mira sees actual correction findings and attempt counts; resolved findings disappear from active correction context while remaining in the audit history.

One generation plus one correction remains the automatic budget. New/replaced requests, unknown delivery outcomes, identity, payment and customer messaging controls are unchanged. This release does not imply that every future image defect or engineering limitation can repair itself.

## Verification

The exact two-logo brief and original source pixels were replayed without customer sends. The corrected contract immediately produced two separate concepts and the requested palettes. Independent review flagged the missing lower circular frame on the ivory option. The normal second attempt received that failed image plus the finding, restored the frame and passed independent review with no issues. The retry provenance hash confirms it used the failed image. Both outputs were also inspected directly.

Regression coverage includes same-chat references, complete multi-option briefs, failure findings in context, automatic correction, late callbacks, request replacement, duplicate/uncertain delivery, private previews, real instruction-envelope sizes, source-hash mismatch, missing/corrupt archives, and rejection retention. The generated comparison remains a concept, not production artwork or pixel-exact logo reconstruction.

Private evidence: `output/customer-support-pilot/logo-preview-2026-10-05/`; model replay and image provenance: `/var/lib/carboncraft-pilot/logo-preview-replay/` and `/var/lib/carboncraft-pilot/design-previews/logo-preview-replay-20261005/`. Neither customer evidence nor generated images belong in Git.

Rollback checkpoint: `cc4b285`. Production release and case recovery verification are recorded in SESSION-STATE after rollout.

## Engineering supervisor finding

A later private request in this same chat commissioned engineering, then expired twice without a saved diagnosis. The supervisor's log labelled every outer failure as a bridge problem, and workspace/thread setup happened outside its job failure handler. That allowed startup failures to leave a claimed job to expire, with no useful explanation. Job setup and cleanup now use the same reporting boundary as execution; failed local diagnostic writes cannot prevent reporting a terminal outcome. Logs record a fixed error category and stage, without dumping credentials or arbitrary exception text. New jobs reset heartbeat/phase state.

Fault-injection tests cover directory, thread startup and snapshot failures, and stale worker state. The original transient exception could not be reconstructed from the old generic logs: a controlled replay of the exact API claim and setup under the service restrictions succeeded with build work disabled. The previous failed entry was restored afterwards. Do not claim the original engineering failure's specific runtime cause was proven or that an autonomous code repair was deployed by that worker. The design correction above was verified separately through real generation and independent review.
