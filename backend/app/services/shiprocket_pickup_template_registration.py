"""Explicit utility-template registration using only a synthetic review PDF.

No courier bookings or WhatsApp messages. Mutations run only via submit(), with
a durable journal before template creation and no retries on an unknown result.
"""
import json
import fcntl
import os
from pathlib import Path
import re
import urllib.error
import urllib.parse
import urllib.request

from app.services import shiprocket_pickup_templates as template

BASE = 'https://graph.facebook.com/v21.0/'


def synthetic_pdf():
    """Deterministic fictitious sample; cannot accept a customer's PDF path."""
    lines = ['CARBONCRAFT COLLECTION LABEL', 'SYNTHETIC TEMPLATE REVIEW SAMPLE ONLY',
        'NOT A REAL BOOKING - DO NOT SHIP', 'Order: CC-EXAMPLE-0001',
        'Tracking: EXAMPLE-AWB', 'Courier: Example Air', 'Collection: 8 October 2026',
        'From: Synthetic customer, 1 Example Street', 'City: Example City, PIN 100000',
        'To: CarbonCraft workshop, Nashik', 'No real customer data or usable barcode.']
    content = ('BT /F1 12 Tf 40 760 Td ' + ' '.join(
        ('0 -22 Td ' if index else '') + '(' + value + ') Tj'
        for index, value in enumerate(lines)) + ' ET').encode()
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
        ('<< /Length ' + str(len(content)) + ' >>\nstream\n').encode() + content + b'\nendstream']
    pdf, offsets = bytearray(b'%PDF-1.4\n'), [0]
    for index, value in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf.extend(str(index).encode() + b' 0 obj\n' + value + b'\nendobj\n')
    start = len(pdf)
    pdf.extend(('xref\n0 ' + str(len(offsets)) + '\n0000000000 65535 f \n').encode())
    for offset in offsets[1:]:
        pdf.extend(f'{offset:010d} 00000 n \n'.encode())
    pdf.extend(('trailer\n<< /Size ' + str(len(offsets))
        + ' /Root 1 0 R >>\nstartxref\n' + str(start) + '\n%%EOF\n').encode())
    return bytes(pdf)


class RegistrationError(Exception):
    pass


class Graph:
    def __init__(self, token):
        self.token = token

    def call(self, method, path, *, params=None, payload=None, content=None, headers=None):
        if path.startswith(('http:', 'https:', '/')):
            raise RegistrationError('Invalid provider path')
        url = BASE + path
        if params:
            url += ('&' if '?' in url else '?') + urllib.parse.urlencode(params)
        request_headers = {'Authorization': 'Bearer ' + self.token, **(headers or {})}
        data = content
        if payload is not None:
            data = json.dumps(payload).encode()
            request_headers['Content-Type'] = 'application/json'
        request = urllib.request.Request(url, method=method, headers=request_headers, data=data)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.status, json.loads(response.read(2_000_000))
        except urllib.error.HTTPError as error:
            try:
                result = json.loads(error.read(2_000_000))
            except ValueError:
                result = {}
            return error.code, result
        except Exception:
            # Never return an exception containing a URL/token/upload signature.
            raise RegistrationError('Provider transport outcome is unknown') from None


def checked(response):
    status, value = response
    if not 200 <= status < 300 or value.get('error'):
        code = (value.get('error') or {}).get('code')
        raise RegistrationError('Provider rejected request: HTTP ' + str(status) + ', code ' + str(code))
    return value


def inspect(graph):
    data = checked(graph.call('GET', 'debug_token', params={'input_token': graph.token})).get('data') or {}
    if not data.get('is_valid') or not re.fullmatch(r'[0-9]+', str(data.get('app_id', ''))):
        raise RegistrationError('Valid app-bound token is required')
    if 'whatsapp_business_management' not in (data.get('scopes') or []):
        raise RegistrationError('whatsapp_business_management permission is required')
    return {'app_id': str(data['app_id']), 'valid': True, 'scopes': data.get('scopes') or []}


def exact_schema(row):
    return template.matches({**row, 'status': 'APPROVED'})


def existing(graph, waba_id):
    data = checked(graph.call('GET', waba_id + '/message_templates', params={
        'name': template.NAME, 'fields': 'id,name,status,category,language,components', 'limit': 100}))
    rows = [row for row in data.get('data', []) if row.get('name') == template.NAME and row.get('language') == template.LANGUAGE]
    if not rows:
        return None
    if len(rows) != 1 or not exact_schema(rows[0]):
        raise RegistrationError('Existing template differs from the reviewed schema; do not edit it automatically')
    return {key: rows[0].get(key) for key in ['id', 'name', 'status', 'category', 'language']}


def journal(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name('.' + path.name + '.tmp')
    descriptor = os.open(temp, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
    with os.fdopen(descriptor, 'w') as handle:
        json.dump(value, handle)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)
    os.chmod(path, 0o600)
    parent = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(parent)
    finally:
        os.close(parent)


def submit(graph, waba_id, state_path):
    path = Path(state_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = path.with_name(path.name + '.lock')
    descriptor = os.open(lock, os.O_CREAT | os.O_RDWR, 0o600)
    with os.fdopen(descriptor, 'w') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        return _submit(graph, waba_id, path)


def _submit(graph, waba_id, state_path):
    if not re.fullmatch(r'[0-9]+', str(waba_id)):
        raise RegistrationError('A numeric WhatsApp business account is required')
    state_path = Path(state_path)
    found = existing(graph, str(waba_id))
    if found:
        journal(state_path, {'state': 'registered', 'template': found})
        return {'state': 'registered', 'template': found}
    prior = json.loads(state_path.read_text()) if state_path.exists() else {}
    if prior.get('state') in {'creating', 'unknown', 'registered'}:
        raise RegistrationError('Previous creation needs read-only reconciliation; never blindly resubmit')
    identity = inspect(graph)
    pdf = synthetic_pdf()
    created = checked(graph.call('POST', identity['app_id'] + '/uploads', params={
        'file_name': 'CarbonCraft-synthetic-collection-label.pdf', 'file_length': len(pdf), 'file_type': 'application/pdf'}))
    session_id = created.get('id', '')
    if not isinstance(session_id, str) or not re.fullmatch(r'upload:[A-Za-z0-9_-]+(?:\?sig=[A-Za-z0-9_%=+.-]+)?', session_id):
        raise RegistrationError('Provider upload session identity is invalid')
    handle = checked(graph.call('POST', session_id, content=pdf, headers={
        'Authorization': 'OAuth ' + graph.token, 'file_offset': '0', 'Content-Type': 'application/pdf'})).get('h')
    if not isinstance(handle, str) or not handle:
        raise RegistrationError('Provider did not return a template sample handle')
    # Commit before the only externally visible template-registration mutation.
    journal(state_path, {'state': 'creating', 'name': template.NAME, 'language': template.LANGUAGE,
        'app_id': identity['app_id'], 'waba_id': str(waba_id)})
    try:
        response = graph.call('POST', str(waba_id) + '/message_templates',
            payload=template.registration_payload(handle))
        status, value = response
        if status >= 500:
            raise RegistrationError('Provider creation outcome is unknown')
        value = checked(response)
        if not value.get('id'):
            raise RegistrationError('Provider creation result lacks a template identity')
    except RegistrationError as error:
        # Even an explicit rejection stays reviewable; this helper never loops.
        journal(state_path, {'state': 'unknown' if 'unknown' in str(error) else 'rejected',
            'name': template.NAME, 'language': template.LANGUAGE})
        raise
    result = {'id': value['id'], 'name': template.NAME, 'language': template.LANGUAGE,
        'status': value.get('status', 'PENDING'), 'category': value.get('category', 'UTILITY')}
    journal(state_path, {'state': 'registered', 'template': result})
    return {'state': 'registered', 'template': result}
