import { NavLink, useNavigate } from 'react-router-dom';
import {
  LayoutDashboard,
  MessageSquare,
  Users,
  ShoppingBag,
  BarChart3,
  Settings,
  CreditCard,
  UserCog,
  LogOut,
  Activity,
  Trophy,
  Brain,
  Wallet,
  Target,
  Wrench,
} from 'lucide-react';
import clsx from 'clsx';
import { useAuth } from '../../contexts/AuthContext';

// Admin-only navigation items (full access)
const adminNavItems = [
  { icon: LayoutDashboard, label: 'Dashboard', path: '/' },
  { icon: MessageSquare, label: 'Inbox', path: '/inbox' },
  { icon: Users, label: 'Customers', path: '/customers' },
  { icon: ShoppingBag, label: 'Orders', path: '/orders' },
  { icon: Wallet, label: 'Payments', path: '/payments' },
  { icon: Trophy, label: 'Performance', path: '/performance' },
  { icon: Brain, label: 'AI Training', path: '/training' },
  { icon: BarChart3, label: 'Analytics', path: '/analytics' },
  { icon: Wrench, label: 'Tools', path: '/tools' },
  { icon: Settings, label: 'Settings', path: '/settings' },
  { icon: UserCog, label: 'Team', path: '/agents' },
];

// Agent navigation items (limited access)
const agentNavItems = [
  { icon: MessageSquare, label: 'Inbox', path: '/inbox' },
  { icon: Activity, label: 'My Stats', path: '/my-stats' },
  { icon: Target, label: 'My Conversions', path: '/my-conversions' },
  { icon: Wrench, label: 'Tools', path: '/tools' },
];

export default function Sidebar() {
  const { agent, logout, isAdmin } = useAuth();
  const navigate = useNavigate();

  // Show different nav items based on role
  const navItems = isAdmin ? adminNavItems : agentNavItems;

  const handleLogout = async () => {
    await logout();
    navigate('/login');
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
    <aside className="fixed left-0 top-0 h-screen w-16 bg-white border-r border-gray-200 flex flex-col items-center py-4 z-50">
      {/* Logo */}
      <div className="w-10 h-10 bg-primary-600 rounded-lg flex items-center justify-center mb-8">
        <CreditCard className="w-6 h-6 text-white" />
      </div>

      {/* Navigation */}
      <nav className="flex-1 flex flex-col gap-2">
        {navItems.map((item) => (
          <NavLink
            key={item.path}
            to={item.path}
            className={({ isActive }) =>
              clsx(
                'w-10 h-10 rounded-lg flex items-center justify-center transition-colors group relative',
                isActive
                  ? 'bg-primary-50 text-primary-600'
                  : 'text-gray-500 hover:bg-gray-100 hover:text-gray-700'
              )
            }
          >
            <item.icon className="w-5 h-5" />
            {/* Tooltip */}
            <span className="absolute left-full ml-2 px-2 py-1 bg-gray-900 text-white text-xs rounded opacity-0 invisible group-hover:opacity-100 group-hover:visible transition-all whitespace-nowrap">
              {item.label}
            </span>
          </NavLink>
        ))}
      </nav>

      {/* Logout Button */}
      <button
        onClick={handleLogout}
        className="w-10 h-10 rounded-lg flex items-center justify-center transition-colors group relative text-gray-500 hover:bg-red-50 hover:text-red-600 mb-2"
      >
        <LogOut className="w-5 h-5" />
        <span className="absolute left-full ml-2 px-2 py-1 bg-gray-900 text-white text-xs rounded opacity-0 invisible group-hover:opacity-100 group-hover:visible transition-all whitespace-nowrap">
          Logout
        </span>
      </button>

      {/* User Avatar */}
      <div
        className="w-10 h-10 bg-primary-100 rounded-full flex items-center justify-center text-primary-600 text-sm font-medium group relative cursor-pointer"
        title={agent?.name || 'User'}
      >
        {agent ? getInitials(agent.name) : 'U'}
        <span className="absolute left-full ml-2 px-2 py-1 bg-gray-900 text-white text-xs rounded opacity-0 invisible group-hover:opacity-100 group-hover:visible transition-all whitespace-nowrap">
          {agent?.name || 'User'}
          {agent?.role && ` (${agent.role})`}
        </span>
      </div>
    </aside>
  );
}
