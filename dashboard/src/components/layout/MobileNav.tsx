/**
 * CarbonCraft - Mobile Navigation Header
 *
 * Context-aware mobile header with:
 * - Hamburger menu (left)
 * - Page title (center)
 * - Action buttons (right)
 * - Back button when in sub-views
 */

import { memo } from 'react';
import type { ReactNode } from 'react';
import { Menu, ArrowLeft } from 'lucide-react';
import { useLocation } from 'react-router-dom';
import clsx from 'clsx';

interface MobileNavProps {
  /** Callback when menu button is clicked */
  onMenuClick: () => void;
  /** Optional back button callback (shows back instead of menu when provided) */
  onBack?: () => void;
  /** Override the automatic page title */
  title?: string;
  /** Right side action buttons */
  actions?: ReactNode;
  /** Additional classes */
  className?: string;
}

// Route to title mapping
const ROUTE_TITLES: Record<string, string> = {
  '/': 'Dashboard',
  '/dashboard': 'Dashboard',
  '/inbox': 'Inbox',
  '/orders': 'Orders',
  '/logistics': 'Logistics',
  '/customers': 'Customers',
  '/products': 'Products',
  '/payments': 'Payments',
  '/agents': 'Team',
  '/performance': 'Performance',
  '/agent-performance': 'Agent Stats',
  '/my-stats': 'My Stats',
  '/my-conversions': 'My Conversions',
  '/tools': 'Tools',
  '/settings': 'Settings',
};

function MobileNav({
  onMenuClick,
  onBack,
  title,
  actions,
  className,
}: MobileNavProps) {
  const location = useLocation();

  // Determine page title from route or prop
  const pageTitle = title || ROUTE_TITLES[location.pathname] || 'CarbonCraft';

  return (
    <header
      className={clsx(
        'sticky top-0 z-40 bg-white border-b border-gray-200 px-4 min-h-[3.5rem] pt-safe flex items-center gap-3',
        className
      )}
    >
      {/* Left: Menu or Back button */}
      {onBack ? (
        <button
          onClick={onBack}
          className="p-2 -ml-2 text-gray-600 hover:bg-gray-100 active:bg-gray-200 rounded-lg transition-colors touch-target"
          aria-label="Go back"
        >
          <ArrowLeft className="w-5 h-5" />
        </button>
      ) : (
        <button
          onClick={onMenuClick}
          className="p-2 -ml-2 text-gray-600 hover:bg-gray-100 active:bg-gray-200 rounded-lg transition-colors touch-target"
          aria-label="Open menu"
        >
          <Menu className="w-5 h-5" />
        </button>
      )}

      {/* Center: Page title */}
      <h1 className="flex-1 font-semibold text-gray-900 truncate text-center">
        {pageTitle}
      </h1>

      {/* Right: Actions or spacer for centering */}
      <div className="w-9 flex items-center justify-end">
        {actions}
      </div>
    </header>
  );
}

export default memo(MobileNav);
