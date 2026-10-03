import { useEffect, useState } from 'react';
import { FileText, ExternalLink } from 'lucide-react';

export default function MiraDocumentPreview({ url, title, previewUrl, bytes, onReady }: {
  url: string; title: string; previewUrl?: string; bytes?: number; onReady: (ready: boolean) => void;
}) {
  const [state, setState] = useState<'loading' | 'ready' | 'failed'>('loading');
  useEffect(() => {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 10000);
    let active = true;
    onReady(false);
    fetch(url, { method: 'HEAD', signal: controller.signal, credentials: 'omit' })
      .then(response => {
        if (!response.ok || !response.headers.get('content-type')?.includes('application/pdf')) throw new Error('PDF unavailable');
        if (active) { setState('ready'); onReady(true); }
      }).catch(() => { if (active) { setState('failed'); onReady(false); } })
      .finally(() => window.clearTimeout(timeout));
    return () => { active = false; controller.abort(); window.clearTimeout(timeout); };
  }, [url, onReady]);
  return <div className="flex items-start gap-3 rounded-lg border border-slate-200 bg-white p-3">
    {previewUrl ? <img src={previewUrl} alt="Catalogue cover" className="w-16 shrink-0 rounded border border-slate-100" /> : <FileText className="shrink-0 text-indigo-600" size={28} />}
    <div className="min-w-0 space-y-1.5 text-xs">
      <p className="font-medium text-slate-800">PDF{bytes ? ` · ${(bytes / 1000000).toFixed(1)} MB` : ''}</p>
      <a href={url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-indigo-700 underline">Open catalogue <ExternalLink size={12} /><span className="sr-only">: {title} (new tab)</span></a>
      <p role={state === 'failed' ? 'alert' : 'status'} className={state === 'failed' ? 'text-red-700' : 'text-slate-500'}>{state === 'failed' ? 'PDF could not load. Refresh the panel before sending.' : state === 'ready' ? 'Catalogue is ready to send.' : 'Checking catalogue…'}</p>
    </div>
  </div>;
}
