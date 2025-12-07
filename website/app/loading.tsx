export default function Loading() {
  return (
    <div className="min-h-screen bg-black flex items-center justify-center">
      <div className="text-center">
        {/* Animated Logo/Spinner */}
        <div className="relative w-16 h-16 mx-auto mb-4">
          {/* Outer ring */}
          <div className="absolute inset-0 border-4 border-[#DDBE64]/20 rounded-full" />
          {/* Spinning ring */}
          <div className="absolute inset-0 border-4 border-transparent border-t-[#DDBE64] rounded-full animate-spin" />
        </div>

        {/* Loading text */}
        <p className="text-[#DDBE64] font-ui font-medium text-sm tracking-wider animate-pulse">
          LOADING...
        </p>
      </div>
    </div>
  );
}
