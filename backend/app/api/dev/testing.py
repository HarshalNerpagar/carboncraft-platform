"""
CarbonCraft Development Testing Routes

CRITICAL: These routes are ONLY available in development mode.
They are NEVER loaded in production or staging environments.

These endpoints are useful for:
- Testing AI responses without going through WhatsApp
- Simulating webhook events
- Debugging conversation flows
"""

import structlog
from fastapi import APIRouter, HTTPException, status, Query

from app.core.config import settings
from app.services.ai_service import ai_service
from app.integrations.whatsapp_client import WhatsAppClient, WhatsAppAPIError

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/test", tags=["Testing"])


def _verify_development_only():
    """
    Double-check we're in development mode.
    This is a safety check - the router shouldn't even be loaded in production.
    """
    if not settings.is_development:
        logger.critical(
            "SECURITY: Test endpoint accessed in non-development environment",
            environment=settings.environment,
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Not found",
        )


@router.post("/ai-response")
async def test_ai_response(
    phone: str = Query(default="918149804558", description="Phone number to send to"),
    message: str = Query(default="Test message", description="Message to process"),
    send_whatsapp: bool = Query(default=False, description="Whether to actually send via WhatsApp"),
) -> dict:
    """
    Test AI response generation.

    DEVELOPMENT ONLY - This endpoint is not available in production.

    Args:
        phone: Phone number (for WhatsApp if send_whatsapp=True)
        message: Message to process through AI
        send_whatsapp: Whether to actually send the response via WhatsApp

    Returns:
        AI response and optional WhatsApp result
    """
    _verify_development_only()

    logger.info(
        "Test AI response requested",
        phone=phone,
        message=message,
        send_whatsapp=send_whatsapp,
    )

    try:
        # Generate AI response
        ai_response = await ai_service.generate_response(
            user_message=message,
            customer_name="Test User",
        )

        result = {
            "status": "ok",
            "environment": settings.environment,
            "user_message": message,
            "ai_response": ai_response,
        }

        # Optionally send via WhatsApp
        if send_whatsapp:
            whatsapp = WhatsAppClient()
            wa_result = await whatsapp.send_text_message(to=phone, message=ai_response)
            result["whatsapp_result"] = wa_result
            logger.info("Test message sent to WhatsApp", result=wa_result)

        return result

    except WhatsAppAPIError as e:
        logger.error("WhatsApp API Error", error=e.message)
        return {
            "status": "error",
            "error": e.message,
            "details": e.details,
        }
    except Exception as e:
        logger.error("Test endpoint error", error=str(e))
        import traceback
        return {
            "status": "error",
            "error": str(e),
            "traceback": traceback.format_exc(),
        }


@router.post("/simulate-webhook")
async def simulate_webhook(
    phone: str = Query(..., description="Sender phone number"),
    message: str = Query(..., description="Message content"),
) -> dict:
    """
    Simulate a WhatsApp webhook event.

    DEVELOPMENT ONLY - This endpoint is not available in production.

    This allows testing the full message processing pipeline without
    needing to actually receive a WhatsApp message.
    """
    _verify_development_only()

    logger.info(
        "Simulating webhook event",
        phone=phone,
        message=message,
    )

    # Import here to avoid circular imports
    from app.api.webhooks.whatsapp import process_incoming_messages, WhatsAppWebhookPayload

    # Construct a simulated webhook payload
    simulated_payload = {
        "object": "whatsapp_business_account",
        "entry": [{
            "id": "SIMULATED",
            "changes": [{
                "value": {
                    "messaging_product": "whatsapp",
                    "metadata": {
                        "display_phone_number": settings.whatsapp_phone_number_id,
                        "phone_number_id": settings.whatsapp_phone_number_id,
                    },
                    "contacts": [{
                        "profile": {"name": "Test User"},
                        "wa_id": phone.lstrip("+"),
                    }],
                    "messages": [{
                        "from": phone.lstrip("+"),
                        "id": f"simulated_{phone}_{message[:10]}",
                        "timestamp": str(int(__import__("time").time())),
                        "type": "text",
                        "text": {"body": message},
                    }],
                },
                "field": "messages",
            }],
        }],
    }

    try:
        payload = WhatsAppWebhookPayload.model_validate(simulated_payload)
        messages = payload.get_messages()

        if messages:
            await process_incoming_messages(payload, messages)

        return {
            "status": "ok",
            "environment": settings.environment,
            "simulated_phone": phone,
            "simulated_message": message,
            "processed_count": len(messages) if messages else 0,
        }

    except Exception as e:
        logger.error("Simulation error", error=str(e))
        import traceback
        return {
            "status": "error",
            "error": str(e),
            "traceback": traceback.format_exc(),
        }


@router.get("/config")
async def get_dev_config() -> dict:
    """
    Get current configuration (redacted) for debugging.

    DEVELOPMENT ONLY - This endpoint is not available in production.
    """
    _verify_development_only()

    return {
        "status": "ok",
        "environment": settings.environment,
        "config": settings.get_redacted_summary(),
    }
