import type { Metadata } from "next";
import { getCategories, getAllProducts } from "@/lib/products";
import ProductsPageClient from "@/components/products/ProductsPageClient";

export const metadata: Metadata = {
  title: "Premium Metal Cards Collection | Custom Designs",
  description:
    "Browse CarbonCraft's premium metal card collection. Choose from 85+ unique designs including Batman, John Wick, Crypto themes. Metal cards from ₹2,999, Plastic from ₹999.",
  keywords:
    "metal cards collection, custom card designs, Batman metal card, John Wick card, crypto cards, premium card designs, laser engraved cards",
  alternates: {
    canonical: "/products",
  },
  openGraph: {
    title: "Premium Metal Cards Collection | CarbonCraft",
    description:
      "Browse 85+ unique metal card designs. Custom laser-engraved premium cards starting at ₹2,999.",
    url: "https://carboncraft.in/products",
    type: "website",
  },
};

// Generate structured data for the products page
function generateStructuredData(productCount: number) {
  return {
    "@context": "https://schema.org",
    "@type": "ItemList",
    name: "CarbonCraft Premium Metal Cards Collection",
    description: "Browse our collection of premium custom metal credit cards",
    numberOfItems: productCount,
    itemListElement: [
      {
        "@type": "ListItem",
        position: 1,
        name: "Metal Cards",
        description: "Premium laser-engraved metal credit cards - ₹2,999",
      },
      {
        "@type": "ListItem",
        position: 2,
        name: "Plastic Cards",
        description: "High-quality printed plastic card designs - ₹999",
      },
      {
        "@type": "ListItem",
        position: 3,
        name: "Tap & Pay Cards",
        description: "Contactless metal cards with NFC technology - ₹7,999",
      },
    ],
  };
}

export default function ProductsPage() {
  const categories = getCategories();
  const allProducts = getAllProducts();
  const structuredData = generateStructuredData(allProducts.length);

  return (
    <div className="min-h-screen bg-black text-white relative">
      {/* Structured Data */}
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(structuredData) }}
      />

      {/* Compact Header */}
      <div className="text-center py-8 sm:py-12 lg:py-8 px-4">
        <h1 className="text-4xl md:text-5xl lg:text-6xl font-heading font-bold text-white mb-4 lg:mb-4">
          Our <span className="text-[#DDBE64]">Collection</span>
        </h1>
        <p className="text-base font-body text-gray-400 max-w-xl mx-auto mb-6 lg:mb-8 hidden sm:block">
          Choose from metal, plastic, or contactless card solutions
        </p>

        {/* Category Navigation - Client Component */}
        <ProductsPageClient categories={categories} />
      </div>
    </div>
  );
}
