/**
 * Brand mark — shows the brand's logo (mapped by slug) in a small rounded square,
 * falling back to the brand's colour dot if no logo asset is available.
 */

import { useState } from 'react';
import clsx from 'clsx';

const BRAND_LOGOS: Record<string, string> = {
  carboncraft: '/brands/carboncraft.png',
  metalexpress: '/brands/metalexpress.jpg',
};

interface BrandLogoProps {
  slug?: string | null;
  name?: string | null;
  color?: string | null;
  /** Size utilities, e.g. "w-5 h-5". */
  className?: string;
}

export default function BrandLogo({ slug, name, color, className = 'w-5 h-5' }: BrandLogoProps) {
  const [errored, setErrored] = useState(false);
  const src = slug ? BRAND_LOGOS[slug] : undefined;

  if (src && !errored) {
    return (
      <img
        src={src}
        alt={name || 'brand'}
        title={name || undefined}
        loading="lazy"
        onError={() => setErrored(true)}
        className={clsx('rounded-[4px] object-cover flex-shrink-0', className)}
      />
    );
  }

  // Fallback: the brand colour dot
  return (
    <span
      className={clsx('rounded-full flex-shrink-0', className)}
      style={{ backgroundColor: color || '#9CA3AF' }}
      title={name || undefined}
    />
  );
}
