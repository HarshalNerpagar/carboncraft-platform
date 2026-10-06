import { API_BASE_URL, WEBSITE_API_KEY } from '@/lib/api-config';
import { checkRateLimit, getClientIP, rateLimiters } from '@/lib/checkout/rate-limit';

export const runtime = 'nodejs';
const privateHeaders = { 'Cache-Control': 'private, no-store', 'Referrer-Policy': 'no-referrer', 'X-Robots-Tag': 'noindex, nofollow' };
type Context = { params: Promise<{ token: string; action?: string[] }> };

async function proxy(req: Request, ctx: Context) {
  const { token, action = [] } = await ctx.params;
  const path = action.join('/');
  const isRead = req.method === 'GET' && ['', 'label'].includes(path);
  const isWrite = req.method === 'POST' && ['confirm', 'otp/request', 'otp/verify'].includes(path);
  if (!/^[A-Za-z0-9_-]{20,100}\.[a-f0-9]{64}$/.test(token) || (!isRead && !isWrite))
    return Response.json({ detail: 'Pickup link not found.' }, { status: 404, headers: privateHeaders });
  if (!WEBSITE_API_KEY) return Response.json({ detail: 'Pickup service is temporarily unavailable.' }, { status: 503, headers: privateHeaders });
  let body: string | undefined;
  if (isWrite) {
    const origin = req.headers.get('origin');
    try {
      if (!origin || new URL(origin).host !== req.headers.get('host'))
        return Response.json({ detail: 'Invalid origin.' }, { status: 403, headers: privateHeaders });
    } catch { return Response.json({ detail: 'Invalid origin.' }, { status: 403, headers: privateHeaders }); }
    const limit = checkRateLimit(rateLimiters.shipping, 20, getClientIP(req));
    if (!limit.allowed) return limit.response;
    body = await req.text();
    if (body.length > 5000) return Response.json({ detail: 'Request is too long.' }, { status: 413, headers: privateHeaders });
    try {
      const data = JSON.parse(body);
      if (path === 'otp/verify' && !/^\d{6}$/.test(data.code || ''))
        return Response.json({ detail: 'Enter the six-digit Shiprocket courier code.' }, { status: 400, headers: privateHeaders });
    } catch { return Response.json({ detail: 'Invalid request.' }, { status: 400, headers: privateHeaders }); }
  }
  try {
    const response = await fetch(`${API_BASE_URL}/pickups/${encodeURIComponent(token)}${path ? `/${path}` : ''}`, {
      method: req.method, body, cache: 'no-store', signal: AbortSignal.timeout(25000),
      headers: { 'Content-Type': 'application/json', 'X-API-Key': WEBSITE_API_KEY },
    });
    if (path === 'label' && response.ok && response.headers.get('content-type')?.includes('application/pdf'))
      return new Response(await response.arrayBuffer(), { headers: { ...privateHeaders, 'Content-Type': 'application/pdf', 'Content-Disposition': 'attachment; filename="carboncraft-pickup-label.pdf"' } });
    return Response.json(await response.json(), { status: response.status, headers: privateHeaders });
  } catch {
    return Response.json({ detail: 'Connection interrupted. Check your pickup status before trying again.' }, { status: 503, headers: privateHeaders });
  }
}
export const GET = proxy;
export const POST = proxy;
