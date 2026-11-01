import { useState } from 'react';
import { Check, ChevronDown, Sparkles } from 'lucide-react';
import { miraApi, type MiraEntry } from '../../../../services/miraApi';
import MiraEngineering from './MiraEngineering';
import MiraLessonNote from './MiraLessonNote';
import MiraTaskReview from './MiraTaskReview';
import MiraTextarea from './MiraTextarea';
import MiraDocumentPreview from './MiraDocumentPreview';
const when = (date: string) => new Date(date).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
const smallButton = 'rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40';

export default function MiraEntryCard({ entry, conversationId, disabled, windowOpen, canVerifyPayment, onExecute, onRetry, onReadReceipt, onSend, onReview, onReuse, onEngineering }: { entry: MiraEntry; conversationId: string; disabled: boolean; windowOpen: boolean; canVerifyPayment: boolean; onExecute: (id: string, confirmed: boolean, reference: string, token: string) => Promise<void>; onReadReceipt: (id: string) => Promise<void>; onRetry: (id: string) => Promise<void>; onSend: (id: string, text: string) => Promise<void>; onReview: (id: string, token: string) => Promise<void>; onReuse: (text: string) => void; onEngineering: (id: string, action: 'release' | 'cancel', packageId?: string) => Promise<void> }) {
  const [editedText, setText] = useState<string | null>(null);
  const text = editedText ?? entry.result?.draft ?? '';
  const [confirmation, setConfirmation] = useState<string | null>(null);
  const confirm = confirmation === entry.status;
  const setConfirm = (value: boolean) => setConfirmation(value ? entry.status : null);
  const [expanded, setExpanded] = useState(false);
  const [imageLoaded, setImageLoaded] = useState(false);
  const [imageFailed, setImageFailed] = useState(false);
  const isDesign = entry.kind === 'design';
  const resource = entry.result?.resource;
  const hasMedia = isDesign || !!resource;
  const mediaLabel = resource?.type === 'document' ? 'PDF' : resource?.type === 'video' ? 'video' : 'image';
  const cannotSend = disabled || !windowOpen || !text.trim() || (hasMedia && !imageLoaded);
  const ready = entry.status === 'ready';
  const [lastStatus, setLastStatus] = useState(entry.status);
  if (lastStatus !== entry.status) { setLastStatus(entry.status); setConfirmation(null); }
  const complete = ['sent', 'completed'].includes(entry.status);
  const displayBody = !complete || expanded;
  const action = entry.result?.action_preview;
  const money = (value: string) => Number(value).toLocaleString('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 2 });
  const receipt = action?.kind === 'send_advance_request' ? `${money(action.amount_inr!)} advance request accepted by WhatsApp. Check the order for payment status.` : action?.kind === 'add_pickup' ? `Pickup added. Remaining balance ${money(action.balance_after_inr)}. Address verification queued.` : ['record_qr_advance', 'create_paid_order'].includes(action?.kind || '') ? `${money(action!.amount_inr!)} received. Order ${action!.order_number} confirmed.` : entry.result?.approved_text || entry.result?.answer || 'Completed. Expand to see the recorded result.';
  const labels: Record<string, string> = { eng_queued: 'Engineering queued', eng_working: 'Engineering in progress', eng_review: 'Release review needed', eng_release: 'Release queued', eng_deploying: 'Publishing repair', eng_failed: 'Engineering needs attention', eng_cancelled: 'Engineering cancelled', needs_information: 'Information needed', capability_missing: 'Capability requested', executing: 'Executing reviewed task', completed: 'Task completed', action_review_needed: 'Review notification results before taking another action.', queued: 'Waiting for Mira', running: 'Mira is preparing a reply', ready: 'Ready for review', needs_changes: 'Preview needs corrections', stale: entry.result?.review_context_token ? 'Saved draft · review the latest chat' : 'Context changed. Ask for a fresh draft.', sent: 'Sent by your team', sending: 'Send in progress. Do not resend.', unknown: 'Delivery uncertain. Check the customer chat before taking another action.', failed: entry.result?.error === 'model_timeout' ? 'Preparation timed out. No action was executed.' : 'Preparation failed. No action was executed.' };
  if (isDesign) Object.assign(labels, { queued: 'Image queued', running: 'Creating your private preview', stale: 'Review this preview against the latest chat.' });
  return <article data-mira-entry={entry.id} className="space-y-3">
    <div className="ml-8 rounded-2xl rounded-tr-md border border-indigo-100 bg-indigo-50/70 px-3.5 py-3">
    <div className="flex justify-between gap-3 text-[11px] text-slate-500"><span>{entry.author}</span><time dateTime={entry.created_at} className="shrink-0">{when(entry.created_at)}</time></div>
    <p className={`mt-1.5 whitespace-pre-wrap break-words text-sm leading-relaxed text-slate-800 ${complete && !expanded ? 'line-clamp-3' : ''}`}>{entry.content}</p>
    </div>
    <div className="mr-3 space-y-3 rounded-2xl rounded-tl-md border border-slate-200 bg-white p-3.5">
    <div>
      <div className="mb-2 flex items-center justify-between gap-2 text-xs"><span className="flex items-center gap-1.5 font-semibold text-indigo-700"><Sparkles size={14} /> Mira</span>{complete ? <button aria-label={labels[entry.status]} aria-expanded={expanded} onClick={() => setExpanded(!expanded)} className="flex items-center gap-1.5 rounded-md px-1 py-0.5 text-emerald-700 hover:bg-emerald-50"><Check size={13} /><span role="status">{labels[entry.status]}</span><ChevronDown size={13} className={expanded ? 'rotate-180' : ''} /></button> : <span className={`text-right text-[11px] ${['failed', 'unknown', 'action_review_needed'].includes(entry.status) ? 'text-amber-800' : 'text-slate-500'}`} role="status">{labels[entry.status] || entry.status}</span>}</div>
      {!displayBody && <p className="line-clamp-2 whitespace-pre-wrap break-words text-sm leading-relaxed text-slate-600">{receipt}</p>}
      {displayBody && !entry.status.startsWith('eng_') && entry.result?.answer && <p className="whitespace-pre-wrap break-words text-sm leading-relaxed text-slate-700">{entry.result.answer}</p>}
      {displayBody && !!entry.result?.next_actions?.length && <ul className="mt-3 list-disc space-y-1 pl-4 text-xs leading-relaxed text-slate-500">{entry.result.next_actions.map((action, i) => <li key={i}>{action}</li>)}</ul>}
    </div>
    {entry.result?.lesson && <MiraLessonNote key={entry.result.lesson.id} lesson={entry.result.lesson} canUndo={!!canVerifyPayment} />}
    {(['failed', 'needs_changes', 'needs_information', 'capability_missing'].includes(entry.status) || (entry.status === 'stale' && !entry.result?.review_context_token)) && <button disabled={disabled} onClick={() => onReuse(entry.status === 'needs_changes' ? `Refine the previous preview. Original request: ${entry.content}\nCorrect these visual issues: ${entry.result?.answer || ''}`.slice(0, 2000) : entry.content)} className={`${smallButton} mt-2`}>{entry.status === 'needs_changes' ? 'Refine this preview' : 'Use this request again'}</button>}
    {entry.result?.engineering && <MiraEngineering key={entry.result.engineering.package_id || entry.id} entry={entry} disabled={disabled} isAdmin={canVerifyPayment} onDecision={(action, packageId) => onEngineering(entry.id, action, packageId)} />}
    {displayBody && entry.result?.action_preview && <MiraTaskReview key={`${entry.status}:${entry.result.review_token || ""}`} entry={entry} conversationId={conversationId} onReadReceipt={onReadReceipt} disabled={disabled || (!windowOpen && !entry.result?.action_preview?.order_after && entry.result?.action_preview?.kind !== 'link_order')} canVerifyPayment={canVerifyPayment} onExecute={onExecute} onRetry={onRetry} />}
    {displayBody && isDesign && entry.result?.has_preview && <div className="space-y-2">
      <img src={miraApi.previewUrl(conversationId, entry.id)} alt="Mira’s private customised card concept" onLoad={() => setImageLoaded(true)} onError={() => { setImageLoaded(false); setImageFailed(true); }} className="max-h-[480px] w-full rounded-xl border border-slate-200 bg-white object-contain" />
      {imageFailed && <p role="alert" className="text-xs text-red-700">Preview could not load. Refresh the panel before sending.</p>}
      <p className="text-xs text-slate-500">Private concept · the existing order design is unchanged.</p>
      <details className="text-xs text-slate-500"><summary className="cursor-pointer">Design brief</summary><p className="mt-2 whitespace-pre-wrap">{entry.result.design_request?.brief}</p></details>

      {entry.result.error === 'media_upload_failed' && <p role="alert" className="text-xs text-amber-900">Image upload failed before a message was sent. You can review and try sending again.</p>}
    </div>}
    {displayBody && resource && <div className="space-y-2 rounded-xl border border-slate-200 bg-slate-50 p-3">
      <p className="text-xs font-semibold text-slate-800">{resource.title}</p>
      {resource.type === 'document'
        ? <MiraDocumentPreview key={resource.url} url={resource.url} title={resource.title} previewUrl={resource.preview_url} bytes={resource.bytes} onReady={setImageLoaded} />
        : resource.type === 'video'
        ? <video controls preload="metadata" playsInline aria-label={resource.title} src={resource.url} onLoadedMetadata={() => { setImageLoaded(true); setImageFailed(false); }} onError={() => { setImageLoaded(false); setImageFailed(true); }} className="max-h-[300px] w-full rounded-lg bg-slate-900" />
        : <img src={resource.url} alt={resource.title} onLoad={() => { setImageLoaded(true); setImageFailed(false); }} onError={() => { setImageLoaded(false); setImageFailed(true); }} className="max-h-[300px] w-full rounded-lg object-contain" />}
      <p className="text-xs text-slate-500">{resource.type === 'document' ? 'The full PDF and caption will be sent together.' : resource.type === 'video' ? 'The actual video and caption will be sent together.' : resource.id === 'order_guide' ? 'The thumbnail and guide link will be sent together.' : 'The selected image and caption will be sent together.'}</p>
      {entry.result?.error === 'media_upload_failed' && <p role="alert" className="text-xs text-amber-900">Attachment upload failed before a message was sent. You can review and try sending again.</p>}
      {imageFailed && <p role="alert" className="text-xs text-red-700">Attachment preview could not load. Refresh the panel before sending.</p>}
    </div>}
    {displayBody && entry.status === 'stale' && entry.result?.review_context_token && <div className="rounded-lg bg-amber-50 p-3 text-xs text-amber-900"><p>The conversation or instructions changed. Check the latest customer chat and this saved draft before keeping it. Nothing will be sent by keeping it.</p><button disabled={disabled || (hasMedia && !imageLoaded)} onClick={() => onReview(entry.id, entry.result!.review_context_token!)} className={`${smallButton} mt-2`}>{isDesign ? 'Keep preview for current chat' : 'Keep draft for current chat'}</button></div>}
    {displayBody && !!entry.result?.draft && <div className="rounded-xl border border-indigo-100 bg-indigo-50/50 p-3">
      <label htmlFor={`draft-${entry.id}`} className="mb-2 block text-[11px] font-semibold text-indigo-700">{entry.status === 'sent' ? 'Message sent to customer' : ready ? 'Customer reply · review before sending' : 'Previous draft · cannot send'}</label>
      {ready ? <MiraTextarea id={`draft-${entry.id}`} maxLength={hasMedia ? 1024 : 1600} value={text} onChange={e => { setText(e.target.value); setConfirm(false); }} className="w-full resize-none rounded-lg border border-indigo-100 bg-white p-3 text-sm leading-relaxed text-slate-800 focus:outline-none focus:ring-2 focus:ring-indigo-300" /> : <p className="whitespace-pre-wrap break-words text-sm leading-relaxed text-slate-700">{entry.result.approved_text || text}</p>}
      {ready && <div className="mt-2">
        {confirm ? <div className="space-y-2"><p className="text-xs text-slate-600">{hasMedia ? `Send this ${mediaLabel} and caption to the customer?` : 'Send this exact text to the customer?'} The current handler is unchanged.</p><div className="flex gap-2"><button disabled={cannotSend} onClick={() => onSend(entry.id, text)} className="rounded-lg bg-indigo-600 px-3 py-2 text-xs font-medium text-white disabled:opacity-40">Confirm send</button><button disabled={disabled} onClick={() => setConfirm(false)} className={smallButton}>Keep reviewing</button></div></div>
          : <button disabled={cannotSend} onClick={() => setConfirm(true)} className="rounded-lg bg-indigo-600 px-3 py-2 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-40">{hasMedia ? `Review & send ${mediaLabel}` : 'Review & send'}</button>}
      </div>}
    </div>}
    </div>
  </article>;
}
