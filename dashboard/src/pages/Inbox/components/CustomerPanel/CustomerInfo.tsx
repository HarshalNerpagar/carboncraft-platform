/**
 * CarbonCraft Inbox - Customer Info Component
 *
 * Displays customer name, phone, lead status, and lead score.
 */

import { memo } from 'react';
import clsx from 'clsx';
import type { Customer } from '../../types';

interface CustomerInfoProps {
  customer?: Customer;
}

function CustomerInfo({ customer }: CustomerInfoProps) {
  return (
    <>
      {/* Name */}
      <div>
        <label className="text-xs text-gray-500 uppercase tracking-wide">Name</label>
        <p className="text-sm text-gray-900 mt-1 font-medium">
          {customer?.name || 'Unknown'}
        </p>
      </div>

      {/* Phone */}
      <div>
        <label className="text-xs text-gray-500 uppercase tracking-wide">Phone</label>
        <p className="text-sm text-gray-900 mt-1">
          {customer?.phone || 'No phone'}
        </p>
      </div>

      {/* Lead Status */}
      <div>
        <label className="text-xs text-gray-500 uppercase tracking-wide">Lead Status</label>
        <div className="mt-1">
          <span
            className={clsx(
              'inline-flex items-center gap-1 px-2 py-1 rounded text-sm',
              customer?.lead_status === 'qualified'
                ? 'bg-green-50 text-green-700'
                : customer?.lead_status === 'engaged'
                ? 'bg-yellow-50 text-yellow-700'
                : 'bg-blue-50 text-blue-700'
            )}
          >
            {customer?.lead_status || 'new'}
          </span>
        </div>
      </div>

      {/* Lead Score */}
      <div>
        <label className="text-xs text-gray-500 uppercase tracking-wide">Lead Score</label>
        <div className="flex items-center gap-2 mt-1">
          <div className="flex-1 h-2 bg-gray-200 rounded-full overflow-hidden">
            <div
              className="h-full bg-green-500 rounded-full"
              style={{ width: `${customer?.lead_score || 0}%` }}
            />
          </div>
          <span className="text-sm font-medium text-gray-900">
            {customer?.lead_score || 0}
          </span>
        </div>
      </div>
    </>
  );
}

export default memo(CustomerInfo);
