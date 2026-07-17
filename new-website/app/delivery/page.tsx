// app/delivery/page.tsx — the Shiprocket delivery-booking form. Agents share this as
// shiprocket.carboncraft.in/delivery on WhatsApp (same Next app serves that host), so the
// URL is fixed. Private operational surface → noindex, not in the sitemap.
import type { Metadata } from "next";
import { ShipmentForm } from "@/components/shipping/ShipmentForm";

export const metadata: Metadata = {
  title: "Delivery details",
  description: "Tell us where to deliver your metal card.",
  robots: { index: false, follow: false },
};

export default function DeliveryPage() {
  return <ShipmentForm mode="delivery" />;
}
