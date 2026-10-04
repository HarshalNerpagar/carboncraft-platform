#!/usr/bin/env python3
"""Read-only schema preflight using the release image and current API settings.

Usage: python3 scripts/check-release-schema.py IMAGE [--container carboncraft_backend]
Run after migrations and before replacing the live API. Exits nonzero on drift.
Does not print credentials, start the application, or write customer data.
"""
import argparse
import json
import os
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image')
    parser.add_argument('--container', default='carboncraft_backend')
    args = parser.parse_args()
    container = json.loads(subprocess.check_output(['docker', 'inspect', args.container], text=True))[0]
    # Docker env-file syntax cannot represent multiline values. Fail explicitly
    # rather than accidentally changing connection settings or exposing them.
    values = container['Config']['Env']
    if any('\n' in value or '\r' in value for value in values):
        raise SystemExit('Container has multiline environment values; use the release deployment environment for preflight.')
    with tempfile.NamedTemporaryFile(mode='w', prefix='carboncraft-schema-', suffix='.env') as env:
        os.chmod(env.name, 0o600)
        env.write('\n'.join(values) + '\n')
        env.flush()
        result = subprocess.run(['docker', 'run', '--rm', '--network', 'container:' + args.container,
            '--env-file', env.name, '--entrypoint', 'python', args.image,
            '-m', 'app.core.schema_compatibility'])
    raise SystemExit(result.returncode)


if __name__ == '__main__':
    main()
