/**
 * CarbonCraft - Bottom Sheet Component
 *
 * A mobile-friendly bottom sheet with:
 * - Swipe down to dismiss
 * - Backdrop click to close
 * - Smooth animations via Framer Motion
 * - Drag handle indicator
 * - Safe area padding for notched devices
 */

import { memo, useCallback, useEffect, useRef } from 'react';
import type { ReactNode } from 'react';
import { motion, AnimatePresence, useMotionValue, useTransform } from 'framer-motion';
import type { PanInfo } from 'framer-motion';
import { X } from 'lucide-react';
import clsx from 'clsx';

interface BottomSheetProps {
  /** Whether the sheet is open */
  open: boolean;
  /** Callback when sheet should close */
  onClose: () => void;
  /** Sheet content */
  children: ReactNode;
  /** Optional title shown in header */
  title?: string;
  /** Show close button in header */
  showCloseButton?: boolean;
  /** Maximum height as percentage of viewport (default: 90) */
  maxHeight?: number;
  /** Snap points as percentage of viewport height (e.g., [50, 90]) */
  snapPoints?: number[];
  /** Disable swipe to dismiss */
  disableSwipe?: boolean;
  /** Additional class for the sheet container */
  className?: string;
}

function BottomSheet({
  open,
  onClose,
  children,
  title,
  showCloseButton = true,
  maxHeight = 90,
  snapPoints,
  disableSwipe = false,
  className,
}: BottomSheetProps) {
  const sheetRef = useRef<HTMLDivElement>(null);
  const y = useMotionValue(0);

  // Transform y position to backdrop opacity
  const backdropOpacity = useTransform(y, [0, 300], [1, 0]);

  // Handle drag end - close if dragged down enough
  const handleDragEnd = useCallback(
    (_: MouseEvent | TouchEvent | PointerEvent, info: PanInfo) => {
      if (disableSwipe) return;

      const shouldClose = info.velocity.y > 500 || info.offset.y > 150;

      if (shouldClose) {
        onClose();
      }
    },
    [onClose, disableSwipe]
  );

  // Prevent body scroll when sheet is open
  useEffect(() => {
    if (open) {
      const originalStyle = window.getComputedStyle(document.body).overflow;
      document.body.style.overflow = 'hidden';
      return () => {
        document.body.style.overflow = originalStyle;
      };
    }
  }, [open]);

  // Handle escape key
  useEffect(() => {
    if (!open) return;

    const handleEscape = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        onClose();
      }
    };

    document.addEventListener('keydown', handleEscape);
    return () => document.removeEventListener('keydown', handleEscape);
  }, [open, onClose]);

  return (
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-50">
          {/* Backdrop */}
          <motion.div
            className="absolute inset-0 bg-black/50 backdrop-blur-sm"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            style={{ opacity: backdropOpacity }}
            onClick={onClose}
          />

          {/* Sheet */}
          <motion.div
            ref={sheetRef}
            className={clsx(
              'absolute bottom-0 left-0 right-0 bg-white rounded-t-2xl shadow-xl',
              'flex flex-col',
              className
            )}
            style={{
              // dvh tracks the *dynamic* viewport so the sheet doesn't jump when the
              // mobile browser's address bar shows/hides.
              maxHeight: `${maxHeight}dvh`,
              y,
            }}
            initial={{ y: '100%' }}
            animate={{ y: 0 }}
            exit={{ y: '100%' }}
            transition={{
              type: 'spring',
              damping: 30,
              stiffness: 300,
            }}
            drag={disableSwipe ? false : 'y'}
            dragConstraints={{ top: 0, bottom: 0 }}
            dragElastic={{ top: 0, bottom: 0.5 }}
            dragPropagation={false}
            onDragEnd={handleDragEnd}
          >
            {/* Drag Handle */}
            {!disableSwipe && (
              <div className="flex justify-center pt-3 pb-1">
                <div className="w-10 h-1 bg-gray-300 rounded-full" />
              </div>
            )}

            {/* Header */}
            {(title || showCloseButton) && (
              <div className="flex items-center justify-between px-4 py-3 border-b border-gray-100">
                {title && (
                  <h3 className="font-semibold text-gray-900 text-lg">{title}</h3>
                )}
                {showCloseButton && (
                  <button
                    onClick={onClose}
                    className="p-2 -m-2 text-gray-400 hover:text-gray-600 hover:bg-gray-100 rounded-lg transition-colors ml-auto"
                    aria-label="Close"
                  >
                    <X className="w-5 h-5" />
                  </button>
                )}
              </div>
            )}

            {/* Content */}
            <div className="flex-1 overflow-y-auto overscroll-contain mobile-scroll-fix scroll-momentum pb-safe">
              {children}
            </div>
          </motion.div>
        </div>
      )}
    </AnimatePresence>
  );
}

/**
 * Full-height variant for mobile views that replace the entire screen
 */
interface FullScreenSheetProps {
  open: boolean;
  onClose: () => void;
  children: ReactNode;
  title?: string;
  headerContent?: ReactNode;
  className?: string;
}

export function FullScreenSheet({
  open,
  onClose,
  children,
  title,
  headerContent,
  className,
}: FullScreenSheetProps) {
  // Prevent body scroll when open
  useEffect(() => {
    if (open) {
      const originalStyle = window.getComputedStyle(document.body).overflow;
      document.body.style.overflow = 'hidden';
      return () => {
        document.body.style.overflow = originalStyle;
      };
    }
  }, [open]);

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          className={clsx(
            'fixed inset-0 z-50 bg-white flex flex-col',
            className
          )}
          initial={{ x: '100%' }}
          animate={{ x: 0 }}
          exit={{ x: '100%' }}
          transition={{
            type: 'spring',
            damping: 30,
            stiffness: 300,
          }}
        >
          {/* Header */}
          {(title || headerContent) && (
            <div className="flex items-center gap-3 px-4 py-3 border-b border-gray-200 bg-white">
              {headerContent || (
                <>
                  <button
                    onClick={onClose}
                    className="p-2 -m-2 text-gray-600 hover:bg-gray-100 rounded-lg transition-colors"
                    aria-label="Go back"
                  >
                    <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
                    </svg>
                  </button>
                  {title && (
                    <h3 className="font-semibold text-gray-900">{title}</h3>
                  )}
                </>
              )}
            </div>
          )}

          {/* Content */}
          <div className="flex-1 overflow-y-auto overscroll-contain">
            {children}
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

export default memo(BottomSheet);
