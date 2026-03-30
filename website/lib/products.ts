import { getSampleProducts } from "./sample-products";

// Product type definition
export interface ProductImages {
  main: string;
  hover?: string;
  lifestyle?: string;
  detail?: string;
  variants?: string[];
}

export interface Product {
  _id: string;
  id: number;
  name: string;
  price: number;
  final_price: number;
  discount_p: number;
  images: ProductImages;
  category?: "laser" | "color";
  __v?: number;
}

// Category type
export interface Category {
  id: string;
  name: string;
  description: string;
  basePrice: number;
  salePrice: number;
  products: Product[];
  featured?: boolean;
}

// Get all products (216 products from sample catalog)
export function getAllProducts(): Product[] {
  return getSampleProducts();
}

// Normalize string for comparison (handle spaces, underscores, URL encoding)
function normalizeSlug(str: string): string {
  return decodeURIComponent(str)
    .toLowerCase()
    .replace(/[\s_-]+/g, '_')
    .trim();
}

// Get a single product by slug (name)
export function getProductBySlug(slug: string): Product | undefined {
  const products = getAllProducts();
  const normalizedSlug = normalizeSlug(slug);

  return products.find(
    (p) => normalizeSlug(p.name) === normalizedSlug
  );
}

// Get products by category
export function getProductsByCategory(category: "laser" | "color"): Product[] {
  const products = getAllProducts();
  return products.filter((p) => p.category === category);
}

// Get category configuration
export function getCategories(): Category[] {
  const products = getAllProducts();

  return [
    {
      id: "laser",
      name: "Laser Engraved",
      description: "Premium laser-engraved metal credit cards",
      basePrice: 14999,
      salePrice: 2999,
      products: products.filter((p) => p.category === "laser"),
      featured: true,
    },
    {
      id: "color",
      name: "Color Series",
      description: "Vibrant full-color printed metal cards",
      basePrice: 14999,
      salePrice: 2999,
      products: products.filter((p) => p.category === "color"),
      featured: false,
    },
  ];
}

// Format product name for display
export function formatProductName(name: string): string {
  return name
    .replace(/_/g, " ")
    .replace(/\b\w/g, (l) => l.toUpperCase());
}

// Generate slug from product name
export function generateSlug(name: string): string {
  return name.toLowerCase().replace(/ /g, "_");
}

// Get category for a specific product
export function getCategoryForProduct(product: Product): Category | undefined {
  const categories = getCategories();
  return categories.find((category) =>
    category.products.some((p) => p._id === product._id)
  );
}
