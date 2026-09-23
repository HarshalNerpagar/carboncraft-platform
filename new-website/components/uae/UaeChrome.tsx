"use client";
import {usePathname} from "next/navigation";
/** Reuses the original storefront chrome, with the same checkout-only exception. */
export function UaeChrome({children,header,footer}: {children:React.ReactNode;header:React.ReactNode;footer:React.ReactNode}) {
 const checkout = usePathname().startsWith("/ae/checkout");
 return <>{!checkout && header}{children}{!checkout && footer}</>;
}
