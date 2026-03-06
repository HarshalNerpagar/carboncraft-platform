import type { Metadata } from "next";
import OrderConfirmationClient from "./OrderConfirmationClient";

export const metadata: Metadata = {
  title: "Order Confirmed | NeoZap",
  description:
    "Your order has been confirmed. Thank you for choosing NeoZap premium metal cards.",
  robots: "noindex, nofollow",
};

export default function OrderConfirmationPage() {
  return <OrderConfirmationClient />;
}
