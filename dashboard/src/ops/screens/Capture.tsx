import { useEffect, useRef, useState } from 'react';
import { motion } from 'framer-motion';
import { useLocation, useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { Camera, RotateCcw, Upload, X } from 'lucide-react';
import { api, asApiError } from '../api';
import { keys, useOrder } from '../hooks';
import { cx, prefersReducedMotion } from '../lib';
import { haptic } from '../telegram';
import { useToast } from '../ui';

const KINDS = [
  { key: 'proof_photo', label: 'Finished card' },
  { key: 'card_photo', label: "Customer's card" },
  { key: 'other', label: 'Other' },
];
const MAX_EDGE = 2048;

/** Phone photos are 3–8 MB; shrink to ≤ 2048 px JPEG before upload (fast on mobile data). Falls back to the
 *  original file when the browser cannot decode it (e.g. HEIC on some Androids). */
async function shrink(file: File): Promise<Blob> {
  try {
    const bmp = await createImageBitmap(file, { imageOrientation: 'from-image' });
    const scale = Math.min(1, MAX_EDGE / Math.max(bmp.width, bmp.height));
    if (scale === 1 && file.size < 1_500_000 && file.type === 'image/jpeg') return file;
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(bmp.width * scale);
    canvas.height = Math.round(bmp.height * scale);
    canvas.getContext('2d')!.drawImage(bmp, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise<Blob | null>((r) => canvas.toBlob(r, 'image/jpeg', 0.86));
    return blob ?? file;
  } catch {
    return file;
  }
}

export default function Capture({ orderNumber }: { orderNumber: string }) {
  const navigate = useNavigate();
  const location = useLocation();
  const qc = useQueryClient();
  const toast = useToast();
  const { data: order } = useOrder(orderNumber);
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<Blob | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [kind, setKind] = useState('proof_photo');
  const [progress, setProgress] = useState<number | null>(null);
  const canMakeMade = !!order?.transitions.some((t) => t.name === 'made');
  const [markMade, setMarkMade] = useState(true);
  const reduced = prefersReducedMotion();

  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview); }, [preview]);
  useEffect(() => { input.current?.click(); }, []);  // straight to the camera

  const back = () => navigate(`/ops/o/${encodeURIComponent(orderNumber)}`, { replace: true, state: location.state });

  const pick = async (f: File | undefined) => {
    if (!f) return;
    haptic.tap();
    const small = await shrink(f);
    setFile(small);
    setPreview(URL.createObjectURL(small));
  };

  const upload = async () => {
    if (!file) return;
    setProgress(0);
    try {
      const made = canMakeMade && markMade && kind === 'proof_photo';
      const r = await api.photo(orderNumber, file, { kind, markMade: made, expectedVersion: order?.version ?? null }, setProgress);
      qc.setQueryData(keys.order(orderNumber), r.order);
      void qc.invalidateQueries({ queryKey: ['ops', 'orders'] });
      void qc.invalidateQueries({ queryKey: keys.summary });
      if (r.made && !r.made.ok) {
        haptic.warn();
        toast.show({ message: `Photo added. Not marked made: ${r.made.message}`, tone: 'error' });
      } else {
        haptic.success();
        toast.show({ message: r.made?.ok ? 'Photo added and marked made' : r.message });
      }
      back();
    } catch (e) {
      haptic.error();
      setProgress(null);
      toast.show({ message: asApiError(e).message, tone: 'error' });
    }
  };

  return (
    <motion.div className="o-sheet" style={{ top: 0, maxHeight: 'none', borderRadius: 0, zIndex: 50 }} role="dialog" aria-label="Add photo"
      initial={reduced ? { opacity: 0 } : { y: 40, opacity: 0 }} animate={{ y: 0, opacity: 1 }} exit={{ opacity: 0 }}>
      <div className="body" style={{ paddingTop: 'calc(var(--safe-top) + 12px)' }}>
        <header className="o-sheet-head">
          <div style={{ flex: 1 }}>
            <div className="muted" style={{ fontSize: 13.5 }}>Photo for</div>
            <div className="code num">{orderNumber}</div>
          </div>
          <button className="o-icon-btn" onClick={back} aria-label="Cancel"><X size={22} /></button>
        </header>

        <input ref={input} type="file" accept="image/*" capture="environment" hidden
          onChange={(e) => { void pick(e.target.files?.[0]); e.target.value = ''; }} />

        {preview ? (
          <img src={preview} alt="Preview" style={{ width: '100%', maxHeight: '48vh', objectFit: 'contain', borderRadius: 18, background: 'var(--surface)' }} />
        ) : (
          <button className="o-block" style={{ width: '100%', minHeight: 220, display: 'grid', placeItems: 'center', gap: 8 }} onClick={() => input.current?.click()}>
            <Camera size={40} style={{ color: 'var(--brass)' }} />
            <span style={{ fontWeight: 600 }}>Take a photo</span>
            <span className="faint" style={{ fontSize: 13.5 }}>It goes to our server, not to the chat.</span>
          </button>
        )}

        <div className="o-chips" role="radiogroup" aria-label="What is in the photo" style={{ marginTop: 14 }}>
          {KINDS.map((k) => (
            <button key={k.key} type="button" role="radio" aria-checked={kind === k.key} aria-pressed={kind === k.key}
              className="o-chip" onClick={() => { haptic.select(); setKind(k.key); }}>{k.label}</button>
          ))}
        </div>

        {canMakeMade && kind === 'proof_photo' && (
          <label className="o-toggle" style={{ marginTop: 12 }}>
            <span><strong>Also mark made</strong><br /><span className="muted" style={{ fontSize: 13.5 }}>The card is finished</span></span>
            <button type="button" role="switch" aria-checked={markMade} className="o-switch" onClick={() => { haptic.select(); setMarkMade((m) => !m); }} />
          </label>
        )}

        {progress != null && (
          <div className="o-bar" style={{ marginTop: 16 }} role="progressbar" aria-valuenow={Math.round(progress * 100)} aria-valuemin={0} aria-valuemax={100}>
            <i style={{ width: `${Math.max(4, progress * 100)}%`, background: 'var(--brass-fill)', transition: 'width .2s' }} />
          </div>
        )}

        <div className="o-actions" style={{ marginTop: 16 }}>
          <button className={cx('o-btn block', canMakeMade && markMade && kind === 'proof_photo' ? 'success' : 'primary')}
            disabled={!file || progress != null} onClick={upload}>
            <Upload size={18} />
            {progress != null ? `Uploading ${Math.round(progress * 100)}%` : canMakeMade && markMade && kind === 'proof_photo' ? 'Upload and mark made' : 'Upload photo'}
          </button>
          {preview && progress == null && (
            <button className="o-btn ghost block small" onClick={() => input.current?.click()}><RotateCcw size={16} /> Retake</button>
          )}
        </div>
      </div>
    </motion.div>
  );
}
