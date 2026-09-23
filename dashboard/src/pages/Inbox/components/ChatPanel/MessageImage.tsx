import { useState } from 'react';
import { Dialog, DialogPanel, DialogTitle } from '@headlessui/react';
import { X, ImageOff } from 'lucide-react';
import { getMediaUrl } from '../../../../services/api';

export function MessageImage({ id, compact = false, onOpen }: {
  id: string; compact?: boolean; onOpen: (id: string) => void;
}) {
  const [failed, setFailed] = useState(false);
  return (
    <button type="button" onClick={() => onOpen(id)} aria-label="Open image"
      className={compact ? 'w-14 h-14 shrink-0 rounded-md overflow-hidden' : 'w-56 max-w-full rounded-xl overflow-hidden'}>
      {failed ? (
        <span className={`flex flex-col items-center justify-center text-ink-muted ${compact ? 'gap-0.5 p-0.5 text-[9px] leading-tight' : 'gap-1 p-2 text-xs'}`}>
          <ImageOff className={compact ? 'w-4 h-4' : 'w-5 h-5'} />Image unavailable
        </span>
      ) : (
        <img src={getMediaUrl(id, undefined, 'preview')} alt="Image preview" loading="lazy" decoding="async"
          width={compact ? 56 : 224} height={compact ? 56 : 224}
          className={compact ? 'w-14 h-14 object-cover' : 'w-56 h-56 object-contain'}
          onError={() => setFailed(true)} />
      )}
    </button>
  );
}

export function MessageImageViewer({ id, onClose }: { id: string; onClose: () => void }) {
  const [failed, setFailed] = useState(false);
  return (
    <Dialog open onClose={onClose} className="fixed inset-0 z-50">
      <div className="fixed inset-0 bg-black/80" aria-hidden="true" />
      <div className="fixed inset-0 flex items-center justify-center p-4">
        <DialogPanel className="relative max-w-full max-h-full rounded-xl bg-surface p-3">
          <div className="flex items-center justify-between gap-6 mb-2">
            <DialogTitle className="text-sm font-medium text-ink">Original image</DialogTitle>
            <button onClick={onClose} aria-label="Close image" className="p-2 rounded-lg hover:bg-surface-subtle"><X className="w-5 h-5" /></button>
          </div>
          {failed ? <p role="status" className="p-8 text-ink-muted">Image unavailable. The original file could not be loaded.</p> :
            <img src={getMediaUrl(id)} alt="Original image" className="max-w-full max-h-[80dvh] object-contain" onError={() => setFailed(true)} />}
        </DialogPanel>
      </div>
    </Dialog>
  );
}
