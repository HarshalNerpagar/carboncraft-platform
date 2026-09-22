# Private video-first introduction test - 22 September 2026, 16:24 IST

Founder requested a personal-number test: visible language preference, then the CarbonCraft order video, then the common questions menu. The earlier private canary deliberately started at FAQ to validate delivery; it did not represent the production opening.

Implemented opt-in `video-faq-preview-v3` in commit `b6f5593`. First price/safety enquiries still receive language choice followed by the video CTA and FAQ list. Ordinary later questions receive their relevant answer without repeatedly sending the introduction video. Explicit human/order-support/opt-out handling retains precedence. RESTART preserves this variant and returns to language selection.

159 flow/preview checks passed, including seven new cases covering English/Hindi, first-enquiry ordering, retained question context, restart, language selection and human access. Private image `carboncraft-backend:private-video-faq-20260922`, digest `67829c32f25475eb22808f6a2b1acf2dd0e96f2152e78ef2c155af5f0f048b24`.

Stopped the previous primary canary listener and reset its private run while retaining its history, recipient binding, message cap and original deadline. Only the founder's already authorized primary number is targeted. Read-back: running, language unset, stage language, English/Hindi/Restart test buttons; one new prompt accepted and delivered, zero failures. Video and FAQ follow the founder's language selection.

Production backend/worker remain image14ca9e8c, dashboard1180c4c1, all healthy. Live compact-v2 flow and other test numbers unchanged. Private container `cc-qualification-video-faq-private`; persisted binding/state remains in the owner-only `logs/backend/qualification-v2-canary-20260922` directory. No live configuration, cohort reset or scheduled follow-up change.
