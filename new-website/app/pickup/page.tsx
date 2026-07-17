// app/pickup/page.tsx — the Shiprocket reverse-pickup form. Agents share this as
// shiprocket.carboncraft.in/pickup on WhatsApp (same Next app serves that host), so the
// URL is fixed. Private operational surface → noindex, not in the sitemap.
import type { Metadata } from "next";
import { ShipmentForm } from "@/components/shipping/ShipmentForm";

export const metadata: Metadata = {
  title: "Pickup details",
  description: "Tell us where our courier should collect your card.",
  robots: { index: false, follow: false },
};

export default function PickupPage() {
  return <ShipmentForm mode="pickup" />;
}
