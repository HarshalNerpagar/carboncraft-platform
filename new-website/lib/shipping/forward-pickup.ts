export type PickupAddress = {
  name: string; phone: string; email: string; address: string; landmark: string;
  city: string; state: string; pincode: string;
};

export type ForwardPickupStatus = {
  state: string; order_number?: string | null; message?: string | null;
  address?: Partial<PickupAddress> | null; address_digest?: string | null;
  can_confirm?: boolean; can_request_otp?: boolean; can_verify_otp?: boolean;
  retry_after?: number; awb?: string | null; courier?: string | null;
  pickup_date?: string | null; label_ready?: boolean;
  tracking_status?: string | null; purpose?: string;
  tracking_checked_at?: string | null;
  phone_verified?: boolean;
};

export const EMPTY_PICKUP_ADDRESS: PickupAddress = {
  name: '', phone: '', email: '', address: '', landmark: '', city: '', state: '', pincode: '',
};

export const PICKUP_STAGE_LABELS: Record<string, string> = {
  awaiting_confirmation: 'Confirm your collection address', awaiting_code: 'Verify your courier contact',
  queued: 'Your request is queued', processing: 'Arranging your courier', booking: 'Arranging your courier',
  session_required: 'We are reconnecting to the courier', needs_review: 'Our team is checking your pickup',
  pickup_scheduled: 'Your pickup is scheduled', collected: 'Your card has been collected',
  in_transit: 'Your card is travelling to our workshop', workshop_delivered: 'Your card reached our workshop',
  awaiting_otp: 'Verify your courier contact', verification_rejected: 'Check your courier code',
  verification_queue: 'Your verification request is queued', verification_unknown: 'Checking courier verification',
  login_required: 'We are reconnecting to the courier', review_unknown: 'Checking your courier response',
  review_required: 'Our team is checking your pickup', completed: 'Your card reached our workshop', cancelled: 'Collection request closed',
  pickup_exception: 'Our team is checking a courier issue',
};

export function pickupError(data: { detail?: unknown }): string {
  return typeof data.detail === 'string' ? data.detail : 'We could not complete this step. Please check the pickup status before trying again.';
}

/** Courier calendar dates must keep their day when shown in another timezone. */
export function pickupDateLabel(value?: string | null): string | null {
  if (!value) return null;
  const iso = /^(\d{4})-(\d{2})-(\d{2})(?:$|T|\s)/.exec(value);
  const named = /^(\d{1,2})-([A-Za-z]{3})-(\d{4})$/.exec(value);
  const months = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'];
  const year = iso ? Number(iso[1]) : named ? Number(named[3]) : 0;
  const month = iso ? Number(iso[2]) - 1 : named ? months.indexOf(named[2].toLowerCase()) : -1;
  const day = iso ? Number(iso[3]) : named ? Number(named[1]) : 0;
  if (!year || month < 0 || month > 11 || day < 1 || day > 31) return value;
  const date = new Date(Date.UTC(year, month, day));
  if (date.getUTCMonth() !== month || date.getUTCDate() !== day) return value;
  return new Intl.DateTimeFormat('en-IN', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' }).format(date);
}
