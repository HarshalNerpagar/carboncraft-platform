#!/usr/bin/env python3
"""Read-only by default. --submit explicitly creates only the reviewed template.

Run inside the backend/candidate container with its normal settings environment.
Mount a private persistent state directory; never use an actual customer PDF.
"""
import argparse
import json
from pathlib import Path

from app.core.config import settings
from app.services.shiprocket_pickup_template_registration import (
    Graph, RegistrationError, existing, inspect, submit, synthetic_pdf,
)
from app.services.shiprocket_pickup_templates import registration_payload


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--state-dir', required=True, type=Path)
    parser.add_argument('--submit', action='store_true')
    args = parser.parse_args()
    args.state_dir.mkdir(parents=True, exist_ok=True)
    args.state_dir.chmod(0o700)
    graph = Graph(settings.whatsapp_token)
    try:
        if args.submit:
            result = submit(graph, settings.whatsapp_business_account_id,
                args.state_dir / 'registration.private.json')
        else:
            identity = inspect(graph)
            found = existing(graph, settings.whatsapp_business_account_id)
            result = {'valid': identity['valid'], 'app_id': identity['app_id'],
                'management_permission': 'whatsapp_business_management' in identity['scopes'],
                'existing_template': found}
        (args.state_dir / 'synthetic-pickup-label.pdf').write_bytes(synthetic_pdf())
        (args.state_dir / 'template-review.json').write_text(json.dumps(
            registration_payload('REPLACE_WITH_SYNTHETIC_PDF_HEADER_HANDLE'), ensure_ascii=False, indent=2) + '\n')
        print(json.dumps(result))
    except RegistrationError as error:
        print(json.dumps({'error': str(error)}))
        return 1
    except Exception:
        print(json.dumps({'error': 'Registration failed; inspect the private journal before any resubmission.'}))
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
