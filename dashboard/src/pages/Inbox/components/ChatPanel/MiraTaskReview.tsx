import { useEffect, useRef, useState } from 'react';
import type { MiraEntry } from '../../../../services/miraApi';
import { miraApi } from '../../../../services/miraApi';

const money = (value: string) => Number(value).toLocaleString('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 2 });
const supported = new Set(['record_qr_advance', 'send_order_details', 'add_pickup', 'send_advance_request', 'create_order', 'create_paid_order', 'update_order_terms', 'link_order']);
const labels: Record<string, string> = { pending: 'Not attempted', sending: 'Attempt in progress; check before resending', sent: 'Sent', unknown: 'Delivery uncertain; check the chat', rejected: 'Provider rejected the message', blocked: 'Needs team review', already_requested: 'Form already requested; check delivery in the chat', already_completed: 'Details already submitted' };

export default function MiraTaskReview({ entry, conversationId, disabled, canVerifyPayment, onExecute, onRetry, onReadReceipt }: {
  conversationId: string; onReadReceipt: (id: string) => Promise<void>;
  entry: MiraEntry; disabled: boolean; canVerifyPayment: boolean;
  onRetry: (id: string) => Promise<void>;
  onExecute: (id: string, confirmed: boolean, reference: string, token: string) => Promise<void>;
}) {
  const [confirmed, setConfirmed] = useState(false);
  const evidence = entry.result?.receipt_evidence;
  const [reference, setReference] = useState(evidence?.reference || '');
  const readingRequested = useRef(false);
  const action = entry.result?.action_preview;
  const payment = !!action && ['record_qr_advance', 'create_paid_order'].includes(action.kind);
  useEffect(() => {
    if (payment && entry.status === 'ready' && evidence === undefined && !disabled && canVerifyPayment && !readingRequested.current) {
      readingRequested.current = true;
      void onReadReceipt(entry.id);
    }
  }, [payment, entry.status, entry.id, evidence, disabled, canVerifyPayment, onReadReceipt]);
  if (!action) return null;
  const linking = action.kind === 'link_order';
  const requiresTerms = ['create_order', 'create_paid_order', 'update_order_terms'].includes(action.kind);
  if (!supported.has(action.kind) || (linking && (!action.customer_before || !action.customer_after)) || (requiresTerms && !action.order_after) || !entry.result?.review_token) {
    return <section role="alert" className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">This task needs an updated review. Reload the page to show the complete action. Your saved request is unchanged.<button onClick={() => window.location.reload()} className="mt-2 block font-medium underline">Reload dashboard</button></section>;
  }
  const terms = action.order_after;
  const title = linking ? 'Link order to this WhatsApp customer' : action.kind === 'create_paid_order' ? 'Create order, confirm payment & send details' : action.kind === 'create_order' ? 'Create unpaid order' : action.kind === 'update_order_terms' ? 'Update order terms' : null;
  const recoverable = action.kind !== 'send_advance_request' && entry.status === 'action_review_needed' && !!entry.result?.notifications?.some(s => ['pending', 'blocked', 'rejected'].includes(s.status)) && !entry.result?.notifications?.some(s => ['unknown', 'sending'].includes(s.status));
  const pickup = action.kind === 'add_pickup';
  const advance = action.kind === 'send_advance_request';
  const ready = entry.status === 'ready';
  const hasScreenshot = evidence?.status === 'matched';
  const validReference = /^[a-zA-Z0-9-]{6,64}$/.test(reference.replace(/\s/g, ''));
  const eligible = !disabled && (!(terms || linking) || canVerifyPayment) && (!payment || (canVerifyPayment && confirmed && (validReference || (hasScreenshot && !reference.trim()))));
  return <section aria-label={`Task review for ${action.order_number || 'new order'}`} className="space-y-3 rounded-xl border border-indigo-200 bg-indigo-50/50 p-3">
    <h3 className="text-sm font-semibold text-indigo-900">{title || (advance ? `Send ${action.method || 'payment request'}` : payment ? 'Record QR advance & confirm order' : pickup ? 'Add doorstep pickup' : 'Send card-details form')}</h3>
    <p className="text-sm font-medium text-slate-800">{action.order_number || entry.result?.order_number || (ready ? 'New order created when you approve' : 'Advance request recorded')}</p>
    {linking && <div className="space-y-2 rounded-lg bg-white p-3 text-xs text-slate-700">
      <p><span className="text-slate-500">Current order contact:</span><br />{action.customer_before!.name || 'Name not provided'} · {action.customer_before!.phone || 'No phone saved'}</p>
      <p><span className="text-slate-500">Link to this chat:</span><br /><strong>{action.customer_after!.name || 'Name not provided'} · {action.customer_after!.phone}</strong></p>
      <p>{action.already_linked ? 'This order is already linked. Its details will be kept.' : 'Updates this order’s customer and chat association. Other orders and both customer profiles are kept.'}</p>
      {ready && <p className="font-medium text-indigo-900">Approving confirms you have verified that this order belongs to this customer.</p>}
      {ready && !canVerifyPayment && <p className="text-amber-800">An admin must approve customer linking.</p>}
    </div>}
    {advance && <p className="text-xs text-slate-600">{action.product} · {action.service === 'full' ? 'Full service' : 'Self-transfer'}</p>}
    {terms && entry.result?.preparation_note && <p className="text-xs leading-relaxed text-slate-600">{entry.result.preparation_note}</p>}
    {terms && <div className="space-y-2 text-xs text-slate-700">
      <p className="font-medium">{terms.design} · {terms.card_type === 'nfc' ? 'TapNpay metal card' : terms.card_type === 'american_express' ? 'AMEX design' : 'Metal card'}</p>
      <p>{terms.service_type === 'full_service' ? 'Full service' : 'Self-transfer'} · Pickup {terms.pickup_requested ? 'included in total' : 'not included'}</p>
      <p>Order total: {action.order_before && `${money(action.order_before.total_inr)} → `}<strong>{money(terms.total_inr)}</strong> · Agreed advance: {money(terms.advance_inr)}</p>
      {action.order_before && <details><summary className="cursor-pointer">Previous order terms</summary><p className="mt-1">{action.order_before.design} · {action.order_before.service_type.replaceAll('_', ' ')} · {action.order_before.card_type.replaceAll('_', ' ')}</p></details>}
      {Number(action.receipt_difference_inr || 0) !== 0 && <p role="alert" className="rounded-lg bg-amber-50 p-2 text-amber-900">Receipt differs from the agreed advance by {money(action.receipt_difference_inr!)}. Review the actual received amount. The balance uses that exact amount.</p>}
      {!!action.evidence?.length && <details><summary className="cursor-pointer">Staff instructions used</summary>{action.evidence.map(source => <p key={source.entry_id} className="mt-2 whitespace-pre-wrap break-words">{source.approved_text || source.instruction}</p>)}</details>}
      {ready && !canVerifyPayment && <p className="text-amber-800">An admin must approve these order terms.</p>}
    </div>}
    {!linking && <dl className="grid grid-cols-2 gap-x-2 gap-y-1 text-xs">
      {advance && <><dt className="text-slate-500">Advance requested now</dt><dd className="text-right font-semibold text-slate-800">{money(action.amount_inr!)}</dd><dt className="text-slate-500">Order total</dt><dd className="text-right text-slate-800">{money(action.total_inr!)}</dd>{Number(action.pickup_fee_inr) > 0 && <><dt className="text-slate-500">Pickup included in advance</dt><dd className="text-right text-slate-800">{money(action.pickup_fee_inr!)}</dd></>}</>}
      {payment && <><dt className="text-slate-500">Payment received</dt><dd className="text-right font-semibold text-slate-800">{money(action.amount_inr!)} · UPI QR</dd>
        <dt className="text-slate-500">Recorded paid amount</dt><dd className="text-right text-slate-800">{money(action.paid_before_inr)} → {money(action.paid_after_inr)}</dd>
        <dt className="text-slate-500">Status</dt><dd className="text-right text-slate-800">{action.status_before.replaceAll('_', ' ')} → {action.status_after.replaceAll('_', ' ')}</dd></>}
      {pickup && <><dt className="text-slate-500">Pickup fee</dt><dd className="text-right font-semibold text-slate-800">{money(action.pickup_fee_inr!)} added to balance</dd><dt className="text-slate-500">Order total</dt><dd className="text-right text-slate-800">{money(action.total_before_inr!)} → {money(action.total_after_inr!)}</dd></>}
      <dt className="text-slate-500">{advance ? 'Balance after this payment' : 'Remaining balance'}</dt><dd className="text-right font-semibold text-slate-800">{money(action.balance_after_inr)}</dd>
    </dl>}
    <p className="text-xs leading-relaxed text-slate-600">{linking ? 'Preserves recorded payments, card details and delivery address. No payment is recorded and no customer message is sent.' : terms && !payment ? 'Saves the reviewed order terms. This does not record payment or send a customer message.' : advance ? `${action.method === 'UPI QR' ? 'Sends the blue QR image alone, then the payment explanation as a separate message.' : `Sends a ${action.method || 'payment request'} in WhatsApp.`} This does not mark payment received. The balance is due ${action.payment_plan === 'cod' ? 'on delivery, including the agreed COD charge' : 'when the card is ready, before dispatch'}.` : pickup ? (action.pickup_address_available ? 'Reuses the saved address and tells the customer our team will call to verify it. Collection is not booked yet.' : 'Sends the secure address form, then our team verifies the address before arranging collection.') : payment ? 'Sends a payment and order confirmation.' : ''} {!linking && (!terms || payment) && !advance && !pickup && (action.send_details ? 'Sends the approved card and delivery details form if it has not already been requested.' : 'The customer has already submitted their details.')}</p>
    {entry.result?.order_linked && <p className="rounded-lg bg-emerald-50 p-2 text-xs font-medium text-emerald-800">Order linked · change recorded in order history</p>}
    {entry.result?.order_saved && <p className="rounded-lg bg-emerald-50 p-2 text-xs font-medium text-emerald-800">Order saved · {action.order_number} · changes recorded in order history</p>}
    {entry.result?.pickup_saved && <p className="rounded-lg bg-emerald-50 p-2 text-xs font-medium text-emerald-800">Pickup added · existing payments preserved · address verification queued</p>}
    {entry.result?.ledger_saved && <p className="rounded-lg bg-emerald-50 p-2 text-xs font-medium text-emerald-800">Payment recorded and order confirmed · {entry.result.executed_at && new Date(entry.result.executed_at).toLocaleString('en-IN')}</p>}
    {entry.result?.notifications?.map(item => <p key={item.kind} className="text-xs text-slate-600">{item.kind === 'payment_request' ? 'Payment request' : item.kind === 'payment_explanation' ? 'Payment explanation' : item.kind === 'details' ? 'Details form' : item.kind === 'pickup' ? 'Pickup update' : 'Confirmation'}: {item.kind === 'payment_request' && item.status === 'sent' ? 'Accepted by WhatsApp · check the order for payment status' : labels[item.status] || item.status}</p>)}
    {recoverable && <button disabled={disabled} onClick={() => onRetry(entry.id)} className="rounded-lg border border-indigo-200 bg-white px-3 py-2 text-xs font-medium text-indigo-700 disabled:opacity-40">Retry unsent notifications</button>}
    {ready && <>
      {payment && (canVerifyPayment ? <>
        {hasScreenshot ? <div className="space-y-2 rounded-lg bg-white p-3 text-xs text-slate-700">
          <p className="font-medium">Payment screenshot attached</p>
          <p>{evidence.reference ? `Transaction reference read from screenshot: ${evidence.reference}` : 'UTR is not visible. The screenshot will be saved with your receipt confirmation.'}</p>
          {evidence.observed_amount_paise != null && <p>Screenshot amount: {money(String(evidence.observed_amount_paise / 100))}{evidence.observed_amount_paise !== Math.round(Number(action.amount_inr) * 100) && <span className="mt-1 block text-amber-800">This differs from the amount being recorded. Confirm the actual amount received; ask Mira to correct it if needed.</span>}</p>}
          {evidence.payment_state && evidence.payment_state !== 'success' && <p className="text-amber-800">The screenshot does not show a successful payment. Check your bank receipt before confirming.</p>}
          <details><summary className="cursor-pointer">View payment screenshot</summary><img src={miraApi.receiptUrl(conversationId, entry.id)} alt="Payment screenshot used for this receipt" className="mt-2 max-h-80 max-w-full rounded-lg object-contain" /></details>
        </div> : <p className="text-xs text-slate-600">{evidence === undefined || evidence === null ? 'Reading the payment screenshot…' : evidence.status === 'ambiguous' ? 'Several receipts need clarification. Tell Mira which payment to use, or enter its reference.' : 'No readable payment receipt found. Add the screenshot to this chat, or enter the reference below.'}</p>}
        {evidence?.status === 'unavailable' && <button disabled={disabled} onClick={() => onReadReceipt(entry.id)} className="text-xs text-indigo-700 underline">Retry reading screenshot</button>}
        {hasScreenshot ? <details><summary className="cursor-pointer text-xs text-slate-600">Edit transaction reference (optional)</summary><label className="mt-2 block text-xs text-slate-700">Bank transaction reference / UTR<input aria-label="Bank transaction reference / UTR" value={reference} maxLength={64} onChange={event => setReference(event.target.value)} className="mt-1 block w-full rounded-lg border border-indigo-200 bg-white p-2 text-sm" /></label></details> : <label className="block text-xs font-medium text-slate-700">Bank transaction reference / UTR<input aria-label="Bank transaction reference / UTR" value={reference} maxLength={64} onChange={event => setReference(event.target.value)} className="mt-1 block w-full rounded-lg border border-indigo-200 bg-white p-2 text-sm" /></label>}
        <label className="flex items-start gap-2 text-xs leading-relaxed text-slate-700"><input type="checkbox" checked={confirmed} onChange={event => setConfirmed(event.target.checked)} className="mt-0.5" />I have checked that this payment was received.</label>
      </> : <p className="text-xs text-amber-800">An admin must review and confirm this payment.</p>)}
      <button disabled={!eligible} onClick={() => onExecute(entry.id, confirmed, reference.trim(), entry.result!.review_token!)} className="rounded-lg bg-indigo-600 px-3 py-2 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-40">{linking ? 'Verify ownership & link order' : terms && !payment ? 'Save order terms' : action.kind === 'create_paid_order' ? 'Create order, record receipt & send details' : advance ? 'Send advance payment request' : payment ? 'Confirm payment & send details' : pickup ? 'Add ₹400 pickup & notify customer' : 'Send details form'}</button>
      <p className="text-[11px] text-slate-500">{advance ? 'Records the payment request. The current handler is unchanged.' : 'Records the action in the order audit. The current handler is unchanged.'}</p>
    </>}
  </section>;
}
