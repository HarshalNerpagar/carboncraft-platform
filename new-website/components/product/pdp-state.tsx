"use client";
// components/product/pdp-state.tsx — shared PDP selection state (plan/06 v2 PDP).
// ProductConfigurator owns the tier/method controls; AfterTransfer reads the tier to
// switch its Tap-to-pay row. Both live under one provider in the server page (a client
// provider wrapping server children keeps the PDP statically generated). Campaign stays
// local to the configurator (checkout href only) — this context is tier + method only.
import { createContext, useContext, useState } from "react";
import type { Method, Tier } from "@/lib/types";

interface PdpSelection {
  tier: Tier;
  method: Method;
  setTier: (t: Tier) => void;
  setMethod: (m: Method) => void;
}

const PdpSelectionContext = createContext<PdpSelection | null>(null);

export function PdpSelectionProvider({ children }: { children: React.ReactNode }) {
  const [tier, setTier] = useState<Tier>("classic");
  const [method, setMethod] = useState<Method>("self");
  return (
    <PdpSelectionContext.Provider value={{ tier, method, setTier, setMethod }}>
      {children}
    </PdpSelectionContext.Provider>
  );
}

export function usePdpSelection(): PdpSelection {
  const ctx = useContext(PdpSelectionContext);
  if (!ctx) {
    throw new Error("usePdpSelection must be used within a PdpSelectionProvider");
  }
  return ctx;
}
