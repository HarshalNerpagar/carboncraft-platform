export const forwardPickupLabels: Record<string, string> = {
  awaiting_confirmation: 'Customer confirmation needed', awaiting_code: 'Customer courier OTP needed',
  queued: 'Queued', processing: 'Booking in progress', booking: 'Booking in progress',
  session_required: 'Reconnect seller account', needs_review: 'Staff review needed',
  awaiting_otp: 'Customer courier OTP needed', verification_rejected: 'Customer courier code rejected',
  verification_queue: 'Courier verification queued', verification_unknown: 'Checking verification outcome',
  login_required: 'Reconnect seller account', review_unknown: 'Reconciling courier response',
  pickup_exception: 'Courier collection needs attention',
  review_required: 'Staff review needed', completed: 'Courier reports delivery to workshop', cancelled: 'Collection request closed',
  pickup_scheduled: 'Pickup scheduled', collected: 'Collected', in_transit: 'Travelling to workshop', workshop_delivered: 'Courier reports delivery to workshop',
};

export function pickupDate(value?: string | null) {
  if (!value) return 'Not yet recorded';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit' });
}
