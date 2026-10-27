/** Shared class names for the Mira desk, built on the Tailwind tokens (surface/hairline/ink/accent/status). */
export const focusRing = 'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2';
export const panel = 'rounded-2xl border border-hairline bg-surface shadow-card';
export const panelTitle = 'text-sm font-semibold text-ink';
export const primaryLink = `inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-lg bg-accent px-3 py-1.5 text-sm font-medium text-white transition-colors hover:bg-accent-strong ${focusRing}`;
export const actionButton = 'gap-1.5 whitespace-nowrap';
