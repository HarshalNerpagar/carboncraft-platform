/**
 * Office-printer label printing controls.
 *
 * PrintLabelButton — "Print label" (or "Print again" after a failure) for one
 *   shipment, with a live status pill (queued → printing → printed / failed).
 *   The label prints on the office printer via the print bridge (the office PC
 *   polls the backend, downloads the PDF, prints it). Works from anywhere.
 * PrinterIndicator — a small online/offline chip for the office print bridge.
 */

import { Printer, Loader2, CheckCircle2, AlertTriangle } from 'lucide-react';
import Button from '../ui/Button';
import { usePrintLabel, usePrintJobs, usePrinterStatus } from '../../hooks/useApi';
import type { PrintJobStatus } from '../../types';

const ACTIVE: PrintJobStatus[] = ['queued', 'claimed', 'printing'];

const PILL: Record<PrintJobStatus, { label: string; cls: string; spin?: boolean; ok?: boolean; bad?: boolean }> = {
  queued: { label: 'Queued to print', cls: 'bg-gray-100 text-gray-600' },
  claimed: { label: 'Printing…', cls: 'bg-blue-100 text-blue-700', spin: true },
  printing: { label: 'Printing…', cls: 'bg-blue-100 text-blue-700', spin: true },
  printed: { label: 'Printed', cls: 'bg-emerald-100 text-emerald-700', ok: true },
  failed: { label: 'Print failed', cls: 'bg-red-100 text-red-700', bad: true },
  cancelled: { label: 'Print cancelled', cls: 'bg-gray-100 text-gray-500' },
};

export function PrintStatusPill({ status, error }: { status: PrintJobStatus; error?: string | null }) {
  const p = PILL[status] || PILL.queued;
  return (
    <span
      title={error || undefined}
      className={`inline-flex items-center gap-1 px-2 py-1 text-xs font-medium rounded-full ${p.cls}`}
    >
      {p.spin && <Loader2 className="w-3 h-3 animate-spin" />}
      {p.ok && <CheckCircle2 className="w-3 h-3" />}
      {p.bad && <AlertTriangle className="w-3 h-3" />}
      {p.label}
    </span>
  );
}

export default function PrintLabelButton({
  shipmentId,
  canPrint,
}: {
  shipmentId: string;
  canPrint: boolean;
}) {
  const printMut = usePrintLabel();
  const { data } = usePrintJobs(shipmentId, canPrint);
  const latest = data?.jobs?.[0];
  const active = !!latest && ACTIVE.includes(latest.status);

  if (!canPrint) return null;

  return (
    <span className="inline-flex items-center gap-2">
      <Button
        variant="secondary"
        size="sm"
        isLoading={printMut.isPending}
        disabled={active}
        onClick={() => printMut.mutate(shipmentId)}
      >
        <Printer className="w-4 h-4 mr-1.5" />
        {latest?.status === 'failed' ? 'Print again' : 'Print label'}
      </Button>
      {latest && !printMut.isPending && <PrintStatusPill status={latest.status} error={latest.last_error} />}
    </span>
  );
}

export function PrinterIndicator() {
  const { data } = usePrinterStatus();
  const online = !!data?.online;
  return (
    <div
      title={
        online
          ? `Office print bridge is online${data?.printer_name ? ` — ${data.printer_name}` : ''}`
          : 'Office print bridge is offline — turn on the office PC to print'
      }
      className={`inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-sm ${
        online ? 'bg-emerald-50 text-emerald-700' : 'bg-gray-50 text-gray-500'
      }`}
    >
      <span className={`w-2 h-2 rounded-full ${online ? 'bg-emerald-500' : 'bg-gray-400'}`} />
      {online ? (
        <span>
          Printer online{data?.printer_name ? <span className="hidden sm:inline"> · {data.printer_name}</span> : ''}
        </span>
      ) : (
        'Printer offline'
      )}
    </div>
  );
}
