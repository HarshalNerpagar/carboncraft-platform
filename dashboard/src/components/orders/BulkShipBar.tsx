/**
 * BulkShipBar — sticky action bar shown on the Orders page when one or more
 * orders are selected. "Ship together" consolidates them into one shipment
 * (the dialog excludes any that don't share the same brand/address/payment).
 */

import { useState } from 'react';
import { Truck, X } from 'lucide-react';
import Button from '../ui/Button';
import CreateShipmentDialog from './CreateShipmentDialog';

interface Props {
  orderIds: string[];
  onClear: () => void;
}

export default function BulkShipBar({ orderIds, onClear }: Props) {
  const [open, setOpen] = useState(false);
  if (orderIds.length === 0) return null;

  return (
    <>
      <div className="fixed bottom-4 left-1/2 -translate-x-1/2 z-40 flex items-center gap-3 bg-gray-900 text-white rounded-full shadow-xl pl-5 pr-2 py-2">
        <span className="text-sm font-medium whitespace-nowrap">{orderIds.length} selected</span>
        <Button size="sm" onClick={() => setOpen(true)}>
          <Truck className="w-4 h-4 mr-1.5" />
          Ship together
        </Button>
        <button onClick={onClear} className="p-1.5 hover:bg-white/10 rounded-full" aria-label="Clear selection">
          <X className="w-4 h-4" />
        </button>
      </div>
      {open && (
        <CreateShipmentDialog
          orderIds={orderIds}
          onClose={() => setOpen(false)}
          onCreated={() => {
            setOpen(false);
            onClear();
          }}
        />
      )}
    </>
  );
}
