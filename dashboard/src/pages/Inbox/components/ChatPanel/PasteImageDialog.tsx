import { useEffect, useRef, useState } from 'react';
import { Dialog, DialogPanel, DialogTitle } from '@headlessui/react';
import { Loader2, X } from 'lucide-react';

export default function PasteImageDialog({ file, recipient, initialCaption, onClose, onSend }: {
  file: File; recipient: string; initialCaption: string;
  onClose: () => void; onSend: (caption: string) => Promise<void>;
}) {
  const [url, setUrl] = useState('');
  const [caption, setCaption] = useState(initialCaption);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);
  const busy = useRef(false);
  useEffect(() => {
    // Preview stays on this device. No base64 copy, upload, or browser storage.
    const preview = URL.createObjectURL(file);
    setUrl(preview);
    return () => URL.revokeObjectURL(preview);
  }, [file]);
  const send = async () => {
    if (busy.current || !loaded || caption.length > 1024) return;
    busy.current = true;
    setSending(true);
    setError(null);
    try {
      await onSend(caption.trim());
    } catch (cause: any) {
      const detail = cause?.response?.data?.detail;
      const reason = typeof detail === 'string' ? detail : detail?.message;
      setError(reason || 'Could not send the image. Your image and caption are still here.');
    } finally {
      busy.current = false;
      setSending(false);
    }
  };
  return (
    <Dialog open onClose={() => { if (!busy.current) onClose(); }} className="fixed inset-0 z-50">
      <div className="fixed inset-0 bg-black/60" aria-hidden="true" />
      <div className="fixed inset-0 flex items-center justify-center p-4">
        <DialogPanel className="w-full max-w-lg max-h-[90dvh] overflow-y-auto rounded-xl bg-surface p-4 shadow-card">
          <div className="flex items-center justify-between gap-3">
            <DialogTitle className="font-semibold text-ink">Send image to {recipient}</DialogTitle>
            <button aria-label="Cancel image" disabled={sending} onClick={onClose} className="p-2 rounded-lg hover:bg-surface-subtle disabled:opacity-50"><X className="w-5 h-5" /></button>
          </div>
          {url && <img src={url} alt="Pasted image preview" className="my-3 max-h-[45dvh] w-full object-contain rounded-lg"
            onLoad={() => setLoaded(true)} onError={() => { setLoaded(false); setError('This image could not be opened. Copy the screenshot again.'); }} />}
          <label className="block text-sm text-ink-muted" htmlFor="pasted-image-caption">Caption (optional)</label>
          <textarea id="pasted-image-caption" value={caption} onChange={e => setCaption(e.target.value)} disabled={sending}
            maxLength={1024} rows={2} className="mt-1 w-full rounded-lg border border-hairline bg-surface p-2 text-ink" />
          {caption.length > 1024 && <p role="alert" className="text-sm text-red-600">Shorten the caption to 1,024 characters before sending.</p>}
          {error && <p role="alert" className="mt-2 text-sm text-red-600">{error}</p>}
          <div className="mt-3 flex justify-end gap-2">
            <button onClick={onClose} disabled={sending} className="rounded-lg px-3 py-2 text-ink-muted disabled:opacity-50">Cancel</button>
            <button onClick={send} disabled={sending || !loaded || caption.length > 1024}
              className="flex items-center gap-2 rounded-lg bg-accent px-4 py-2 text-white disabled:opacity-50">
              {sending && <Loader2 className="w-4 h-4 animate-spin" />}{sending ? 'Sending…' : 'Send image'}
            </button>
          </div>
        </DialogPanel>
      </div>
    </Dialog>
  );
}
