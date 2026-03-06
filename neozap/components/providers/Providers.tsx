"use client";

import { type ReactNode } from "react";
import { LazyMotion } from "framer-motion";
import { ExpandedProvider } from "@/context/ExpandedContext";
import { loadFeatures } from "@/lib/motion";

interface ProvidersProps {
  children: ReactNode;
}

/**
 * Providers Component
 * Wraps the application with all necessary context providers
 *
 * LazyMotion with async loading reduces initial bundle size by
 * deferring framer-motion features until needed.
 */
export default function Providers({ children }: ProvidersProps) {
  return (
    <LazyMotion features={loadFeatures} strict>
      <ExpandedProvider>{children}</ExpandedProvider>
    </LazyMotion>
  );
}
