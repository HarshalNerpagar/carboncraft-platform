"use client";

import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import {
  DESIGNS,
  TRANSFER_METHODS,
  type CardDesign,
  type TransferMethod,
} from "@/lib/products";

type Ctx = {
  design: CardDesign;
  setDesignId: (id: string) => void;
  method: TransferMethod;
  setMethodId: (id: TransferMethod["id"]) => void;
  /** live price for current selection (paise) */
  currentPrice: number;
};

const SelectionCtx = createContext<Ctx | null>(null);

export function SelectionProvider({ children }: { children: ReactNode }) {
  const [designId, setDesignId] = useState(DESIGNS[0].id);
  const [methodId, setMethodId] = useState<TransferMethod["id"]>(
    TRANSFER_METHODS[0].id
  );

  // Honor a ?design=<id> deep link (e.g. from the Instagram catalogue carousel)
  // so a tapped card opens with that design pre-selected. Mount-only — it never
  // clobbers a later manual selection.
  useEffect(() => {
    if (typeof window === "undefined") return;
    const wanted = new URLSearchParams(window.location.search).get("design");
    if (wanted && DESIGNS.some((d) => d.id === wanted)) {
      setDesignId(wanted);
    }
  }, []);

  const design = useMemo(
    () => DESIGNS.find((d) => d.id === designId) ?? DESIGNS[0],
    [designId]
  );
  const method = useMemo(
    () => TRANSFER_METHODS.find((m) => m.id === methodId) ?? TRANSFER_METHODS[0],
    [methodId]
  );
  const currentPrice = Math.max(0, design.price + method.surcharge);

  const value: Ctx = {
    design,
    setDesignId,
    method,
    setMethodId,
    currentPrice,
  };

  return (
    <SelectionCtx.Provider value={value}>{children}</SelectionCtx.Provider>
  );
}

export function useSelection() {
  const ctx = useContext(SelectionCtx);
  if (!ctx)
    throw new Error("useSelection must be used within <SelectionProvider>");
  return ctx;
}
