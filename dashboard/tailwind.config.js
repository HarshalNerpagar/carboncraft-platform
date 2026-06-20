/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        // --- Existing brand palette (kept as-is so nothing pre-existing shifts) ---
        primary: {
          50: '#EFF6FF',
          100: '#DBEAFE',
          200: '#BFDBFE',
          300: '#93C5FD',
          400: '#60A5FA',
          500: '#3B82F6',
          600: '#2563EB',
          700: '#1D4ED8',
          800: '#1E40AF',
          900: '#1E3A8A',
        },
        gray: {
          50: '#F9FAFB',
          100: '#F3F4F6',
          200: '#E5E7EB',
          300: '#D1D5DB',
          400: '#9CA3AF',
          500: '#6B7280',
          600: '#4B5563',
          700: '#374151',
          800: '#1F2937',
          900: '#111827',
        },

        // --- Semantic design tokens (inbox redesign) ---
        // Philosophy: color MEANS status. Everything structural is neutral
        // (surface/hairline/ink); the single accent is for selection/primary
        // actions/links; the status hues are reserved for waiting/urgent/healthy.
        // Tokenised here so a future dark theme is a one-file remap.
        surface: {
          DEFAULT: '#FFFFFF', // panels, cards, rows
          subtle: '#F9FAFB',  // app background, hover fills
          inset: '#F3F4F6',   // inputs, insets, segmented controls
        },
        hairline: {
          DEFAULT: '#E5E7EB', // the one border color
          strong: '#D1D5DB',  // stronger dividers / hovered borders
        },
        ink: {
          DEFAULT: '#111827', // primary text
          muted: '#6B7280',   // secondary text
          faint: '#9CA3AF',   // tertiary text, timestamps
        },
        accent: {
          DEFAULT: '#2563EB', // selection, primary action, links (== primary-600)
          soft: '#EFF6FF',    // selection / active tint
          strong: '#1D4ED8',  // hover
        },
        status: {
          waiting: { DEFAULT: '#B45309', tint: '#FFFBEB' }, // amber — customer waiting
          urgent: { DEFAULT: '#B91C1C', tint: '#FEF2F2' },  // red — expiring / urgent
          healthy: { DEFAULT: '#15803D', tint: '#F0FDF4' }, // green — replied / healthy
        },
      },
      fontFamily: {
        // App actually loads Geist (index.css); config previously said Inter
        // (never loaded). Align so `font-sans` matches the real body font.
        sans: ['Geist', 'system-ui', 'sans-serif'],
      },
      boxShadow: {
        // One canonical raised-surface shadow (replaces the shadow-sm/lg mix).
        card: '0 1px 2px 0 rgb(0 0 0 / 0.04), 0 1px 3px 0 rgb(0 0 0 / 0.06)',
      },
    },
  },
  plugins: [],
}
