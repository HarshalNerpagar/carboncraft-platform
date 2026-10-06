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

const validationFieldLabels: Record<string, string> = {
  pickup_location: 'Collection location name', name: 'Collection name', phone: 'Collection phone',
  email: 'Collection email', address: 'Collection street address', address_2: 'Collection landmark',
  city: 'Collection city', state: 'Collection state', pin_code: 'Collection PIN code', country: 'Collection country',
  order_id: 'Order reference', shipment_id: 'Shipment reference', courier_id: 'Courier service',
  billing_customer_name: 'Delivery name', billing_last_name: 'Delivery last name', billing_phone: 'Delivery phone',
  billing_email: 'Delivery email', billing_address: 'Delivery street address', billing_address_2: 'Delivery landmark',
  billing_city: 'Delivery city', billing_state: 'Delivery state', billing_pincode: 'Delivery PIN code', billing_country: 'Delivery country',
  shipping_customer_name: 'Delivery name', shipping_last_name: 'Delivery last name', shipping_phone: 'Delivery phone',
  shipping_email: 'Delivery email', shipping_address: 'Delivery street address', shipping_address_2: 'Delivery landmark',
  shipping_city: 'Delivery city', shipping_state: 'Delivery state', shipping_pincode: 'Delivery PIN code', shipping_country: 'Delivery country',
};
const validationReasonLabels: Record<string, string> = {
  required: 'This detail is required.', invalid_length: 'Check the length of this value.',
  street_details_required: 'Add house/building and street details.', invalid: 'Check this value.',
  duplicate: 'Already exists; review the existing record.',
};
export function pickupValidationMessages(fields?: Record<string, string>) {
  return Object.entries(fields || {}).flatMap(([key, value]) => {
    if (!Object.hasOwn(validationFieldLabels, key) || typeof value !== 'string' || !Object.hasOwn(validationReasonLabels, value)) return [];
    const field = validationFieldLabels[key], reason = validationReasonLabels[value];
    return field && reason ? [`${field}: ${reason}`] : [];
  });
}
