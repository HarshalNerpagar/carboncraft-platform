"""No automatic mutation retries: a timeout may mean DTDC accepted the docket."""
import httpx
from app.core.config import settings
from app.integrations.http_pool import pooled_client

BASE = "https://pxapi.dtdc.in/api/customer/integration/consignment"


class DtdcError(Exception):
    def __init__(self, message, *, uncertain=False, pending=False, reference_not_found=False):
        super().__init__(message)
        self.uncertain = uncertain
        self.pending = pending
        self.reference_not_found = reference_not_found


def exact_reference_not_found(status_code, data):
    """Only DTDC's observed tracking rejection establishes absence.

    A timeout, auth failure, generic validation response or malformed body
    must never permit a first booking POST against an assigned docket.
    """
    if status_code != 400 or not isinstance(data, dict):
        return False
    error = data.get('error')
    return (isinstance(error, dict) and error.get('code') == 'WRONG_INPUT'
        and error.get('message') == 'Reference number is not valid')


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
                            pending="booking sync" in msg.lower(),
                            reference_not_found=(method == 'GET' and path == '/track'
                                and exact_reference_not_found(r.status_code, data)))
        if pdf:
            raise DtdcError("DTDC did not return a PDF")
        return data

    async def book(self, payload):
        data = await self.request("POST", "/upload/softdata/v2", payload=payload)
        if data.get("success") is not True or data.get("reference_number") != payload["reference_number"]:
            raise DtdcError("Booking acknowledgement needs reconciliation", uncertain=True)
        return data

    async def pickup_origin_hub(self, origin_pin, destination_pin):
        """Resolve the actual origin branch; never substitute the account's workshop hub."""
        try:
            async with pooled_client(timeout=30.0) as client:
                response = await client.request("POST",
                    "https://smarttrack-ctbsplus.dtdc.com/ratecalapi/PincodeApiCall",
                    json={"orgPincode": origin_pin, "desPincode": destination_pin}, timeout=30.0)
                response.raise_for_status()
                data = response.json()
        except (httpx.HTTPError, ValueError):
            raise DtdcError("Could not verify the DTDC pickup origin branch") from None
        route = (data.get("ZIPCODE_RESP") or [{}])[0]
        services = {r.get("NAME") for r in data.get("SERV_LIST_DTLS", [])}
        branches = data.get("SERV_ORG_BR") or []
        if (route.get("ORGPIN") != origin_pin or route.get("DESTPIN") != destination_pin
                or route.get("SERVFLAG") != "Y" or "B2C PRIORITY" not in services
                or len(branches) != 1 or not branches[0].get("CODE")):
            raise DtdcError("DTDC did not confirm this air route and a unique pickup origin branch")
        return branches[0]["CODE"]

    async def book_pickup(self, payload):
        """Verified customer-origin forward booking through the bulk API, one docket only.

        Reverse consignments are disabled on this account. This method does not
        claim collection: use tracking and operational confirmation after acceptance.
        """
        data = await self.request("POST", "/softdata", payload={"consignments": [payload]})
        entries = data.get("data")
        if not isinstance(entries, list) or len(entries) != 1:
            raise DtdcError("Inbound booking acknowledgement needs reconciliation", uncertain=True)
        entry = entries[0]
        if entry.get("reference_number") != payload["reference_number"]:
            raise DtdcError("Inbound booking reference needs reconciliation", uncertain=True)
        if entry.get("success") is False:
            raise DtdcError(str(entry.get("message") or entry.get("reason") or "DTDC rejected inbound booking"))
        if entry.get("success") is not True:
            raise DtdcError("Inbound booking acknowledgement needs reconciliation", uncertain=True)
        return entry

    async def track(self, awb):
        return await self.request("GET", "/track", awb=awb)

    async def label(self, awb):
        return await self.request("GET", "/shippinglabel/stream", awb=awb, pdf=True)


dtdc_client = DtdcClient()
