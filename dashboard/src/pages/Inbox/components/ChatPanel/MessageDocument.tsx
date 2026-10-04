import { ExternalLink, FileText } from 'lucide-react';
import type { Message } from '../../types';
import { getMediaUrl } from '../../../../services/api';

export default function MessageDocument({ message }: { message: Message }) {
  // Use the authenticated message endpoint, never a customer-supplied URL.
  let filename = 'Document';
  try {
    const path = message.media_url?.replace(/^local:/, '')?.split(/[?#]/)[0];
    const name = decodeURIComponent(path?.split('/').pop() || '');
    if (/\.[a-z0-9]{2,8}$/i.test(name)) filename = name;
  } catch { /* A malformed display name must not hide the attachment. */ }
  const placeholder = /^\[document(?: message)?\](?:\s|$)/i.test(message.content || '');
  if (filename === 'Document' && placeholder) {
    filename = message.content?.replace(/^\[document(?: message)?\]\s*/i, '').trim() || filename;
  }
  return <div className="p-2">
    {message.media_url ? <a
      href={getMediaUrl(message.id)} target="_blank" rel="noopener noreferrer"
      aria-label={`Open document: ${filename} (new tab)`}
      className="flex min-w-0 items-center gap-3 rounded-xl border border-black/5 bg-white/65 p-3 text-ink hover:bg-white/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
    >
      <FileText aria-hidden="true" className="h-8 w-8 shrink-0 text-accent" />
      <span className="min-w-0 flex-1">
        <span className="block break-words text-sm font-medium [overflow-wrap:anywhere]">{filename}</span>
        <span className="mt-1 block text-xs text-ink-muted">{filename.toLowerCase().endsWith('.pdf') ? 'PDF document' : 'Document'} · Open file</span>
      </span>
      <ExternalLink aria-hidden="true" className="h-4 w-4 shrink-0 text-ink-muted" />
    </a> : <p role="status" className="flex items-center gap-2 p-2 text-sm text-ink-muted"><FileText aria-hidden="true" className="h-5 w-5" />Document unavailable</p>}
    {message.content && !placeholder && <p className="mt-1 whitespace-pre-wrap break-words px-2 py-1 text-sm leading-relaxed [overflow-wrap:anywhere]">{message.content}</p>}
  </div>;
}
