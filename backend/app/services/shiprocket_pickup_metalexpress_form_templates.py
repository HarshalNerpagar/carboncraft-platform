"""MetalExpress utility invitation, registered only on its routed WhatsApp account."""

NAME = 'metalexpress_pickup_confirm_address_v1'
LANGUAGE = 'en'
BODY = (
    'Hi {{1}}, the collection address for your MetalExpress order {{2}} has been saved.\n\n'
    'Please review and confirm the pickup details using the button below. '
    'This collection will bring your card to our Nashik workshop.\n\n'
    'Once the courier booking is confirmed, we will send your collection label here.'
)
BUTTON_TEXT = 'Confirm pickup address'
BUTTON_URL = 'https://metalexpress.in/pickup/forward/{{1}}'


def registration_payload():
    return {'name': NAME, 'language': LANGUAGE, 'category': 'UTILITY', 'components': [
        {'type': 'BODY', 'text': BODY, 'example': {'body_text': [['Customer', 'ME-EXAMPLE-0001']]}},
        {'type': 'FOOTER', 'text': 'MetalExpress card collection'},
        {'type': 'BUTTONS', 'buttons': [{'type': 'URL', 'text': BUTTON_TEXT, 'url': BUTTON_URL,
            'example': ['https://metalexpress.in/pickup/forward/example-order.example-signature']}]}]}


def matches(row):
    parts = row.get('components') or []
    buttons = next((part.get('buttons') for part in parts if part.get('type') == 'BUTTONS'), None)
    return (row.get('name') == NAME and row.get('language') == LANGUAGE
        and row.get('status') == 'APPROVED' and row.get('category') == 'UTILITY'
        and next((part.get('text') for part in parts if part.get('type') == 'BODY'), None) == BODY
        and isinstance(buttons, list) and len(buttons) == 1
        and buttons[0].get('type') == 'URL' and buttons[0].get('url') == BUTTON_URL
        and buttons[0].get('text') == BUTTON_TEXT)


def body(name, order_number):
    return BODY.replace('{{1}}', name or 'there').replace('{{2}}', order_number)


def text_body(name, order_number):
    return body(name, order_number).replace('using the button below', 'using the secure link below')


def summary(name, order_number, *, mode='template'):
    rendered = text_body(name, order_number) if mode == 'text' else body(name, order_number)
    return rendered + '\n\n[' + BUTTON_TEXT + ']' + ('\n[Template: ' + NAME + ']' if mode == 'template' else '')


def components(name, order_number, token):
    return [{'type': 'body', 'parameters': [{'type': 'text', 'text': name or 'there'},
        {'type': 'text', 'text': order_number}]}, {'type': 'button', 'sub_type': 'url', 'index': '0',
        'parameters': [{'type': 'text', 'text': token}]}]
