import catalogue from "@/components/catalogue-preview/catalogue.json";

export interface HomepageDesign {
  src: string;
  thumb: string;
  href: string;
  name: string;
  alt: string;
}

// Resolve the curated homepage selection from the same source as the live catalogue.
// Only these small records cross the hero's client-component boundary.
function selectDesigns(ids: string[]): HomepageDesign[] {
  return ids.map((id) => {
    const design = catalogue.designs.find((item) => item.id === id);
    if (!design) throw new Error(`Missing homepage design: ${id}`);
    const finish = catalogue.finishes.find((item) => item.id === design.finish);
    return {
      src: `/catalogue-preview-assets/${design.image}`,
      thumb: `/catalogue-preview-assets/${design.thumb}`,
      href: `/design/${design.id.toLowerCase()}`,
      name: design.name,
      alt: `${design.name}, ${finish?.description ?? "a CarbonCraft metal card"}`,
    };
  });
}

export const homepageHeroDesigns = selectDesigns([
  "CC-N365", "CC-N385", "CC-N394", "CC-N349", "CC-N374",
]);

export const homepageFeaturedDesigns = selectDesigns([
  "CC-N365", "CC-N394", "CC-N349", "CC-N374",
  "CC-N057", "CC-N017", "CC-N337", "CC-N319",
]);

export const homepageDesignCount = catalogue.designs.length;
