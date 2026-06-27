/**
 * CarbonCraft - Main Layout Component
 *
 * Responsive layout with:
 * - Desktop: Fixed left sidebar (64px)
 * - Mobile: Hidden sidebar, hamburger menu opens drawer
 *
 * Note: The Inbox page manages its own mobile header due to its
 * complex navigation state (list/chat views).
 */

import { useState, useCallback, createContext, useContext, useMemo } from 'react';
import { Outlet, useLocation } from 'react-router-dom';
import Sidebar from './Sidebar';
import MobileNav from './MobileNav';
import Drawer from '../ui/Drawer';
import { useIsMobile } from '../../hooks/useMediaQuery';

// Context to share drawer control with pages that need it (like Inbox)
interface LayoutContextType {
  openDrawer: () => void;
  closeDrawer: () => void;
  isMobile: boolean;
}

const LayoutContext = createContext<LayoutContextType | null>(null);

export function useLayout() {
  const context = useContext(LayoutContext);
  if (!context) {
    throw new Error('useLayout must be used within Layout');
  }
  return context;
}

// Pages that manage their own mobile header
const SELF_MANAGED_MOBILE_PAGES = ['/inbox'];

export default function Layout() {
  const isMobile = useIsMobile();
  const location = useLocation();
  const [drawerOpen, setDrawerOpen] = useState(false);

  const handleOpenDrawer = useCallback(() => {
    setDrawerOpen(true);
  }, []);

  const handleCloseDrawer = useCallback(() => {
    setDrawerOpen(false);
  }, []);

  // Check if current page manages its own mobile header
  const isSelfManagedPage = SELF_MANAGED_MOBILE_PAGES.some(
    path => location.pathname === path || location.pathname.startsWith(path + '/')
  );

  const contextValue = useMemo(() => ({
    openDrawer: handleOpenDrawer,
    closeDrawer: handleCloseDrawer,
    isMobile,
  }), [handleOpenDrawer, handleCloseDrawer, isMobile]);

  return (
    <LayoutContext.Provider value={contextValue}>
      <div className={`bg-gray-50 ${isMobile ? 'min-h-[100dvh]' : 'min-h-screen'}`}>
        {/* Desktop: Fixed sidebar */}
        {!isMobile && <Sidebar />}

        {/* Mobile: Drawer with expanded sidebar */}
        {isMobile && (
          <Drawer
            open={drawerOpen}
            onClose={handleCloseDrawer}
            width={280}
            showCloseButton={false}
          >
            <Sidebar variant="expanded" onNavigate={handleCloseDrawer} />
          </Drawer>
        )}

        {/* Main content area */}
        <main className={isMobile ? 'min-h-[100dvh] max-w-full overflow-x-hidden' : 'ml-16 min-h-screen'}>
          {/* Mobile: Sticky header (except for pages that manage their own) */}
          {isMobile && !isSelfManagedPage && (
            <MobileNav onMenuClick={handleOpenDrawer} />
          )}

          {/* Page content */}
          <Outlet />
        </main>
      </div>
    </LayoutContext.Provider>
  );
}
