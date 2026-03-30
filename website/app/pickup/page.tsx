import type { Metadata } from "next";
import ShippingFormClient from "../shipping/ShippingFormClient";

export const metadata: Metadata = {
  title: "Pickup Details | CarbonCraft",
  description:
    "Enter your address so our courier can pick up your card.",
  robots: "noindex, nofollow",
};

export default function PickupPage() {
  return <ShippingFormClient mode="pickup" />;
}
