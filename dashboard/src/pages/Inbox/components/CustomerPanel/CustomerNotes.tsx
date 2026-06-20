/**
 * CarbonCraft Inbox - Customer Notes
 *
 * A private, persistent agent note about the customer. Auto-saves on blur.
 */

import { memo, useEffect, useRef, useState } from 'react';
import { Loader2, Check } from 'lucide-react';
import { useCustomer, useUpdateCustomer } from '../../../../hooks/useApi';

interface CustomerNotesProps {
  customerId: string;
}

function CustomerNotes({ customerId }: CustomerNotesProps) {
  const { data: full } = useCustomer(customerId);
  const update = useUpdateCustomer();
  const [value, setValue] = useState('');
  const [saved, setSaved] = useState(false);
  // Hydrate the textarea once per customer (so a post-save refetch doesn't clobber
  // edits or the "Saved" flash, and switching customers reloads the right note).
  const hydratedFor = useRef<string | null>(null);

  const serverNotes = full?.notes ?? '';

  useEffect(() => {
    if (full && hydratedFor.current !== customerId) {
      setValue(full.notes ?? '');
      hydratedFor.current = customerId;
      setSaved(false);
    }
  }, [full, customerId]);

  const dirty = value !== serverNotes;

  const handleBlur = () => {
    if (!dirty) return;
    update.mutate(
      { id: customerId, updates: { notes: value } },
      { onSuccess: () => { setSaved(true); window.setTimeout(() => setSaved(false), 1500); } }
    );
  };

  return (
    <div>
      <div className="flex items-center justify-between mb-2">
        <p className="text-[11px] font-semibold text-ink-faint uppercase tracking-wider">Notes</p>
        {update.isPending ? (
          <span className="inline-flex items-center gap-1 text-[11px] text-ink-faint">
            <Loader2 className="w-3 h-3 animate-spin" /> Saving…
          </span>
        ) : saved ? (
          <span className="inline-flex items-center gap-1 text-[11px] text-status-healthy">
            <Check className="w-3 h-3" /> Saved
          </span>
        ) : dirty ? (
          <span className="text-[11px] text-ink-faint">Unsaved · click out to save</span>
        ) : null}
      </div>
      <textarea
        value={value}
        onChange={(e) => setValue(e.target.value)}
        onBlur={handleBlur}
        rows={3}
        placeholder="Add a private note (e.g. wants gold, budget ₹5k)…"
        className="w-full px-3 py-2 text-sm rounded-lg border border-hairline bg-surface-inset text-ink placeholder:text-ink-faint focus:outline-none focus:ring-2 focus:ring-accent focus:border-transparent resize-none"
      />
    </div>
  );
}

export default memo(CustomerNotes);
