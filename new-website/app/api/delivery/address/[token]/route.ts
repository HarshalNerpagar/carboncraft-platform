import { API_BASE_URL, WEBSITE_API_KEY } from '@/lib/api-config';
export const runtime = 'nodejs';
const headers = { 'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer', 'X-Robots-Tag': 'noindex, nofollow' };
async function proxy(req: Request, ctx: { params: Promise<{ token: string }> }) {
  const { token } = await ctx.params;
  if (!/^[A-Za-z0-9_-]{43}$/.test(token)) return Response.json({ detail: 'Address link not found' }, { status: 404, headers });
  if (!WEBSITE_API_KEY) return Response.json({ detail: 'Delivery service unavailable' }, { status: 503, headers });
  let body: string | undefined;
  if (req.method === 'POST') {
    // Same-origin browser requests only; the random link is still the authorization.
    const origin = req.headers.get('origin');
    if (origin && new URL(origin).host !== req.headers.get('host')) return Response.json({ detail: 'Invalid origin' }, { status: 403, headers });
    body = await req.text();
    if (body.length > 5000) return Response.json({ detail: 'Address is too long' }, { status: 413, headers });
    try { JSON.parse(body); } catch { return Response.json({ detail: 'Invalid address' }, { status: 400, headers }); }
  }
  try {
    const response = await fetch(`${API_BASE_URL}/delivery-address/${token}`, {
      method: req.method, body, cache: 'no-store', signal: AbortSignal.timeout(15000),
      headers: { 'Content-Type': 'application/json', 'X-API-Key': WEBSITE_API_KEY },
    });
    const data = await response.json();
    return Response.json(data, { status: response.status, headers });
  } catch {
    return Response.json({ detail: 'Connection interrupted. Check your booking status before trying again.' }, { status: 503, headers });
  }
}
export const GET = proxy;
export const POST = proxy;
