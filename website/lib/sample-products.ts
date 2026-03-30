import type { Product } from "./products";
import productsData from "./new_products.json";

interface RawSampleProduct {
  _id: string;
  id: number;
  name: string;
  price: number;
  final_price: number;
  discount_p: number;
  images: {
    main: string;
    variants: string[];
    variants_by_color: { color: string; image: string }[];
  };
  category?: "laser" | "color";
  __v?: number;
}

/**
 * Get all sample products from new_products.json, mapped to the standard
 * Product type with INR pricing overrides (₹14,999 → ₹2,999, 80% off).
 */
export function getSampleProducts(): Product[] {
  const raw = productsData.products as RawSampleProduct[];

  return raw.map((p) => ({
    _id: p._id,
    id: p.id,
    name: p.name,
    price: 14999,
    final_price: 2999,
    discount_p: 80,
    images: {
      main: p.images.main,
      variants: p.images.variants,
    },
    category: p.category,
  }));
}

/**
 * Get all slugs for sample products (for static page generation).
 */
export function getAllSampleProductSlugs(): string[] {
  const raw = productsData.products as RawSampleProduct[];
  return raw.map((p) => p.name.toLowerCase());
}
