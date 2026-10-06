/**
 * CarbonCraft - Sidebar Navigation
 *
 * Supports two variants:
 * - compact: Icon-only fixed sidebar (desktop default)
 * - expanded: Full width with labels (for mobile drawer)
 */

import { Fragment } from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import {
  LayoutDashboard,
  MessageSquare,
  Users,
  ShoppingBag,
  BarChart3,
  Globe,
  Settings,
  CreditCard,
  UserCog,
  LogOut,
  Trophy,
  Wallet,
  Wrench,
  Truck,
  ArrowDownToLine,
  Shield,
  ListFilter,
  Bot,
} from 'lucide-react';
import clsx from 'clsx';
import BrandLogo from '../BrandLogo';
import { useAuth } from '../../contexts/AuthContext';
import { useBrands } from '../../hooks/useApi';

interface SidebarProps {
  /** Sidebar display variant */
  variant?: 'compact' | 'expanded';
  /** Callback when a navigation item is clicked */
  onNavigate?: () => void;
}

// Admin-only navigation items (full access)
const adminNavItems = [
  { icon: LayoutDashboard, label: 'Dashboard', path: '/' },
  { icon: MessageSquare, label: 'Inbox', path: '/inbox' },
  { icon: ListFilter, label: 'Lead desk', path: '/lead-desk' },
  { icon: Bot, label: 'Sales & Support', path: '/agent-pilot' },
  { icon: Users, label: 'Customers', path: '/customers' },
  { icon: ShoppingBag, label: 'Orders', path: '/orders' },
  { icon: Truck, label: 'Logistics', path: '/logistics' },
  { icon: ArrowDownToLine, label: 'Card collections', path: '/pickups' },
  { icon: Wallet, label: 'Payments', path: '/payments' },
  { icon: Trophy, label: 'Performance', path: '/performance' },
  { icon: BarChart3, label: 'Analytics', path: '/analytics' },
  { icon: Globe, label: 'Website', path: '/website-analytics' },
  { icon: Shield, label: 'Comments', path: '/comments' },
  { icon: Wrench, label: 'Tools', path: '/tools' },
  { icon: Settings, label: 'Settings', path: '/settings' },
  { icon: UserCog, label: 'Team', path: '/agents' },
];

// Agent navigation items (limited access)
const agentNavItems = [
  { icon: MessageSquare, label: 'Inbox', path: '/inbox' },
  { icon: ListFilter, label: 'Lead desk', path: '/lead-desk' },
  { icon: Trophy, label: 'My Performance', path: '/my-performance' },
  { icon: Wrench, label: 'Tools', path: '/tools' },
];

export default function Sidebar({ variant = 'compact', onNavigate }: SidebarProps) {
  const { agent, logout, isAdmin } = useAuth();
  const navigate = useNavigate();
  // Show different nav items based on role
  const navItems = isAdmin ? adminNavItems : agentNavItems;
  const isExpanded = variant === 'expanded';

  // Per-brand inbox links (rendered right under "Inbox"). Only meaningful when
  // there is more than one brand to segregate.
  const { data: brandsData } = useBrands();
  const brands = (brandsData?.brands ?? []).filter((b) => b.is_active !== false);
  const showBrandLinks = brands.length > 1;

  const handleLogout = async () => {
    onNavigate?.();
    await logout();
    navigate('/login');
  };

  const handleNavClick = () => {
    onNavigate?.();
  };

  const getInitials = (name: string) => {
    return name
      .split(' ')
      .map((n) => n[0])
      .join('')
      .toUpperCase()
      .slice(0, 2);
  };

  return (
    <aside
      className={clsx(
        'bg-white flex flex-col z-50',
        isExpanded
          ? 'w-full h-full py-4'
          : 'fixed left-0 top-0 h-screen w-16 border-r border-gray-200 items-center py-4'
      )}
    >
      {/* Logo */}
      <div
        className={clsx(
          'flex items-center mb-8',
          isExpanded ? 'px-4 gap-3' : 'justify-center'
        )}
      >
        <div className="w-10 h-10 bg-primary-600 rounded-lg flex items-center justify-center flex-shrink-0">
          <CreditCard className="w-6 h-6 text-white" />
        </div>
        {isExpanded && (
          <span className="font-semibold text-gray-900 text-lg">CarbonCraft</span>
        )}
      </div>

      {/* Navigation */}
      <nav
        className={clsx(
          'flex-1 flex flex-col gap-1',
          isExpanded ? 'px-2' : 'gap-2'
        )}
      >
        {navItems.map((item) => (
          <Fragment key={item.path}>
            <NavLink
              to={item.path}
              // Exact match so "Inbox" (all) isn't highlighted on /inbox/:brand routes
              end={item.path === '/inbox'}
              onClick={handleNavClick}
              className={({ isActive }) =>
                clsx(
                  'rounded-lg flex items-center transition-colors',
                  isExpanded
                    ? 'px-3 py-3 gap-3'
                    : 'w-10 h-10 justify-center group relative',
                  isActive
                    ? 'bg-primary-50 text-primary-600'
                    : 'text-gray-500 hover:bg-gray-100 hover:text-gray-700'
                )
              }
            >
              <item.icon className="w-5 h-5 flex-shrink-0" />
              {isExpanded ? (
                <span className="text-sm font-medium">{item.label}</span>
              ) : (
                /* Tooltip for compact mode */
                <span className="absolute left-full ml-2 px-2 py-1 bg-gray-900 text-white text-xs rounded opacity-0 invisible group-hover:opacity-100 group-hover:visible transition-all whitespace-nowrap">
                  {item.label}
                </span>
              )}
            </NavLink>

            {/* Per-brand inbox links, indented under "Inbox" */}
            {item.path === '/inbox' && showBrandLinks && brands.map((brand) => (
              <NavLink
                key={brand.slug}
                to={`/inbox/${brand.slug}`}
                onClick={handleNavClick}
                className={({ isActive }) =>
                  clsx(
                    'rounded-lg flex items-center transition-colors',
                    isExpanded
                      ? 'px-3 py-2 gap-3 ml-3'
                      : 'w-10 h-10 justify-center group relative',
                    isActive
                      ? 'bg-gray-100 text-gray-900 font-medium'
                      : 'text-gray-500 hover:bg-gray-100 hover:text-gray-700'
                  )
                }
              >
                {/* Brand logo (falls back to the colour dot) */}
                <BrandLogo
                  slug={brand.slug}
                  name={brand.name}
                  color={brand.color}
                  className={isExpanded ? 'w-5 h-5' : 'w-6 h-6'}
                />
                {isExpanded ? (
                  <span className="text-sm">{brand.name}</span>
                ) : (
                  <span className="absolute left-full ml-2 px-2 py-1 bg-gray-900 text-white text-xs rounded opacity-0 invisible group-hover:opacity-100 group-hover:visible transition-all whitespace-nowrap">
                    {brand.name}
                  </span>
                )}
              </NavLink>
            ))}
          </Fragment>
        ))}
      </nav>

      {/* Bottom section: Logout and User */}
      <div
        className={clsx(
          'flex flex-col',
          isExpanded ? 'px-2 gap-1 border-t border-gray-100 pt-4 mt-4' : 'items-center gap-2'
        )}
      >
        {/* Logout Button */}
        <button
          onClick={handleLogout}
          className={clsx(
            'rounded-lg flex items-center transition-colors text-gray-500 hover:bg-red-50 hover:text-red-600',
            isExpanded
              ? 'px-3 py-3 gap-3 w-full'
              : 'w-10 h-10 justify-center group relative'
          )}
        >
          <LogOut className="w-5 h-5 flex-shrink-0" />
          {isExpanded ? (
            <span className="text-sm font-medium">Logout</span>
          ) : (
            <span className="absolute left-full ml-2 px-2 py-1 bg-gray-900 text-white text-xs rounded opacity-0 invisible group-hover:opacity-100 group-hover:visible transition-all whitespace-nowrap">
              Logout
            </span>
          )}
        </button>

        {/* User Avatar */}
        <div
          className={clsx(
            'flex items-center',
            isExpanded
              ? 'px-3 py-3 gap-3 bg-gray-50 rounded-lg'
              : 'w-10 h-10 justify-center group relative cursor-pointer'
          )}
          title={isExpanded ? undefined : (agent?.name || 'User')}
        >
          <div className="w-10 h-10 bg-primary-100 rounded-full flex items-center justify-center text-primary-600 text-sm font-medium flex-shrink-0">
            {agent ? getInitials(agent.name) : 'U'}
          </div>
          {isExpanded ? (
            <div className="flex-1 min-w-0">
              <p className="text-sm font-medium text-gray-900 truncate">
                {agent?.name || 'User'}
              </p>
              {agent?.role && (
                <p className="text-xs text-gray-500 capitalize">{agent.role}</p>
              )}
            </div>
          ) : (
            <span className="absolute left-full ml-2 px-2 py-1 bg-gray-900 text-white text-xs rounded opacity-0 invisible group-hover:opacity-100 group-hover:visible transition-all whitespace-nowrap">
              {agent?.name || 'User'}
              {agent?.role && ` (${agent.role})`}
            </span>
          )}
        </div>
      </div>
    </aside>
  );
}
