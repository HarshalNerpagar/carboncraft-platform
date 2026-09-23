import { UaeReceipt } from "@/components/uae/UaeReceipt";
export default async function Page({
  params,
}: {
  params: Promise<{ order: string }>;
}) {
  const { order } = await params;
  return <UaeReceipt order={order} />;
}
