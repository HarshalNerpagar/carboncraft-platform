import { useState } from 'react';
import { Search, MoreVertical, Phone, Mail, MapPin, AlertCircle, Loader2 } from 'lucide-react';
import clsx from 'clsx';
import Card from '../components/ui/Card';
import Badge from '../components/ui/Badge';
import Button from '../components/ui/Button';
import { useCustomers, useLeadDistribution } from '../hooks/useApi';
import { formatDistanceToNow } from 'date-fns';

// Map backend lead_status values to frontend display
const statusDisplayMap: Record<string, string> = {
  new_lead: 'new',
  warm_lead: 'engaged',
  hot_lead: 'qualified',
  payment: 'qualified',
  customer: 'converted',
  closed_won: 'converted',
  closed_lost: 'lost',
};

const statusVariants = {
  new: 'info',
  engaged: 'warning',
  qualified: 'success',
  converted: 'success',
  lost: 'error',
} as const;

// Map frontend filter value to backend lead_status values
const filterToBackendStatus: Record<string, string | undefined> = {
  all: undefined,
  new: 'new_lead',
  engaged: 'warm_lead',
  qualified: 'hot_lead', // Also includes payment, but we filter one at a time
  converted: 'customer', // Also includes closed_won
};

export default function Customers() {
  const [filterStatus, setFilterStatus] = useState<string>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [page, setPage] = useState(1);

  // Use the API hook to fetch customers
  const backendStatus = filterToBackendStatus[filterStatus];
  const { data, isLoading, error } = useCustomers(page, backendStatus, searchQuery || undefined);
  const { data: leadDistribution } = useLeadDistribution();

  const customers = data?.items || [];
  const totalCount = data?.total || 0;

  // Use lead distribution API for accurate stats
  const stats = [
    { label: 'Total Customers', value: totalCount, color: 'bg-blue-500' },
    { label: 'New Leads', value: leadDistribution?.new || 0, color: 'bg-cyan-500' },
    { label: 'Engaged', value: leadDistribution?.engaged || 0, color: 'bg-yellow-500' },
    { label: 'Qualified', value: leadDistribution?.qualified || 0, color: 'bg-green-500' },
    { label: 'Converted', value: leadDistribution?.converted || 0, color: 'bg-purple-500' },
  ];

  // Format phone number for display
  const formatPhone = (phone: string) => {
    if (!phone) return '';
    // If phone already has +91, format nicely
    if (phone.startsWith('+91')) {
      return phone;
    }
    // Add +91 prefix for Indian numbers
    return `+91 ${phone}`;
  };

  // Get display status from backend status
  const getDisplayStatus = (leadStatus: string) => {
    return statusDisplayMap[leadStatus] || leadStatus;
  };

  // Format last active time
  const formatLastActive = (dateStr: string | null) => {
    if (!dateStr) return 'Never';
    try {
      return formatDistanceToNow(new Date(dateStr), { addSuffix: true });
    } catch {
      return 'Unknown';
    }
  };

  if (error) {
    return (
      <div className="p-6">
        <div className="flex items-center justify-center h-64">
          <div className="text-center">
            <AlertCircle className="w-12 h-12 text-red-500 mx-auto mb-4" />
            <p className="text-gray-600">Failed to load customers</p>
            <p className="text-sm text-gray-400 mt-1">{(error as Error).message}</p>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="p-6">
      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-2xl font-semibold text-gray-900">Customers</h1>
          <p className="text-gray-500 mt-1">Manage your leads and customers</p>
        </div>
        <Button>Export CSV</Button>
      </div>

      {/* Stats */}
      <div className="grid gap-4 mb-6 grid-cols-5">
        {stats.map((stat) => (
          <Card key={stat.label} className="flex items-center gap-3">
            <div className={`${stat.color} w-3 h-10 rounded-full`} />
            <div>
              <p className="text-2xl font-semibold text-gray-900">{stat.value}</p>
              <p className="text-sm text-gray-500">{stat.label}</p>
            </div>
          </Card>
        ))}
      </div>

      {/* Filters */}
      <Card className="mb-6">
        <div className="flex items-center gap-4">
          <div className="relative flex-1 max-w-md">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
            <input
              type="text"
              placeholder="Search by name or phone..."
              value={searchQuery}
              onChange={(e) => {
                setSearchQuery(e.target.value);
                setPage(1); // Reset to first page on search
              }}
              className="w-full pl-9 pr-4 py-2 text-sm border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500 focus:border-transparent"
            />
          </div>
          <div className="flex gap-2">
            {['all', 'new', 'engaged', 'qualified', 'converted'].map((status) => (
              <button
                key={status}
                onClick={() => {
                  setFilterStatus(status);
                  setPage(1); // Reset to first page on filter change
                }}
                className={clsx(
                  'px-4 py-2 text-sm font-medium rounded-lg capitalize transition-colors',
                  filterStatus === status
                    ? 'bg-primary-100 text-primary-700'
                    : 'text-gray-500 hover:bg-gray-100'
                )}
              >
                {status}
              </button>
            ))}
          </div>
        </div>
      </Card>

      {/* Customer Table */}
      <Card padding="none">
        {isLoading ? (
          <div className="flex items-center justify-center h-64">
            <Loader2 className="w-8 h-8 text-primary-500 animate-spin" />
          </div>
        ) : customers.length === 0 ? (
          <div className="flex items-center justify-center h-64">
            <div className="text-center">
              <p className="text-gray-500">No customers found</p>
              {(searchQuery || filterStatus !== 'all') && (
                <p className="text-sm text-gray-400 mt-1">Try adjusting your filters</p>
              )}
            </div>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="border-b border-gray-200">
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Customer
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Contact
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Status
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Lead Score
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Source
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Last Active
                  </th>
                  <th className="px-6 py-3"></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {customers.map((customer) => {
                  const displayStatus = getDisplayStatus(customer.lead_status);
                  return (
                    <tr key={customer.id} className="hover:bg-gray-50 transition-colors">
                      <td className="px-6 py-4">
                        <div className="flex items-center gap-3">
                          <div className="w-10 h-10 bg-primary-100 rounded-full flex items-center justify-center text-primary-600 font-medium">
                            {(customer.name || customer.phone || '?').charAt(0).toUpperCase()}
                          </div>
                          <div>
                            <p className="text-sm font-medium text-gray-900">
                              {customer.name || 'Unknown'}
                            </p>
                            {customer.city && (
                              <p className="text-xs text-gray-500 flex items-center gap-1">
                                <MapPin className="w-3 h-3" />
                                {customer.city}{customer.state ? `, ${customer.state}` : ''}
                              </p>
                            )}
                          </div>
                        </div>
                      </td>
                      <td className="px-6 py-4">
                        <div className="space-y-1">
                          <p className="text-sm text-gray-900 flex items-center gap-1">
                            <Phone className="w-3 h-3 text-gray-400" />
                            {formatPhone(customer.phone)}
                          </p>
                          {customer.email && (
                            <p className="text-sm text-gray-500 flex items-center gap-1">
                              <Mail className="w-3 h-3 text-gray-400" />
                              {customer.email}
                            </p>
                          )}
                        </div>
                      </td>
                      <td className="px-6 py-4">
                        <Badge variant={statusVariants[displayStatus as keyof typeof statusVariants] || 'default'}>
                          {displayStatus}
                        </Badge>
                      </td>
                      <td className="px-6 py-4">
                        <div className="flex items-center gap-2">
                          <div className="w-16 h-2 bg-gray-200 rounded-full overflow-hidden">
                            <div
                              className={clsx(
                                'h-full rounded-full',
                                (customer.lead_score || 0) >= 70
                                  ? 'bg-green-500'
                                  : (customer.lead_score || 0) >= 40
                                  ? 'bg-yellow-500'
                                  : 'bg-red-500'
                              )}
                              style={{ width: `${customer.lead_score || 0}%` }}
                            />
                          </div>
                          <span className="text-sm font-medium text-gray-900">{customer.lead_score || 0}</span>
                        </div>
                      </td>
                      <td className="px-6 py-4">
                        <span className="text-sm text-gray-900 capitalize">{customer.source || 'whatsapp'}</span>
                      </td>
                      <td className="px-6 py-4">
                        <span className="text-sm text-gray-500">{formatLastActive(customer.updated_at)}</span>
                      </td>
                      <td className="px-6 py-4">
                        <button className="p-2 hover:bg-gray-100 rounded-lg transition-colors">
                          <MoreVertical className="w-4 h-4 text-gray-500" />
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {/* Pagination */}
        {totalCount > 20 && (
          <div className="flex items-center justify-between px-6 py-4 border-t border-gray-200">
            <p className="text-sm text-gray-500">
              Showing {(page - 1) * 20 + 1} to {Math.min(page * 20, totalCount)} of {totalCount} customers
            </p>
            <div className="flex gap-2">
              <Button
                variant="secondary"
                size="sm"
                disabled={page === 1}
                onClick={() => setPage(p => p - 1)}
              >
                Previous
              </Button>
              <Button
                variant="secondary"
                size="sm"
                disabled={page * 20 >= totalCount}
                onClick={() => setPage(p => p + 1)}
              >
                Next
              </Button>
            </div>
          </div>
        )}
      </Card>
    </div>
  );
}
