import { useEffect, useRef, useState } from 'react';
import { Camera, ImageUp, QrCode, ScanLine } from 'lucide-react';
import { at, haptic } from '../telegram';
import { useOpenScanned, useTelegramScan } from '../scanning';
import type { OrderItem } from '../types';
import { OrderTile, useToast } from '../ui';

interface Detected { rawValue: string }
interface Detector { detect(src: CanvasImageSource | ImageBitmap): Promise<Detected[]> }
type DetectorCtor = new (o: { formats: string[] }) => Detector;

function detectorCtor(): DetectorCtor | null {
  return (window as unknown as { BarcodeDetector?: DetectorCtor }).BarcodeDetector ?? null;
}
const FORMATS = ['qr_code', 'code_128', 'code_39', 'ean_13', 'itf'];

export default function Scan() {
  const open = useOpenScanned();
  const tgScan = useTelegramScan();
  const [text, setText] = useState('');
  const [matches, setMatches] = useState<OrderItem[]>([]);
  const [camera, setCamera] = useState(false);
  const ctor = detectorCtor();
  const fileRef = useRef<HTMLInputElement>(null);
  const toast = useToast();

  const submit = async (v: string) => {
    const s = v.trim();
    if (!s) return;
    setMatches(await open(s));
  };

  const fromPhoto = async (f: File | undefined) => {
    if (!f || !ctor) return;
    try {
      const bmp = await createImageBitmap(f);
      const found = await new ctor({ formats: FORMATS }).detect(bmp);
      if (found[0]) await submit(found[0].rawValue);
      else toast.show({ message: 'No code found in that photo. Try closer, in good light', tone: 'error' });
    } catch {
      toast.show({ message: "Couldn't read that photo. Type the code instead", tone: 'error' });
    }
  };

  return (
    <>
      <h1 className="o-hello" style={{ fontSize: 26 }}>Scan</h1>
      <p className="o-sub">Point at the QR on a job slip or a shipping label to open its order.</p>

      {at('6.4') ? (
        <button className="o-btn primary block" style={{ minHeight: 64, fontSize: 17 }} onClick={tgScan}>
          <QrCode size={22} /> Scan with camera
        </button>
      ) : ctor && typeof navigator.mediaDevices?.getUserMedia === 'function' ? (
        camera ? <LiveScanner onCode={(v) => { setCamera(false); void submit(v); }} onClose={() => setCamera(false)} />
          : <button className="o-btn primary block" style={{ minHeight: 64, fontSize: 17 }} onClick={() => setCamera(true)}>
              <Camera size={22} /> Scan with camera
            </button>
      ) : null}

      {!at('6.4') && ctor && (
        <>
          <input ref={fileRef} type="file" accept="image/*" capture="environment" hidden
            onChange={(e) => { void fromPhoto(e.target.files?.[0]); e.target.value = ''; }} />
          <button className="o-btn block" style={{ marginTop: 10 }} onClick={() => fileRef.current?.click()}>
            <ImageUp size={19} /> Read a code from a photo
          </button>
        </>
      )}

      <form style={{ marginTop: 24 }} onSubmit={(e) => { e.preventDefault(); void submit(text); }}>
        <label htmlFor="scan-text" style={{ display: 'block', fontWeight: 500, marginBottom: 6 }}>Or type it</label>
        <div style={{ display: 'flex', gap: 8 }}>
          <input id="scan-text" className="o-input num" value={text} onChange={(e) => setText(e.target.value)}
            placeholder="Code, AWB or phone" autoComplete="off" enterKeyHint="go" />
          <button className="o-btn primary" type="submit" aria-label="Open order"><ScanLine size={20} /></button>
        </div>
      </form>

      {matches.length > 0 && (
        <>
          <h2 className="o-h2">Which one?</h2>
          <div className="o-tiles">{matches.map((m) => <OrderTile key={m.order_number} item={m} showStage />)}</div>
        </>
      )}
    </>
  );
}

function LiveScanner({ onCode, onClose }: { onCode: (v: string) => void; onClose: () => void }) {
  const video = useRef<HTMLVideoElement>(null);
  const [err, setErr] = useState<string | null>(null);
  const cb = useRef(onCode);
  useEffect(() => { cb.current = onCode; });
  useEffect(() => {
    let stream: MediaStream | null = null;
    let stop = false;
    const ctor = detectorCtor();
    (async () => {
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } });
        if (!video.current) return;
        video.current.srcObject = stream;
        await video.current.play();
        const det = new ctor!({ formats: FORMATS });
        while (!stop) {
          const found = video.current ? await det.detect(video.current).catch(() => []) : [];
          if (found[0]?.rawValue) { haptic.success(); cb.current(found[0].rawValue); return; }
          await new Promise((r) => setTimeout(r, 180));
        }
      } catch {
        setErr('Camera blocked. Allow camera access, or type the code below.');
      }
    })();
    return () => { stop = true; stream?.getTracks().forEach((t) => t.stop()); };
  }, []);
  return (
    <div className="o-block" style={{ padding: 8 }}>
      {err ? <p style={{ margin: 8, color: 'var(--danger)' }}>{err}</p>
        : <video ref={video} playsInline muted style={{ width: '100%', borderRadius: 12, background: '#000', aspectRatio: '4 / 3', objectFit: 'cover' }} />}
      <button className="o-btn ghost block small" onClick={onClose}>Stop camera</button>
    </div>
  );
}
