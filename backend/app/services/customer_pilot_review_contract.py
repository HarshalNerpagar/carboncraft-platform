"""Versioned UI/execution contract; separate from model/business authorization."""
import hashlib
import json

VERSION = 3
UPDATE_MESSAGE = 'A dashboard update is available. Reload this page to review the complete task. Your saved request is unchanged.'


def review_token(entry_id, result):
    # Bind approval to the rendered operation and exact preview, not its prose.
    payload = [str(entry_id), result.get('action_request'), result.get('action_preview'), result.get('receipt_evidence')]
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':'), default=str).encode()).hexdigest()


def present(payload, version):
    compatible = version == VERSION
    payload['review_contract'] = {'version': VERSION, 'compatible': compatible}
    for entry in payload['entries']:
        result = entry.get('result') or {}
        if not result.get('action_preview'):
            continue
        if compatible:
            result['review_token'] = review_token(entry['id'], result)
        else:
            # Already-open older bundles otherwise label unknown operations as
            # "Send details form". Remove executable cards, retain saved work.
            entry['result'] = {'answer': UPDATE_MESSAGE, 'draft': '', 'next_actions': []}
            if entry['status'] == 'ready':
                entry['status'] = 'needs_information'
    return payload
