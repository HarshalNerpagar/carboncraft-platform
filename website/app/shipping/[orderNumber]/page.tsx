import { redirect } from "next/navigation";

// Old route: /shipping/{orderNumber} → redirect to new simplified route
export default function ShippingRedirect() {
  redirect("/shipping/delivery");
}
