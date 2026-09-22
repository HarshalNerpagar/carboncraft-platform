import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { ProductPageTemplate } from '@/components/product/ProductPageTemplate';
import type { CatalogDesign } from '@/components/catalog/catalog-data';
import { CardImage } from '@/components/ui/CardImage';
import data from '@/components/catalogue-preview/catalogue.json';

const BASE = '/catalogue-preview';
const asset = (path: string) => '/catalogue-preview-assets/' + path;
const findDesign = (id: string) => data.designs.find(d => d.id.toLowerCase() === id.toLowerCase());
type Params = Promise<{ id: string }>;

export async function generateMetadata({params}: {params:Params}): Promise<Metadata> {
  const d = findDesign((await params).id);
  return { title: d ? `${d.name} metal card` : 'Design not found', robots:{index:false,follow:false} };
}

export default async function PreviewProductPage({params}: {params:Params}) {
  const d = findDesign((await params).id);
  if (!d) notFound();
  const category = data.collections.find(c => c.id === d.collection)!;
  const finish = data.finishes.find(f => f.id === d.finish)!;
  const design: CatalogDesign = {
    slug:d.id.toLowerCase(),name:d.name,category:d.collection,categoryLabel:category.name,categorySlug:category.id,
    tags:d.style,finishes:[finish.name],productionType:'laser',renderStatus:'pipeline',image:asset(d.image),variants:[],
    imageNote:`Shown in ${finish.description}. Names and card details are examples.`,
    showReviewSummary:false,showPriceAnchor:false,
    nameSlot:{x:0,y:0,maxWidth:0,align:'left',color:'ink'},
  };
  const related = data.designs.filter(x => x.collection === d.collection && x.id !== d.id).sort((a,b)=>a.rank-b.rank).slice(0,4);
  return <ProductPageTemplate design={design} rating={{average:'0',count:0}} purchaseEnabled={false}
    catalogueHref={BASE+'/'} categoryHref={`${BASE}/${category.id}`}
    galleryViews={[
      {src:asset(d.image)+'#front',label:'Front',crop:'front'},
      {src:asset(d.image)+'#back',label:'Back',crop:'back'},
      {src:asset(d.image)+'#both',label:'Both sides'},
    ]}
    related={related.map(x => <a key={x.id} href={`${BASE}/design/${x.id.toLowerCase()}`} className="group block">
      <div className="relative aspect-[1.53] overflow-hidden rounded-lg bg-surface"><CardImage src={asset(x.thumb)} alt={`${x.name} metal card`} className="absolute top-0 left-0 h-auto w-full"/></div>
      <p className="mt-1.5 text-[13px] font-semibold leading-tight text-ink">{x.name}</p>
    </a>)}
  />;
}
