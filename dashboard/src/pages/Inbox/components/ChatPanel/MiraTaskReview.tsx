import { useState } from 'react';
import type { MiraEntry } from '../../../../services/miraApi';

const money = (value: string) => Number(value).toLocaleString('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 2 });
const labels: Record<string, string> = { pending: 'Not attempted', sending: 'Attempt in progress; check before resending', sent: 'Sent', unknown: 'Delivery uncertain; check the chat', rejected: 'Provider rejected the message', blocked: 'Needs team review', already_requested: 'Form already requested; check delivery in the chat', already_completed: 'Details already submitted' };

export default function MiraTaskReview({ entry, disabled, canVerifyPayment, onExecute }: {
  entry: MiraEntry; disabled: boolean; canVerifyPayment: boolean;
  onExecute: (id: string, confirmed: boolean, reference: string) => Promise<void>;
}) {
  const [confirmed, setConfirmed] = useState(false);
  const [reference, setReference] = useState('');
  const action = entry.result?.action_preview;
  if (!action) return null;
  const payment = action.kind === 'record_qr_advance';
  const pickup = action.kind === 'add_pickup';
  const advance = action.kind === 'send_advance_request';
  const ready = entry.status === 'ready';
  const eligible = !disabled && (!payment || (canVerifyPayment && confirmed && /^[a-zA-Z0-9-]{6,64}$/.test(reference.trim())));
  return <section aria-label={`Task review for ${action.order_number || 'new order'}`} className="space-y-3 rounded-xl border border-indigo-200 bg-indigo-50/50 p-3">
    <h3 className="text-sm font-semibold text-indigo-900">{advance ? 'Send WhatsApp advance request' : payment ? 'Record QR advance & confirm order' : pickup ? 'Add doorstep pickup' : 'Send card-details form'}</h3>
    <p className="text-sm font-medium text-slate-800">{action.order_number || entry.result?.order_number || (ready ? 'New order created when you approve' : 'Advance request recorded')}</p>
    {advance && <p className="text-xs text-slate-600">{action.product} · {action.service === 'full' ? 'Full service' : 'Self-transfer'}</p>}
    <dl className="grid grid-cols-2 gap-x-2 gap-y-1 text-xs">
      {advance && <><dt className="text-slate-500">Advance requested now</dt><dd className="text-right font-semibold text-slate-800">{money(action.amount_inr!)}</dd><dt className="text-slate-500">Order total</dt><dd className="text-right text-slate-800">{money(action.total_inr!)}</dd>{Number(action.pickup_fee_inr) > 0 && <><dt className="text-slate-500">Pickup included in advance</dt><dd className="text-right text-slate-800">{money(action.pickup_fee_inr!)}</dd></>}</>}
      {payment && <><dt className="text-slate-500">Payment received</dt><dd className="text-right font-semibold text-slate-800">{money(action.amount_inr!)} · UPI QR</dd>
        <dt className="text-slate-500">Recorded paid amount</dt><dd className="text-right text-slate-800">{money(action.paid_before_inr)} → {money(action.paid_after_inr)}</dd>
        <dt className="text-slate-500">Status</dt><dd className="text-right text-slate-800">{action.status_before.replaceAll('_', ' ')} → {action.status_after.replaceAll('_', ' ')}</dd></>}
      {pickup && <><dt className="text-slate-500">Pickup fee</dt><dd className="text-right font-semibold text-slate-800">{money(action.pickup_fee_inr!)} added to balance</dd><dt className="text-slate-500">Order total</dt><dd className="text-right text-slate-800">{money(action.total_before_inr!)} → {money(action.total_after_inr!)}</dd></>}
      <dt className="text-slate-500">{advance ? 'Balance after this payment' : 'Remaining balance'}</dt><dd className="text-right font-semibold text-slate-800">{money(action.balance_after_inr)}</dd>
    </dl>
    <p className="text-xs leading-relaxed text-slate-600">{advance ? `Sends a real Review and Pay request in WhatsApp. This does not mark payment received. The balance is due ${action.payment_plan === 'cod' ? 'on delivery, including the agreed COD charge' : 'when the card is ready, before dispatch'}.` : pickup ? (action.pickup_address_available ? 'Reuses the saved address and tells the customer our team will call to verify it. Collection is not booked yet.' : 'Sends the secure address form, then our team verifies the address before arranging collection.') : payment ? 'Sends a payment and order confirmation.' : ''} {!advance && !pickup && (action.send_details ? 'Sends the approved card and delivery details form if it has not already been requested.' : 'The customer has already submitted their details.')}</p>
    {entry.result?.pickup_saved && <p className="rounded-lg bg-emerald-50 p-2 text-xs font-medium text-emerald-800">Pickup added · existing payments preserved · address verification queued</p>}
    {entry.result?.ledger_saved && <p className="rounded-lg bg-emerald-50 p-2 text-xs font-medium text-emerald-800">Payment recorded and order confirmed · {entry.result.executed_at && new Date(entry.result.executed_at).toLocaleString('en-IN')}</p>}
    {entry.result?.notifications?.map(item => <p key={item.kind} className="text-xs text-slate-600">{item.kind === 'payment_request' ? 'Payment request' : item.kind === 'details' ? 'Details form' : item.kind === 'pickup' ? 'Pickup update' : 'Confirmation'}: {item.kind === 'payment_request' && item.status === 'sent' ? 'Accepted by WhatsApp · check the order for payment status' : labels[item.status] || item.status}</p>)}
    {ready && <>
      {payment && (canVerifyPayment ? <>
        <label className="block text-xs font-medium text-slate-700">Bank transaction reference / UTR<input aria-label="Bank transaction reference / UTR" value={reference} maxLength={64} onChange={event => setReference(event.target.value)} className="mt-1 block w-full rounded-lg border border-indigo-200 bg-white p-2 text-sm" /></label>
        <label className="flex items-start gap-2 text-xs leading-relaxed text-slate-700"><input type="checkbox" checked={confirmed} onChange={event => setConfirmed(event.target.checked)} className="mt-0.5" />I have checked that this payment was received.</label>
      </> : <p className="text-xs text-amber-800">An admin must review and confirm this payment.</p>)}
      <button disabled={!eligible} onClick={() => onExecute(entry.id, confirmed, reference.trim())} className="rounded-lg bg-indigo-600 px-3 py-2 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-40">{advance ? 'Send advance payment request' : payment ? 'Confirm payment & send details' : pickup ? 'Add ₹400 pickup & notify customer' : 'Send details form'}</button>
      <p className="text-[11px] text-slate-500">{advance ? 'Records the payment request. The current handler is unchanged.' : 'Records the action in the order audit. The current handler is unchanged.'}</p>
    </>}
  </section>;
}
