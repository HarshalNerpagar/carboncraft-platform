import data from '@/components/catalogue-preview/catalogue.json';
import type { CatalogDesign } from '@/components/catalog/catalog-data';
import { SITE_DOMAIN } from '@/lib/constants';

/** The approved collection. One pictured finish per design; no invented variants. */
export const catalogueDesigns: CatalogDesign[] = data.designs.map(d => {
  const category = data.collections.find(c => c.id === d.collection)!;
  const finish = data.finishes.find(f => f.id === d.finish)!;
  return {
    slug:d.id.toLowerCase(), name:d.name, category:d.collection, categoryLabel:category.name, categorySlug:category.id,
    tags:d.style, finishes:[finish.description], productionType:'laser', renderStatus:'pipeline',
    image:`https://${SITE_DOMAIN}/catalogue-preview-assets/${d.image}`, variants:[],
    imageNote:`Shown in ${finish.description}. This is the finish you are ordering. Names and card details are examples.`,
    showReviewSummary:false, showPriceAnchor:false,
    nameSlot:{x:0,y:0,maxWidth:0,align:'left',color:'ink'},
  };
});
const bySlug = new Map(catalogueDesigns.map(d => [d.slug,d]));
export const getCatalogueDesign = (slug:string) => bySlug.get(slug);
export function catalogueGallery(design:CatalogDesign) {
  return [
    {src:design.image+'#front',label:'Front',crop:'front' as const},
    {src:design.image+'#back',label:'Back',crop:'back' as const},
    {src:design.image+'#both',label:'Both sides'},
  ];
}
