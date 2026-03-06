export default function ShippingLoading() {
  return (
    <div className="min-h-screen bg-[#0a0a0a] flex items-center justify-center">
      <div className="text-center">
        <div className="animate-spin rounded-full h-16 w-16 border-b-2 border-[#20c8a4] mx-auto mb-4" />
        <p className="text-white font-body">Loading shipping form...</p>
      </div>
    </div>
  );
}
