import type { Metadata } from "next";
import { notFound } from "next/navigation";
import {
  getAllProducts,
  getProductBySlug,
  formatProductName,
  getCategoryForProduct,
} from "@/lib/products";
import { isShopifyCdnUrl, getShopifyImageUrl } from "@/lib/shopify-loader";
import ProductDetailClient from "./ProductDetailClient";

interface ProductPageProps {
  params: Promise<{ slug: string }>;
}

// Generate static params for all products
export async function generateStaticParams() {
  const products = getAllProducts();

  return products.map((product) => ({
    slug: product.name.toLowerCase(),
  }));
}

// Generate dynamic metadata for each product
export async function generateMetadata({
  params,
}: ProductPageProps): Promise<Metadata> {
  const { slug } = await params;
  const product = getProductBySlug(slug);

  if (!product) {
    return {
      title: "Product Not Found | NeoZap",
    };
  }

  const displayName = formatProductName(product.name);
  const category = getCategoryForProduct(product);

  return {
    title: `${displayName} | Premium ${category?.name || "Metal"} Card | NeoZap`,
    description: `Get the ${displayName} premium ${category?.name?.toLowerCase() || "metal"} card. Laser-engraved design starting at ₹${product.final_price.toLocaleString("en-IN")}. Fast shipping across India.`,
    keywords: `${displayName}, metal card, custom card, ${product.name}, NeoZap, premium card`,
    alternates: {
      canonical: `/product/${slug}`,
    },
    openGraph: {
      title: `${displayName} | NeoZap Premium Card`,
      description: `Premium laser-engraved ${displayName} card - ₹${product.final_price.toLocaleString("en-IN")}`,
      url: `https://neozap.carboncraft.in/product/${slug}`,
      type: "website",
      images: product.images.main
        ? [
            {
              url: product.images.main,
              width: 1200,
              height: 630,
              alt: displayName,
            },
          ]
        : [],
    },
  };
}

// Generate structured data for the product
function generateProductStructuredData(
  product: NonNullable<ReturnType<typeof getProductBySlug>>,
  categoryName: string,
  slug: string
) {
  const displayName = formatProductName(product.name);
  // Collect all available images
  const images = [
    product.images.main,
    product.images.hover,
    product.images.lifestyle,
    product.images.detail,
    ...(product.images.variants || []),
  ].filter(Boolean);

  const material = "Stainless Steel with Laser Engraving";
  const weight = "20g";

  return {
    "@context": "https://schema.org",
    "@type": "Product",
    "@id": `https://neozap.carboncraft.in/product/${slug}#product`,
    name: `${displayName} - Premium ${categoryName} Card`,
    description: `Premium ${categoryName.toLowerCase()} card featuring the ${displayName} design. Custom laser-engraved with precision craftsmanship. Compatible with all Indian bank cards (Visa, Mastercard, RuPay). NFC/contactless payments supported. Includes free priority shipping across India.`,
    image: images,
    brand: {
      "@type": "Brand",
      name: "NeoZap",
      logo: "https://neozap.carboncraft.in/images/neozap-logo.png",
    },
    manufacturer: {
      "@type": "Organization",
      name: "NeoZap",
      url: "https://neozap.carboncraft.in",
    },
    sku: `CC-${product._id}`,
    productID: product._id,
    gtin13: undefined, // Not applicable for custom products
    material: material,
    weight: {
      "@type": "QuantitativeValue",
      value: parseInt(weight),
      unitCode: "GRM",
      unitText: "grams",
    },
    width: {
      "@type": "QuantitativeValue",
      value: 85.6,
      unitCode: "MMT",
      unitText: "mm",
    },
    height: {
      "@type": "QuantitativeValue",
      value: 53.98,
      unitCode: "MMT",
      unitText: "mm",
    },
    category: categoryName,
    offers: {
      "@type": "Offer",
      "@id": `https://neozap.carboncraft.in/product/${slug}#offer`,
      url: `https://neozap.carboncraft.in/product/${slug}`,
      price: product.final_price,
      priceCurrency: "INR",
      priceValidUntil: new Date(Date.now() + 30 * 24 * 60 * 60 * 1000).toISOString().split("T")[0],
      availability: "https://schema.org/InStock",
      itemCondition: "https://schema.org/NewCondition",
      seller: {
        "@type": "Organization",
        name: "NeoZap",
        url: "https://neozap.carboncraft.in",
      },
      shippingDetails: {
        "@type": "OfferShippingDetails",
        shippingRate: {
          "@type": "MonetaryAmount",
          value: 0,
          currency: "INR",
        },
        shippingDestination: {
          "@type": "DefinedRegion",
          addressCountry: "IN",
        },
        deliveryTime: {
          "@type": "ShippingDeliveryTime",
          handlingTime: {
            "@type": "QuantitativeValue",
            minValue: 1,
            maxValue: 2,
            unitCode: "DAY",
          },
          transitTime: {
            "@type": "QuantitativeValue",
            minValue: 3,
            maxValue: 5,
            unitCode: "DAY",
          },
        },
      },
      hasMerchantReturnPolicy: {
        "@type": "MerchantReturnPolicy",
        applicableCountry: "IN",
        returnPolicyCategory: "https://schema.org/MerchantReturnFiniteReturnWindow",
        merchantReturnDays: 7,
        returnMethod: "https://schema.org/ReturnByMail",
        returnFees: "https://schema.org/FreeReturn",
      },
    },
    aggregateRating: {
      "@type": "AggregateRating",
      ratingValue: "4.9",
      bestRating: "5",
      worstRating: "1",
      ratingCount: "5000",
      reviewCount: "847",
    },
    review: [
      {
        "@type": "Review",
        reviewRating: {
          "@type": "Rating",
          ratingValue: "5",
          bestRating: "5",
        },
        author: {
          "@type": "Person",
          name: "Verified Customer",
        },
        reviewBody: "Amazing quality metal card! The laser engraving is super detailed.",
      },
    ],
    additionalProperty: [
      {
        "@type": "PropertyValue",
        name: "Card Compatibility",
        value: "Visa, Mastercard, RuPay",
      },
      {
        "@type": "PropertyValue",
        name: "Contactless Payment",
        value: "NFC/Tap-to-Pay Supported",
      },
      {
        "@type": "PropertyValue",
        name: "Warranty",
        value: "1 Year on Metal Finish",
      },
    ],
  };
}

// Generate breadcrumb structured data
function generateBreadcrumbStructuredData(
  product: NonNullable<ReturnType<typeof getProductBySlug>>,
  categoryName: string,
  slug: string
) {
  const displayName = formatProductName(product.name);

  return {
    "@context": "https://schema.org",
    "@type": "BreadcrumbList",
    itemListElement: [
      {
        "@type": "ListItem",
        position: 1,
        name: "Home",
        item: "https://neozap.carboncraft.in",
      },
      {
        "@type": "ListItem",
        position: 2,
        name: "Products",
        item: "https://neozap.carboncraft.in/products",
      },
      {
        "@type": "ListItem",
        position: 3,
        name: categoryName,
        item: `https://neozap.carboncraft.in/products?category=${categoryName.toLowerCase().replace(/\s+/g, "-")}`,
      },
      {
        "@type": "ListItem",
        position: 4,
        name: displayName,
        item: `https://neozap.carboncraft.in/product/${slug}`,
      },
    ],
  };
}

export default async function ProductPage({ params }: ProductPageProps) {
  const { slug } = await params;
  const product = getProductBySlug(slug);

  if (!product) {
    notFound();
  }

  const category = getCategoryForProduct(product);
  const categoryName = category?.name || "Laser Engraved";

  // Generate enhanced structured data
  const productStructuredData = generateProductStructuredData(product, categoryName, slug);
  const breadcrumbStructuredData = generateBreadcrumbStructuredData(product, categoryName, slug);

  // Build preload URL for the main product image
  const mainImageSrc = product.images.main;
  const preloadImageUrl = mainImageSrc
    ? isShopifyCdnUrl(mainImageSrc)
      ? getShopifyImageUrl(mainImageSrc, 1080)
      : `/_next/image?url=${encodeURIComponent(mainImageSrc)}&w=1080&q=75`
    : null;

  return (
    <div className="min-h-screen bg-black text-white">
      {/* Preload main product image for faster LCP */}
      {preloadImageUrl && (
        <link
          rel="preload"
          as="image"
          href={preloadImageUrl}
          fetchPriority="high"
        />
      )}

      {/* Product Structured Data */}
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(productStructuredData) }}
      />

      {/* Breadcrumb Structured Data */}
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(breadcrumbStructuredData) }}
      />

      {/* Main Content */}
      <ProductDetailClient
        product={product}
        categoryName={categoryName}
      />
    </div>
  );
}
