export default function ProductLoading() {
  return (
    <div className="min-h-screen bg-black text-white">
      {/* Breadcrumb Skeleton */}
      <nav className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-4">
        <div className="flex items-center gap-2">
          <div className="h-4 w-12 bg-gray-800 rounded animate-pulse" />
          <span className="text-gray-600">/</span>
          <div className="h-4 w-16 bg-gray-800 rounded animate-pulse" />
          <span className="text-gray-600">/</span>
          <div className="h-4 w-24 bg-gray-700 rounded animate-pulse" />
        </div>
      </nav>

      {/* Main Content Skeleton */}
      <main className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pb-16">
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-8 lg:gap-12">
          {/* Left Column - Gallery Skeleton */}
          <div className="space-y-4">
            {/* Main Image */}
            <div className="aspect-[4/3] bg-gray-800 rounded-xl animate-pulse" />

            {/* Thumbnails */}
            <div className="flex gap-2 justify-center">
              {[1, 2, 3, 4].map((i) => (
                <div
                  key={i}
                  className="w-16 h-12 sm:w-20 sm:h-15 bg-gray-800 rounded-lg animate-pulse"
                />
              ))}
            </div>
          </div>

          {/* Right Column - Info Skeleton */}
          <div className="space-y-8">
            {/* Category Badge */}
            <div className="flex items-center gap-2">
              <div className="h-6 w-24 bg-gray-800 rounded-full animate-pulse" />
              <div className="h-6 w-16 bg-gray-800 rounded-full animate-pulse" />
            </div>

            {/* Title */}
            <div className="h-12 w-3/4 bg-gray-800 rounded animate-pulse" />

            {/* Price */}
            <div className="flex items-baseline gap-3">
              <div className="h-10 w-32 bg-gray-700 rounded animate-pulse" />
              <div className="h-6 w-20 bg-gray-800 rounded animate-pulse" />
            </div>

            {/* Live Indicator */}
            <div className="h-4 w-48 bg-gray-800 rounded animate-pulse" />

            {/* Quick Features */}
            <div className="grid grid-cols-2 gap-3">
              {[1, 2, 3, 4].map((i) => (
                <div
                  key={i}
                  className="h-6 bg-gray-800 rounded animate-pulse"
                />
              ))}
            </div>

            {/* Divider */}
            <hr className="border-gray-800" />

            {/* Quantity Selector */}
            <div className="space-y-4">
              <div className="h-6 w-32 bg-gray-800 rounded animate-pulse" />
              <div className="space-y-3">
                {[1, 2, 3].map((i) => (
                  <div
                    key={i}
                    className="h-16 bg-gray-800 rounded-xl animate-pulse"
                  />
                ))}
              </div>
            </div>

            {/* Order Button */}
            <div className="space-y-4">
              <div className="h-14 bg-gray-700 rounded-xl animate-pulse" />
              <div className="h-12 bg-gray-800 rounded-xl animate-pulse" />
            </div>

            {/* Trust Signals */}
            <div className="grid grid-cols-2 gap-4">
              {[1, 2, 3, 4].map((i) => (
                <div
                  key={i}
                  className="h-20 bg-gray-800 rounded-xl animate-pulse"
                />
              ))}
            </div>

            {/* Divider */}
            <hr className="border-gray-800" />

            {/* FAQ Sections */}
            <div className="space-y-3">
              <div className="h-6 w-40 bg-gray-800 rounded animate-pulse mb-4" />
              {[1, 2, 3, 4].map((i) => (
                <div
                  key={i}
                  className="h-14 bg-gray-800 rounded-xl animate-pulse"
                />
              ))}
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}
