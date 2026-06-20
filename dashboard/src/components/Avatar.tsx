/**
 * Avatar — shows a customer's real profile photo when we have one (Instagram),
 * otherwise a deterministic-color initials avatar.
 *
 * WhatsApp customers never have a photo (the Cloud API exposes none), so they
 * always render initials. The colour is derived from the name so the same
 * customer keeps the same colour across the app.
 */

import { useState } from 'react';
import clsx from 'clsx';

// A spread of distinct, legible Tailwind background colours for initials avatars.
const PALETTE = [
  'bg-rose-500',
  'bg-pink-500',
  'bg-fuchsia-500',
  'bg-purple-500',
  'bg-violet-500',
  'bg-indigo-500',
  'bg-blue-500',
  'bg-sky-500',
  'bg-cyan-500',
  'bg-teal-500',
  'bg-emerald-500',
  'bg-green-500',
  'bg-amber-500',
  'bg-orange-500',
  'bg-red-500',
];

function initialsOf(name?: string | null): string {
  const cleaned = (name || '').replace(/^@+/, '').trim();
  if (!cleaned) return '?';
  const parts = cleaned.split(/\s+/).filter(Boolean);
  const chars = parts
    .slice(0, 2)
    .map((p) => p[0])
    .join('');
  return (chars || cleaned[0] || '?').toUpperCase();
}

function colorOf(name?: string | null): string {
  const key = (name || '').trim();
  if (!key) return 'bg-gray-400';
  let hash = 0;
  for (let i = 0; i < key.length; i++) {
    hash = (hash * 31 + key.charCodeAt(i)) >>> 0;
  }
  return PALETTE[hash % PALETTE.length];
}

interface AvatarProps {
  name?: string | null;
  /** Cached profile picture URL (real photo). Falsy → initials avatar. */
  src?: string | null;
  /** Tailwind sizing classes for the circle, e.g. "w-11 h-11 text-base". */
  sizeClassName?: string;
  className?: string;
}

export default function Avatar({
  name,
  src,
  sizeClassName = 'w-11 h-11 text-base',
  className,
}: AvatarProps) {
  const [errored, setErrored] = useState(false);
  const showImage = !!src && !errored;

  return (
    <div
      className={clsx(
        'relative flex items-center justify-center overflow-hidden rounded-full font-semibold text-white select-none',
        sizeClassName,
        !showImage && colorOf(name),
        className
      )}
    >
      {showImage ? (
        <img
          src={src as string}
          alt={name || 'Profile'}
          className="h-full w-full object-cover"
          loading="lazy"
          referrerPolicy="no-referrer"
          onError={() => setErrored(true)}
        />
      ) : (
        <span>{initialsOf(name)}</span>
      )}
    </div>
  );
}
