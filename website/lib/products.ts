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

// All designs for category-based product generation
const allDesigns = [
  { name: "New York", image: "https://carboncraft.in/images/products/new_york/main.webp" },
  { name: "Grumpy", image: "https://carboncraft.in/images/products/grumpy/main.webp" },
  { name: "Script Dragon", image: "https://carboncraft.in/images/products/script_dragon/main.webp" },
  { name: "Galactic Journey", image: "https://carboncraft.in/images/products/galactic_journey/main.webp" },
  { name: "UNO Reverse", image: "https://carboncraft.in/images/products/uno_reverse/main.webp" },
  { name: "Sword Design", image: "https://carboncraft.in/images/products/sword/main.webp" },
  { name: "Batman", image: "https://carboncraft.in/images/products/batman/main.webp" },
  { name: "John Wick", image: "https://carboncraft.in/images/products/john_wick/main.webp" },
  { name: "Joker", image: "https://carboncraft.in/images/products/joker/main.webp" },
  { name: "Mandala", image: "https://carboncraft.in/images/products/mandala/main.webp" },
  { name: "Myers", image: "https://carboncraft.in/images/products/myers/main.webp" },
  { name: "Blue Eyes White Dragon", image: "https://carboncraft.in/images/products/blue_eyes_white_dragon/main.webp" },
  { name: "Pirate Ship", image: "https://carboncraft.in/images/products/pirate_ship/main.webp" },
  { name: "Broke AF", image: "https://carboncraft.in/images/products/broke_af/main.webp" },
  { name: "Retro Cam", image: "https://carboncraft.in/images/products/RetroCam/main.webp" },
  { name: "Pablo", image: "https://carboncraft.in/images/products/pablo/main.webp" },
  { name: "All Seeing Eye", image: "https://carboncraft.in/images/products/all_seeing_eye/main.webp" },
  { name: "Bitcoin Studio", image: "https://carboncraft.in/images/products/bitcoin_studio/main.webp" },
  { name: "Moon & Dagger", image: "https://carboncraft.in/images/products/moon_&_dagger/main.webp" },
  { name: "Lone Wolf", image: "https://carboncraft.in/images/products/lone_wolf/main.webp" },
  { name: "UNO +4", image: "https://carboncraft.in/images/products/UNO_+4/main.webp" },
  { name: "Astro Man", image: "https://carboncraft.in/images/products/astro_man/main.webp" },
  { name: "Help Me I'm Poor", image: "https://carboncraft.in/images/products/help_me_i'm_poor/main.webp" },
  { name: "Suits", image: "https://carboncraft.in/images/products/suits/main.webp" },
  { name: "In Crypto We Trust", image: "https://carboncraft.in/images/products/in_crypto_we_trust/main.webp" },
  { name: "Chucky", image: "https://carboncraft.in/images/products/chucky/main.webp" },
  { name: "Scream", image: "https://carboncraft.in/images/products/scream/main.webp" },
  { name: "Lambo", image: "https://carboncraft.in/images/products/lambo/main.webp" },
  { name: "Boise", image: "https://carboncraft.in/images/products/boise/main.webp" },
  { name: "Risk Everything", image: "https://carboncraft.in/images/products/risk_everything/main.webp" },
];

// Generate products for each category
function generateCategoryProducts(): Product[] {
  const products: Product[] = [];

  // Metal Cards - ₹4599 → ₹2999 (37% off)
  allDesigns.forEach((design, index) => {
    products.push({
      _id: String(index + 1),
      id: index + 1,
      images: { main: design.image },
      price: 4599,
      discount_p: 37,
      name: design.name.toLowerCase().replace(/ /g, "_"),
      final_price: 2999,
    });
  });

  // Plastic Cards - ₹2599 → ₹999 (62% off)
  allDesigns.forEach((design, index) => {
    products.push({
      _id: String(100 + index + 1),
      id: 100 + index + 1,
      images: { main: design.image },
      price: 2599,
      discount_p: 62,
      name: design.name.toLowerCase().replace(/ /g, "_") + "_plastic",
      final_price: 999,
    });
  });

  // Tap & Pay Cards - ₹11599 → ₹7999 (31% off)
  allDesigns.forEach((design, index) => {
    products.push({
      _id: String(200 + index + 1),
      id: 200 + index + 1,
      images: { main: design.image },
      price: 11599,
      discount_p: 31,
      name: design.name.toLowerCase().replace(/ /g, "_") + "_tap",
      final_price: 7999,
    });
  });

  return products;
}

// Get all products
export function getAllProducts(): Product[] {
  return generateCategoryProducts();
}

// Normalize string for comparison (handle spaces, underscores, URL encoding)
function normalizeSlug(str: string): string {
  return decodeURIComponent(str)
    .toLowerCase()
    .replace(/[\s_-]+/g, '_')  // Replace spaces, underscores, hyphens with single underscore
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
export function getProductsByCategory(category: "metal" | "plastic" | "tapnpay"): Product[] {
  const products = getAllProducts();

  switch (category) {
    case "metal":
      return products.filter(
        (p) =>
          !p.name.toLowerCase().includes("plastic") &&
          !p.name.toLowerCase().includes("tap")
      );
    case "plastic":
      return products.filter((p) => p.name.toLowerCase().includes("plastic"));
    case "tapnpay":
      return products.filter((p) => p.name.toLowerCase().includes("tap"));
    default:
      return products;
  }
}

// Get categorized products
export function getCategorizedProducts(): {
  metal: Product[];
  plastic: Product[];
  tapnpay: Product[];
} {
  return {
    metal: getProductsByCategory("metal"),
    plastic: getProductsByCategory("plastic"),
    tapnpay: getProductsByCategory("tapnpay"),
  };
}

// Get category configuration
export function getCategories(): Category[] {
  const categorized = getCategorizedProducts();

  return [
    {
      id: "metal",
      name: "Metal Cards",
      description: "Premium laser-engraved metal credit cards",
      basePrice: 4599,
      salePrice: 2999,
      products: categorized.metal,
      featured: true,
    },
    {
      id: "plastic",
      name: "Plastic Cards",
      description: "High-quality printed plastic card designs",
      basePrice: 2599,
      salePrice: 999,
      products: categorized.plastic,
      featured: false,
    },
    {
      id: "tapnpay",
      name: "Tap & Pay Cards",
      description: "Contactless metal cards with NFC technology",
      basePrice: 11599,
      salePrice: 7999,
      products: categorized.tapnpay,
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
