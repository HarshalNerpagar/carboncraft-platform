import { NextResponse } from "next/server";
import {
  getAllProducts,
  getCategories,
  formatProductName,
  getCategoryForProduct,
} from "@/lib/products";

/**
 * Products API - AI Crawler Friendly
 *
 * Provides structured product data for AI systems and crawlers.
 * Returns products in JSON-LD compatible format for easy parsing.
 */

const SITE_URL = process.env.NEXT_PUBLIC_SITE_URL || "https://carboncraft.in";

export async function GET(request: Request) {
  const { searchParams } = new URL(request.url);
  const category = searchParams.get("category");
  const format = searchParams.get("format") || "json";

  try {
    const allProducts = getAllProducts();
    const categories = getCategories();

    // Filter by category if specified
    let products = allProducts;
    if (category) {
      const categoryData = categories.find(
        (c) => c.id.toLowerCase() === category.toLowerCase()
      );
      if (categoryData) {
        products = categoryData.products;
      }
    }

    // Build response data
    const productsData = products.map((product) => {
      const displayName = formatProductName(product.name);
      const slug = product.name.toLowerCase().replace(/\s+/g, "-");
      const categoryInfo = getCategoryForProduct(product);
      const categoryName = categoryInfo?.name || "Metal Cards";

      // Determine material and type
      const isPlastic = product.name.includes("plastic");
      const isTapNPay = product.name.includes("tap");
      const material = isTapNPay
        ? "Premium Metal with NFC Chip"
        : isPlastic
        ? "Premium PVC Plastic"
        : "Stainless Steel with Laser Engraving";

      return {
        "@type": "Product",
        "@id": `${SITE_URL}/product/${slug}#product`,
        productId: product._id,
        sku: `CC-${product._id}`,
        name: displayName,
        displayName: `${displayName} - Premium ${categoryName}`,
        slug: slug,
        url: `${SITE_URL}/product/${slug}`,
        description: `Premium ${categoryName.toLowerCase()} featuring the ${displayName} design. Custom laser-engraved with precision craftsmanship.`,
        category: categoryName,
        categoryId: categoryInfo?.id || "metal",
        material: material,
        image: {
          main: product.images.main,
          hover: product.images.hover || null,
          lifestyle: product.images.lifestyle || null,
          detail: product.images.detail || null,
        },
        pricing: {
          currency: "INR",
          originalPrice: product.price,
          salePrice: product.final_price,
          discountPercentage: product.discount_p,
          formattedPrice: `₹${product.final_price.toLocaleString("en-IN")}`,
          formattedOriginalPrice: `₹${product.price.toLocaleString("en-IN")}`,
        },
        availability: "InStock",
        shipping: {
          freeShipping: true,
          shippingCountry: "India",
          deliveryTime: "5-7 business days",
        },
        features: [
          "Compatible with Visa, Mastercard, RuPay",
          "NFC/Contactless payments supported",
          "1-year warranty on finish",
          "Free priority shipping across India",
        ],
      };
    });

    // Build category summary
    const categorySummary = categories.map((cat) => ({
      id: cat.id,
      name: cat.name,
      description: cat.description,
      productCount: cat.products.length,
      priceRange: {
        from: cat.salePrice,
        to: cat.salePrice,
        currency: "INR",
        formattedFrom: `₹${cat.salePrice.toLocaleString("en-IN")}`,
      },
      url: `${SITE_URL}/products?category=${cat.id}`,
    }));

    // Plain text format for AI crawlers that prefer text
    if (format === "text") {
      const textOutput = productsData
        .map(
          (p) =>
            `${p.displayName}\n` +
            `  URL: ${p.url}\n` +
            `  Price: ${p.pricing.formattedPrice} (was ${p.pricing.formattedOriginalPrice})\n` +
            `  Category: ${p.category}\n` +
            `  Material: ${p.material}\n` +
            `  Availability: In Stock\n`
        )
        .join("\n");

      return new NextResponse(textOutput, {
        headers: {
          "Content-Type": "text/plain; charset=utf-8",
          "Cache-Control": "public, max-age=3600, s-maxage=86400",
        },
      });
    }

    // JSON-LD compatible response
    const response = {
      "@context": "https://schema.org",
      "@type": "ItemList",
      name: "CarbonCraft Products",
      description: "Premium metal credit card designs and customization options",
      url: `${SITE_URL}/products`,
      numberOfItems: productsData.length,
      itemListElement: productsData.map((product, index) => ({
        "@type": "ListItem",
        position: index + 1,
        item: product,
      })),
      categories: categorySummary,
      business: {
        "@type": "Organization",
        name: "CarbonCraft",
        url: SITE_URL,
        contactPoint: {
          "@type": "ContactPoint",
          telephone: "+91-8421373429",
          email: "support@carboncraft.in",
        },
      },
      metadata: {
        generatedAt: new Date().toISOString(),
        totalProducts: productsData.length,
        apiVersion: "1.0",
        documentation: `${SITE_URL}/llms.txt`,
      },
    };

    return NextResponse.json(response, {
      headers: {
        "Cache-Control": "public, max-age=3600, s-maxage=86400",
        "X-Content-Type-Options": "nosniff",
      },
    });
  } catch (error) {
    console.error("Products API error:", error);
    return NextResponse.json(
      { error: "Failed to fetch products" },
      { status: 500 }
    );
  }
}
