import { Calendar, Tag, Radio } from 'lucide-react';
import { DATE_RANGES, CHANNELS } from './perfUtils';
import type { Brand } from '../../services/api';

interface Props {
  range: string;
  brandId: string;
  channel: string;
  brands?: Brand[];
  onRange: (v: string) => void;
  onBrand: (v: string) => void;
  onChannel: (v: string) => void;
  /** Hide the brand selector (e.g. self-view where it's less useful). */
  hideBrand?: boolean;
}

const selectCls =
  'text-sm border border-gray-200 rounded-lg pl-8 pr-7 py-2 bg-white appearance-none ' +
  'focus:ring-2 focus:ring-primary-500 focus:border-primary-500 cursor-pointer';

/** Brand + channel + date-range selectors shared across the performance pages. */
export default function PerfFilters({
  range,
  brandId,
  channel,
  brands,
  onRange,
  onBrand,
  onChannel,
  hideBrand,
}: Props) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      {!hideBrand && (
        <div className="relative">
          <Tag className="w-4 h-4 text-gray-400 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
          <select value={brandId} onChange={(e) => onBrand(e.target.value)} className={selectCls}>
            <option value="">All Brands</option>
            {(brands || []).map((b) => (
              <option key={b.id} value={b.id}>
                {b.name}
              </option>
            ))}
          </select>
        </div>
      )}

      <div className="relative">
        <Radio className="w-4 h-4 text-gray-400 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
        <select value={channel} onChange={(e) => onChannel(e.target.value)} className={selectCls}>
          {CHANNELS.map((c) => (
            <option key={c.value} value={c.value}>
              {c.label}
            </option>
          ))}
        </select>
      </div>

      <div className="relative">
        <Calendar className="w-4 h-4 text-gray-400 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
        <select value={range} onChange={(e) => onRange(e.target.value)} className={selectCls}>
          {DATE_RANGES.map((r) => (
            <option key={r.value} value={r.value}>
              {r.label}
            </option>
          ))}
        </select>
      </div>
    </div>
  );
}
