import { useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { ArrowDown } from 'lucide-react';

/** Follow the conversation, but never steal the scroll position from a reader. */
export default function MiraTimeline({ children, signature, followVersion }: {
  children: ReactNode; signature: string; followVersion: number;
}) {
  const viewport = useRef<HTMLDivElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);
  const lastFollow = useRef(followVersion);
  const [away, setAway] = useState(false);
  const [seenSignature, setSeenSignature] = useState(signature);
  const updates = signature !== seenSignature;
  const latest = () => {
    pinned.current = true;
    if (viewport.current) viewport.current.scrollTop = viewport.current.scrollHeight;
    setAway(false); setSeenSignature(signature);
  };
  useLayoutEffect(() => {
    if (lastFollow.current !== followVersion) { pinned.current = true; lastFollow.current = followVersion; }
    if (pinned.current) {
      if (viewport.current) viewport.current.scrollTop = viewport.current.scrollHeight;
    }
  }, [signature, followVersion]);
  useLayoutEffect(() => {
    const observer = new ResizeObserver(() => {
      if (pinned.current && viewport.current) viewport.current.scrollTop = viewport.current.scrollHeight;
    });
    if (content.current) observer.observe(content.current);
    if (viewport.current) observer.observe(viewport.current);
    return () => observer.disconnect();
  }, []);
  return <div className="relative min-h-0 flex-1">
    <div ref={viewport} data-testid="mira-timeline" aria-label="Private conversation history" tabIndex={0}
      onScroll={() => { const el = viewport.current!; const near = el.scrollHeight - el.scrollTop - el.clientHeight < 64; pinned.current = near; setAway(!near); if (near) setSeenSignature(signature); }}
      className="h-full overflow-y-auto overscroll-contain [overflow-anchor:none] focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-indigo-300">
      <div ref={content} className="space-y-5 p-4 pb-6">{children}</div>
    </div>
    {away && <button onClick={latest} className="absolute bottom-3 left-1/2 flex -translate-x-1/2 items-center gap-1.5 whitespace-nowrap rounded-full border border-indigo-100 bg-white px-3 py-2 text-xs font-medium text-indigo-700 shadow-md hover:bg-indigo-50"><ArrowDown size={13} />{updates ? 'New updates · Latest' : 'Latest messages'}</button>}
  </div>;
}
