import { API_BASE_URL, WEBSITE_API_KEY } from '@/lib/api-config';
import { checkRateLimit, getClientIP, rateLimiters } from '@/lib/pickup-rate-limit';
export const runtime = 'nodejs';
const headers = { 'Cache-Control': 'private, no-store', 'Referrer-Policy': 'no-referrer' };
export async function GET(request: Request, context: { params: Promise<{ pincode: string }> }) {
  const rate = checkRateLimit(rateLimiters.shipping, 20, getClientIP(request));
  if (!rate.allowed) return rate.response;
  const { pincode } = await context.params;
  if (!/^[1-9][0-9]{5}$/.test(pincode)) return Response.json({ success: false }, { status: 400, headers });
  if (!WEBSITE_API_KEY) return Response.json({ success: false }, { status: 503, headers });
  try {
    const response = await fetch(`${API_BASE_URL}/shipping/pincode/${pincode}`, {
      cache: 'no-store', signal: AbortSignal.timeout(12000), headers: { 'X-API-Key': WEBSITE_API_KEY, Accept: 'application/json' },
    });
    const data = await response.json();
    return Response.json(data, { status: response.status, headers });
  } catch { return Response.json({ success: false }, { status: 503, headers }); }
}
