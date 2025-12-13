#!/usr/bin/env python3
"""
Test script to send the utility_greeting_message template to a phone number.
"""
import asyncio
import sys
import os

# Add the backend app to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.integrations.whatsapp_client import whatsapp_client


async def send_greeting_template(phone: str, image_path: str):
    """Send the utility_greeting_message template."""
    # Normalize phone number (remove + and spaces)
    phone = phone.replace("+", "").replace(" ", "")

    print(f"Sending utility_greeting_message template to {phone}...")

    # First, upload the image to WhatsApp
    print(f"Uploading image from {image_path}...")

    with open(image_path, "rb") as f:
        image_content = f.read()

    # Determine mime type based on extension
    if image_path.lower().endswith(".png"):
        mime_type = "image/png"
    elif image_path.lower().endswith(".jpg") or image_path.lower().endswith(".jpeg"):
        mime_type = "image/jpeg"
    else:
        mime_type = "image/png"

    media_id = await whatsapp_client.upload_media(
        file_content=image_content,
        mime_type=mime_type,
        filename=os.path.basename(image_path)
    )

    if not media_id:
        print("Failed to upload image!")
        return None

    print(f"Image uploaded successfully. Media ID: {media_id}")

    # Template has an IMAGE header - use the uploaded media ID
    components = [
        {
            "type": "header",
            "parameters": [
                {
                    "type": "image",
                    "image": {
                        "id": media_id
                    }
                }
            ]
        }
    ]

    try:
        result = await whatsapp_client.send_template_message(
            to=phone,
            template_name="utility_greeting_message",
            language_code="en",
            components=components,
        )

        print(f"Success! Message ID: {result.get('messages', [{}])[0].get('id')}")
        print(f"Full response: {result}")
        return result

    except Exception as e:
        print(f"Error sending template: {e}")
        raise


if __name__ == "__main__":
    # Target phone number
    phone_number = "918149804558"  # +91 8149804558

    # Image path - the Meta_image.png uploaded by user
    image_path = "/app/Meta_image.png"

    asyncio.run(send_greeting_template(phone_number, image_path))
