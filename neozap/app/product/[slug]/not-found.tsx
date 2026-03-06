import Link from "next/link";

export default function ProductNotFound() {
  return (
    <div className="min-h-screen bg-black text-white flex items-center justify-center px-4">
      <div className="text-center max-w-md">
        <div className="text-8xl mb-6">🔍</div>
        <h1 className="text-4xl font-heading font-bold mb-4">
          Product Not Found
        </h1>
        <p className="text-gray-400 mb-8">
          Sorry, we couldn&apos;t find the product you&apos;re looking for. It may have
          been removed or the link might be incorrect.
        </p>
        <div className="flex flex-col sm:flex-row gap-4 justify-center">
          <Link
            href="/products"
            className="bg-[#20c8a4] hover:bg-[#1AAE8E] text-black font-bold py-3 px-8 rounded-xl transition-colors"
          >
            Browse Products
          </Link>
          <Link
            href="/"
            className="border border-gray-600 hover:border-[#20c8a4] text-white font-medium py-3 px-8 rounded-xl transition-colors"
          >
            Go Home
          </Link>
        </div>
      </div>
    </div>
  );
}
