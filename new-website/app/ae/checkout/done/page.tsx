import { UaeReceipt } from "@/components/uae/UaeReceipt";
export default async function Page({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const p = await searchParams;
  return <UaeReceipt order={typeof p.order === "string" ? p.order : ""} />;
}
