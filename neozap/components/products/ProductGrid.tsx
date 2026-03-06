import { type Product } from "@/lib/products";
import ProductCard from "./ProductCard";

interface ProductGridProps {
  products: Product[];
}

export default function ProductGrid({ products }: ProductGridProps) {
  if (products.length === 0) {
    return (
      <div className="text-center py-16">
        <div className="text-6xl mb-4">🔄</div>
        <h3 className="text-2xl font-heading font-semibold text-white mb-2">
          Coming Soon
        </h3>
        <p className="text-base font-body text-gray-400">
          We&apos;re working on adding more designs to this collection
        </p>
      </div>
    );
  }

  return (
    <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5 gap-3 sm:gap-4 lg:gap-6">
      {products.map((product, index) => (
        <ProductCard
          key={product._id || index}
          product={product}
          priority={index < 4}
        />
      ))}
    </div>
  );
}
