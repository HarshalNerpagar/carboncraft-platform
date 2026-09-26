"""No automatic mutation retries: a timeout may mean DTDC accepted the docket."""
import httpx
from app.core.config import settings
from app.integrations.http_pool import pooled_client

BASE = "https://pxapi.dtdc.in/api/customer/integration/consignment"


class DtdcError(Exception):
    def __init__(self, message, *, uncertain=False, pending=False):
        super().__init__(message)
        self.uncertain = uncertain
        self.pending = pending


class DtdcClient:
    async def request(self, method, path, *, payload=None, awb=None, pdf=False):
        if not settings.dtdc_api_key:
            raise DtdcError("DTDC credentials are not configured")
        try:
            async with pooled_client(timeout=40.0) as client:
                r = await client.request(method, BASE + path,
                    headers={"api-key": settings.dtdc_api_key},
                    params={"reference_number": awb} if awb else None, json=payload, timeout=40.0)
        except httpx.TransportError:
            raise DtdcError("DTDC connection interrupted; reconciliation required", uncertain=True) from None
        if pdf and r.status_code == 200 and r.content.startswith(b"%PDF"):
            return r.content
        try:
            data = r.json()
        except ValueError:
            raise DtdcError("Unexpected DTDC response", uncertain=True) from None
        if not isinstance(data, dict):
            raise DtdcError("Unexpected DTDC response", uncertain=True)
        if r.status_code >= 400 or data.get("error"):
            error = data.get("error") or {}
            msg = error.get("message", "DTDC request failed") if isinstance(error, dict) else "DTDC request failed"
            raise DtdcError(msg, uncertain=r.status_code >= 500 or r.status_code in (408, 429),
                            pending="booking sync" in msg.lower())
        if pdf:
            raise DtdcError("DTDC did not return a PDF")
        return data

    async def book(self, payload):
        data = await self.request("POST", "/upload/softdata/v2", payload=payload)
        if data.get("success") is not True or data.get("reference_number") != payload["reference_number"]:
            raise DtdcError("Booking acknowledgement needs reconciliation", uncertain=True)
        return data

    async def track(self, awb):
        return await self.request("GET", "/track", awb=awb)

    async def label(self, awb):
        return await self.request("GET", "/shippinglabel/stream", awb=awb, pdf=True)


dtdc_client = DtdcClient()
