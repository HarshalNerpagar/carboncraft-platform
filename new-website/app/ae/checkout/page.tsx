import { notFound } from "next/navigation";
import { getCatalogueDesign } from "@/lib/catalogue-designs";
import { UaeCheckout } from "@/components/uae/UaeCheckout";
import { UAE_PRICE, UAE_CUSTOM_PRICE } from "@/lib/market";
export const dynamic = "force-dynamic";
export default async function Page({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const q = await searchParams;
  const custom = q.design === "custom";
  if (custom) return <UaeCheckout design={{slug: "custom", name: "Your custom design", image: "", finish: "Custom artwork"}} enabled={process.env.UAE_CHECKOUT_ENABLED === "true"} price={UAE_CUSTOM_PRICE} />;
  const sourceDesign =
    typeof q.design === "string" ? getCatalogueDesign(q.design) : undefined;
  if (!sourceDesign) notFound();
  const design = {
    ...sourceDesign,
    image: sourceDesign.image.replace(/^https:\/\/carboncraft\.in/, ""),
  };
  return (
    <UaeCheckout
      design={{
        slug: design.slug,
        name: design.name,
        image: design.image,
        finish: design.finishes[0],
      }}
      enabled={process.env.UAE_CHECKOUT_ENABLED === "true"}
      price={UAE_PRICE}
    />
  );
}
