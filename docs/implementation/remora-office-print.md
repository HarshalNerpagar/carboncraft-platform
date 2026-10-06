# Remora office printing — 30 September 2026

Remora's shipping dashboard now sends DTDC and Shiprocket label PDFs to the existing CarbonCraft office print bridge. No office-PC installation, base URL, token or printer setting needs changing. The existing bridge keeps polling CarbonCraft; CarbonCraft relays Remora jobs when its own queue is empty. Remora jobs use `remora-<UUID>` IDs so PDFs and acknowledgements reach the correct system without copying orders into CarbonCraft.

## Operator flow

Click **Print label at office**, or select shipments and click **Print at office**. The dashboard shows whether the office PC is connected and each label's queue/result status. Offline PCs leave jobs queued. A queued job can be cancelled before the PC claims it. Downloads remain available for manual printing.

A bridge success means SumatraPDF reported successful submission to the configured printer. It is not an optical check that paper physically emerged. The UI therefore says **Sent to office printer**. Keep the existing bridge running and the correct printer powered/loaded. Multi-page provider PDFs print all their pages using the existing PC settings.

Concurrent/duplicate requests collapse to one active job per shipment. Client retry keys survive an uncertain server-action result while the page remains open. Already-completed or unconfirmed prints require an explicit **Print again** confirmation. Claimed/printing jobs without a result for five minutes become UNCERTAIN and are never automatically reprinted. A late success can resolve that uncertainty. Operators must check the printer before a reprint.

## Security and persistence

`OfficePrintJob` in Remora stores an immutable PDF snapshot, SHA-256, requesting admin, timestamps, printer, bridge and error/result state. `OfficePrinter` records liveness. Migration `20260930143000_office_print` adds these tables without changing shipping bookings, COD balances or docket ownership. Print actions require ADMIN and produce order audit events. The original label must remain BOOKED, ready and hash-matching when claimed/downloaded.

The internal route `/api/internal/office-print/*` requires the dedicated office bridge secret in `x-api-key`, with constant-time validation and no-store PDF responses. The protected `/opt/remora/shared/office-print.env` contains the same bridge token already used by CarbonCraft; the storefront systemd drop-in loads it. Never expose this token to browser JS or source control. CarbonCraft forwards over the private Docker-host network to `http://172.18.0.1:3010/api/internal/office-print`, set by `REMORA_PRINT_BRIDGE_URL`. It does not accept arbitrary URLs. Failed Remora requests do not disable CarbonCraft's existing queue.

CarbonCraft changes are limited to `backend/app/api/bridge.py`, the new `backend/app/services/remora_print_bridge.py`, its relay tests, and the backend environment setting in compose. No CarbonCraft shipping, payment or customer-support logic was changed. Future normal backend builds include these source changes. This deployment derives from the exact previously running image and copies only the two changed Python modules.

## Validation and deployment

- 35 isolated shipping tests passed, including concurrent enqueue/claim, offline queue, cancellation, stale acknowledgements, reprints, invalid/changed labels and bridge authentication.
- Five CarbonCraft relay tests passed: namespaced routing, PDF/ack forwarding, authorization, outage isolation and CarbonCraft queue priority.
- Typecheck, targeted lint and production build passed.
- Browser test on the isolated database clicked Print, observed queued status, downloaded the exact PDF through the test bridge protocol, acknowledged it and observed completion/reprint controls. Desktop/mobile pages loaded without errors.
- Live Remora and CarbonCraft health endpoints return 200; unauthenticated Remora bridge access returns 401. The existing physical office PC's real polling reaches Remora and updates its liveness. No physical test print was initiated at deployment; the optional test-label choice remains with the user.

Active Remora release: `/opt/remora/releases/20260930-office-print`.
Previous Remora release: `/opt/remora/releases/20260930-shiprocket-courier-retry`.
CarbonCraft image: `carboncraft-backend:remora-print-20260930` (also tagged `carboncraft-backend:latest` for compose).
Previous CarbonCraft image: `carboncraft-backend:before-office-print-20260930`.
Backup: `/opt/remora/backups/20260930-office-print/remora.sql`.
Private screenshots and deployment evidence: `/opt/remora/deployment-records/office-print-20260930/`.

To pause new relay claims, set REMORA_PRINT_BRIDGE_URL empty on the CarbonCraft backend and recreate that service. Already claimed jobs may still print. Never reset UNCERTAIN jobs to QUEUED automatically. Rolling back Remora UI does not delete or cancel queued labels; review/cancel queued jobs first. The additive database tables can remain during a rollback.
