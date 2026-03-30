import { redirect } from "next/navigation";

// Old route: /shipping/{orderNumber}/{mode} → redirect to new simplified route
interface Props {
  params: Promise<{ mode: string }>;
}

export default async function ShippingModeRedirect({ params }: Props) {
  const { mode } = await params;
  const target = mode === "pickup" ? "/shipping/pickup" : "/shipping/delivery";
  redirect(target);
}
