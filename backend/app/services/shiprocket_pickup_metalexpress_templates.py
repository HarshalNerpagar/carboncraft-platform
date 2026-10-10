"""MetalExpress document utility, distinct from CarbonCraft's approved template."""

NAME = 'metalexpress_pickup_scheduled_v2'
LANGUAGE = 'en'
BODY = (
    'Hi {{1}}, collection for your MetalExpress order {{2}} is scheduled for {{3}}.\n\n'
    'Courier: {{4}}\nTracking number: {{5}}\n\n'
    'Your collection label is attached. Pack your card securely and attach this label '
    'before handing the parcel to the courier.\n\n'
    'The parcel will be delivered to our Nashik workshop. '
    'The scheduled date is the courier\u2019s current estimate.'
)


def registration_payload(sample_handle):
    if not isinstance(sample_handle, str) or not sample_handle:
        raise ValueError('A synthetic PDF review sample upload handle is required.')
    return dict(name=NAME, language=LANGUAGE, category='UTILITY', components=[
        dict(type='HEADER', format='DOCUMENT', example={'header_handle': [sample_handle]}),
        dict(type='BODY', text=BODY, example={'body_text': [[
            'Customer', 'ME-EXAMPLE-0001', '11 October 2026', 'DTDC Air', 'EXAMPLE-AWB']]}),
        dict(type='FOOTER', text='MetalExpress card collection')])


def matches(row):
    components = row.get('components') or []
    return (row.get('name') == NAME and row.get('language') == LANGUAGE
        and row.get('status') == 'APPROVED' and row.get('category') == 'UTILITY'
        and next((part.get('format') for part in components if part.get('type') == 'HEADER'), None) == 'DOCUMENT'
        and next((part.get('text') for part in components if part.get('type') == 'BODY'), None) == BODY)


def components(name, order_number, date, courier, awb, media_id, filename):
    return [dict(type='header', parameters=[dict(type='document', document={
        'id': media_id, 'filename': filename})]), dict(type='body', parameters=[
        dict(type='text', text=str(value)) for value in
        [name or 'there', order_number, date, courier, awb]])]


def body(name, order_number, date, courier, awb):
    text = BODY
    for index, value in enumerate([name or 'there', order_number, date, courier, awb], 1):
        text = text.replace('{{' + str(index) + '}}', str(value))
    return text
