"use client";
import { createContext, useContext, useEffect } from "react";
import { usePathname } from "next/navigation";
import { type AdvanceOffer } from "@/lib/advance-offer";
import { track } from "@/lib/analytics";

const Context = createContext<AdvanceOffer | null>(null);
export const useAdvanceOffer = () => useContext(Context);

export function AdvanceOfferProvider({ offer, children }: { offer: AdvanceOffer | null; children: React.ReactNode }) {
  const path = usePathname();
  useEffect(() => {
    if (!offer || !/^\/(?:$|design(?:s)?(?:\/|$)|go(?:\/|$))/.test(path)) return;
    track({ name: "advance_offer_exposure", offer, surface: path });
  }, [offer, path]);
  return <Context.Provider value={offer}><div className="contents" data-advance-variant={offer?.variant || "legacy"}>{children}</div></Context.Provider>;
}
