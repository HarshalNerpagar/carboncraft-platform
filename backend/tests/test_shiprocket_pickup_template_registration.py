"""Synthetic sample registration only; no real Meta endpoints."""
import json
from concurrent.futures import ThreadPoolExecutor
import threading

import pytest

from app.services import shiprocket_pickup_templates as template
from app.services.shiprocket_pickup_template_registration import RegistrationError, submit, inspect, synthetic_pdf


class Graph:
    token = 'synthetic-token'
    def __init__(self):
        self.calls, self.template, self.fail = [], None, None
    def call(self, method, path, **kwargs):
        self.calls.append((method, path, kwargs))
        if path == 'debug_token':
            return 200, {'data': {'is_valid': True, 'app_id': '123',
                'scopes': ['whatsapp_business_management']}}
        if method == 'GET':
            return 200, {'data': [self.template] if self.template else []}
        if path == '123/uploads':
            return 200, {'id': 'upload:synthetic-session?sig=synthetic-signature'}
        if path.startswith('upload:'):
            assert kwargs['content'] == synthetic_pdf()
            return 200, {'h': 'synthetic-handle'}
        assert path == '456/message_templates'
        if self.fail == 'timeout':
            raise RegistrationError('Provider transport outcome is unknown')
        if self.fail == '500':
            return 500, {'error': {}}
        if self.fail == '400':
            return 400, {'error': {'code': 100}}
        self.template = {**kwargs['payload'], 'id': '789', 'status': 'PENDING'}
        return 200, {'id': '789', 'status': 'PENDING', 'category': 'UTILITY'}


def test_exact_synthetic_pdf_and_normal_registration(tmp_path):
    graph = Graph()
    result = submit(graph, '456', tmp_path / 'state.json')
    assert result['template']['status'] == 'PENDING'
    assert synthetic_pdf().startswith(b'%PDF-') and b'NOT A REAL BOOKING' in synthetic_pdf()
    assert [call[1] for call in graph.calls] == ['456/message_templates', 'debug_token',
        '123/uploads', 'upload:synthetic-session?sig=synthetic-signature', '456/message_templates']
    assert graph.calls[-1][2]['payload']['components'][0]['example']['header_handle'] == ['synthetic-handle']
    assert (tmp_path / 'state.json').stat().st_mode & 0o777 == 0o600
    submit(graph, '456', tmp_path / 'state.json')
    assert len([call for call in graph.calls if call[0] == 'POST' and call[1] == '456/message_templates']) == 1


@pytest.mark.parametrize('fail', ['timeout', '500'])
def test_unknown_registration_never_retried(tmp_path, fail):
    graph = Graph()
    graph.fail = fail
    with pytest.raises(RegistrationError):
        submit(graph, '456', tmp_path / 'state.json')
    assert json.loads((tmp_path / 'state.json').read_text())['state'] == 'unknown'
    graph.fail = None
    with pytest.raises(RegistrationError):
        submit(graph, '456', tmp_path / 'state.json')
    assert len([call for call in graph.calls if call[0] == 'POST' and call[1] == '456/message_templates']) == 1


def test_concurrent_invocations_register_once(tmp_path):
    graph = Graph()
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: submit(graph, '456', tmp_path / 'state.json'), range(4)))
    assert all(result['state'] == 'registered' for result in results)
    assert len([call for call in graph.calls if call[0] == 'POST' and call[1] == '456/message_templates']) == 1


def test_existing_different_template_is_not_edited(tmp_path):
    graph = Graph()
    graph.template = template.registration_payload('handle') | {'id': '789', 'status': 'APPROVED'}
    graph.template['components'][0]['format'] = 'IMAGE'
    with pytest.raises(RegistrationError):
        submit(graph, '456', tmp_path / 'state.json')
    assert all(call[0] == 'GET' for call in graph.calls)


def test_missing_management_permission_prevents_mutations(tmp_path):
    graph = Graph()
    original = graph.call
    def call(method, path, **kwargs):
        if path == 'debug_token':
            return 200, {'data': {'is_valid': True, 'app_id': '123', 'scopes': []}}
        return original(method, path, **kwargs)
    graph.call = call
    with pytest.raises(RegistrationError):
        submit(graph, '456', tmp_path / 'state.json')
    assert all(call[0] == 'GET' for call in graph.calls)


def test_inflight_journal_recovers_if_template_exists(tmp_path):
    graph = Graph()
    graph.template = template.registration_payload('handle') | {'id': '789', 'status': 'PENDING'}
    (tmp_path / 'state.json').write_text(json.dumps({'state': 'creating'}))
    assert submit(graph, '456', tmp_path / 'state.json')['template']['id'] == '789'
    assert all(call[0] == 'GET' for call in graph.calls)
