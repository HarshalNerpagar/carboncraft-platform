import { NextResponse } from "next/server";
import productsLocal from "@/lib/products_local.json";

const SITE_URL = process.env.NEXT_PUBLIC_SITE_URL || "https://neozap.carboncraft.in";

/**
 * GET /api/products/catalog
 *
 * Returns the full product catalog with local image paths.
 * Image URLs are returned as absolute URLs (e.g. https://neozap.carboncraft.in/images/products/...).
 *
 * Query params:
 *   ?category=laser|color  - filter by category
 */
export async function GET(request: Request) {
  const { searchParams } = new URL(request.url);
  const category = searchParams.get("category");

  let products = productsLocal.products;

  if (category) {
    products = products.filter(
      (p) => p.category?.toLowerCase() === category.toLowerCase()
    );
  }

  // Convert relative image paths to absolute URLs
  const productsWithAbsoluteUrls = products.map((p) => ({
    ...p,
    images: {
      main: `${SITE_URL}${p.images.main}`,
      variants: p.images.variants.map((v) => `${SITE_URL}${v}`),
    },
  }));

  return NextResponse.json(
    {
      total: productsWithAbsoluteUrls.length,
      products: productsWithAbsoluteUrls,
    },
    {
      headers: {
        "Cache-Control": "public, max-age=3600, s-maxage=86400",
        "Access-Control-Allow-Origin": "*",
      },
    }
  );
}
