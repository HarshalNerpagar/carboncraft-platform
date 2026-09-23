import { UaeDetails } from "@/components/uae/UaeDetails";
export default async function Page({
  params,
}: {
  params: Promise<{ order: string }>;
}) {
  const { order } = await params;
  return <UaeDetails order={order} />;
}
