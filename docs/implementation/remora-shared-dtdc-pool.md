# Shared DTDC docket pool with Remora — 2026-09-30

The owner confirmed Remora uses the same DTDC account, pickup address and assigned docket pool. Remora's new Shipping & COD panel is deployed at https://remora.in/admin/shipping. COD is enabled for Remora on the owner's confirmation; Carbon Craft's own feature flag is unchanged.

Carbon Craft's PostgreSQL `dtdc_awbs` remains the only source of available stock. Remora uses narrowly granted SECURITY DEFINER functions `remora_dtdc_available` and `remora_dtdc_reserve`. The reserve function uses the same `FOR UPDATE SKIP LOCKED` row locks and `state='available'` eligibility as Carbon Craft's existing allocator. A central `dtdc_external_allocations` audit record uniquely maps `RM-<shipment id>` to an AWB, and changes the docket state to `remora_reserved`. Carbon Craft cannot reuse that row. A retry returns the same AWB; no independent Remora stock range is maintained. The existing Carbon Craft importer does not reset existing allocations, including this new state.

These two functions and the audit table are installed by `/opt/remora/current/deployment/shared-dtdc-pool.sql`. Preserve them in future schema migrations and database restores. Restoring only one application's older database snapshot could lose cross-application reservation history: reconcile both databases before allowing booking. Never reset `remora_reserved` to available without DTDC confirmation that the docket has not been used. No real docket was reserved by deployment verification (29 available / 1 previously used remained).

The separate `remora_dtdc_pool` database role has permission only to call these functions, not directly update the stock table. Its private Docker DB connection is stored in `/opt/remora/shared/dtdc.env`; update its host if the PostgreSQL container address changes. Backups of both databases before activation are recorded by `/opt/remora/deployment-records/DTDC_BACKUP`.

Operational details, rollback precautions and verification evidence: `/opt/remora/current/deployment/DTDC_SHIPPING.md`. Remora's durable booking worker is `remora-shipping.timer`; money received from the executive is separately audited in Remora and does not change Carbon Craft's order/payment records.

## September 30 carrier-history reconciliation

The carrier read audit found 7X123270320–324 already had September 28 shipment histories even though 322–324 were still locally available. 322–324 were marked `used` in this central table. The old Remora reservations for 320 and 321 remain permanently retained; never release them. Remora now checks carrier tracking before a first POST, and retains/skips occupied reservations with an auditable fresh booking reference. An absent tracking response only permits a candidate already supplied by the assigned inventory; it does not establish ownership of arbitrary numbers. Generic errors do not permit booking.

Recovered Remora orders: RM-ZZSW-A9RD uses 7X123270325 (prepaid); RM-YNRM-9XSK uses 7X123270326 (COD INR 1188). Both PDFs are verified and both await pickup. Available central inventory is 22 after this recovery. COD requests include `cod_collection_mode: cash`; the user-confirmed account accepted this real COD shipment. Carbon Craft's COD feature flag remains unchanged.

Central allocation references may now have a unique recovery/skip suffix; they still start `RM-`, remain at most 100 characters, and map immutably to a single docket. Old mappings are not deleted. Carbon Craft continues to exclude these reserved rows. Remora also rejects historical tracking even if a softdata update changed an old carrier record's reference to a current Remora reference; comparison allows DTDC's uppercase normalization. These new carrier preflight safeguards are implemented in Remora; Carbon Craft's worker code was not modified by this incident repair.

Carrier follow-up: 7X123270321's history contains a September 30 softdata update from the earlier booking attempt, alongside pre-existing September 28 pickup/transit activity. The owner was advised to have the DTDC executive review this older record. Its previous destination/reference cannot safely be reconstructed from Remora, so no further carrier write was made to it.

Incident evidence and protected response captures: `/opt/remora/deployment-records/docket-recovery-20260930/`. Backup of both databases: `/opt/remora/backups/20260930-docket-recovery/`. Final release: `/opt/remora/releases/20260930-dtdc-cod-mode`.
