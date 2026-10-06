"""Check the immutable dashboard's API address against deployment configuration.

The unauthenticated endpoint probe verifies routing and cookie-capable CORS.
It does not log in, print credentials, or modify any account.
"""
import argparse
import json
import subprocess
import urllib.error
import urllib.request


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image')
    parser.add_argument('--origin', default='https://dashboard.carboncraft.in')
    args = parser.parse_args()
    config = json.loads(subprocess.check_output(['docker', 'compose', 'config', '--format', 'json']))
    expected = config['services']['dashboard']['build']['args']['VITE_API_URL'].rstrip('/')
    artifact = json.loads(subprocess.check_output(['docker', 'run', '--rm', '--entrypoint', 'cat',
        args.image, '/usr/share/nginx/html/build-config.json']))
    assert artifact['api_url'].rstrip('/') == expected, 'Dashboard build points at a different API than the deployment configuration'
    assert artifact['environment'] == 'production', 'Dashboard build is not production'
    request = urllib.request.Request(expected + '/auth/me', headers={
        'User-Agent': 'Mozilla/5.0', 'Origin': args.origin,
    })
    try:
        response = urllib.request.urlopen(request, timeout=10)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        assert response.code == 401, 'Expected the real unauthenticated authentication endpoint'
        assert json.load(response).get('detail') == 'Not authenticated', 'Authentication endpoint contract differs'
        assert response.headers.get('Access-Control-Allow-Origin') == args.origin, 'Dashboard origin is not allowed by the API'
        assert response.headers.get('Access-Control-Allow-Credentials') == 'true', 'Cookie authentication CORS is not enabled'
    print(json.dumps({'dashboard_api_configuration': 'ok', 'authentication_route': 'ok', 'cookie_cors': 'ok'}))


if __name__ == '__main__':
    main()
