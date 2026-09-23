import { notFound } from "next/navigation";
import CataloguePreview from "@/components/catalogue-preview/CataloguePreview";
import data from "@/components/catalogue-preview/catalogue.json";
export default async function Page({
  params,
}: {
  params: Promise<{ collection?: string[] }>;
}) {
  const { collection } = await params;
  const id = collection?.[0] ?? "all";
  if (
    (collection?.length ?? 0) > 1 ||
    (id !== "all" && !data.collections.some((c) => c.id === id))
  )
    notFound();
  return (
    <CataloguePreview
      collection={id}
      basePath="/ae/designs"
      productBase="/ae/design"
    />
  );
}
