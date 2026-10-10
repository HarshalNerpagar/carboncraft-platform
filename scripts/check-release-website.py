#!/usr/bin/env python3
"""Gate the actual immutable website image, not its env or source tree.

Starts an isolated, temporary candidate bound only to loopback. Browser blocks
API writes and external analytics. No credentials or customer data are used.
"""
import argparse
import json
from pathlib import Path
import subprocess
import time
import uuid

ROOT = Path(__file__).resolve().parent.parent

def run(args):
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout.strip()

def check_image(image):
    image_id = run(['docker', 'image', 'inspect', '--format', '{{.Id}}', image])
    name = 'cc-website-check-' + uuid.uuid4().hex[:10]
    try:
        run(['docker', 'run', '-d', '--name', name, '--label', 'carboncraft.release-check=true',
             '-p', '127.0.0.1::3000', '-e', 'WEBSITE_API_KEY=release-isolated-advance-quote-key',
             '-e', 'API_BASE_URL=http://127.0.0.1:1/api/v1', '--read-only', '--tmpfs', '/tmp', image_id])
        binding = json.loads(run(['docker', 'inspect', '--format', '{{json .NetworkSettings.Ports}}', name]))
        port = binding['3000/tcp'][0]['HostPort']
        import urllib.request
        for _ in range(30):
            try:
                urllib.request.urlopen('http://127.0.0.1:' + port + '/', timeout=2).close()
                break
            except Exception:
                time.sleep(1)
        else:
            raise RuntimeError('candidate did not become ready')
        result = subprocess.run(['node', str(ROOT/'scripts/website-release/check-tracking.cjs'),
                                 'http://127.0.0.1:' + port], capture_output=True, text=True)
        try:
            evidence = json.loads(result.stdout)
        except ValueError:
            raise RuntimeError('browser checker unavailable or failed') from None
        if result.returncode == 0:
            funnel = subprocess.run(['node', str(ROOT/'scripts/check-website-funnel.cjs'),
                                     '--url', 'http://127.0.0.1:' + port,
                                     '--pixel-id', '957103396186636'], capture_output=True, text=True)
            try:
                evidence['funnel'] = json.loads(funnel.stdout)
            except ValueError:
                raise RuntimeError('funnel checker unavailable or failed') from None
            evidence['passed'] = evidence['passed'] and funnel.returncode == 0
        print(json.dumps({'image': image_id, **evidence}, indent=2))
        return 0 if evidence['passed'] else 1
    finally:
        subprocess.run(['docker', 'rm', '-f', name], capture_output=True)

def check_metalexpress_image(image, baseline_image):
    """Compare ME's own compiled contract; never substitute CarbonCraft IDs."""
    import urllib.request
    names, urls = [], []
    ids = [run(['docker', 'image', 'inspect', '--format', '{{.Id}}', value])
           for value in (baseline_image, image)]
    try:
        for image_id in ids:
            name = 'me-website-check-' + uuid.uuid4().hex[:10]
            names.append(name)
            run(['docker', 'run', '-d', '--name', name, '--label', 'carboncraft.release-check=true',
                 '-p', '127.0.0.1::3000', '-e', 'WEBSITE_API_KEY=isolated-me-release-key',
                 '-e', 'API_BASE_URL=http://127.0.0.1:1/api/v1', '--read-only', '--tmpfs', '/tmp', image_id])
            binding = json.loads(run(['docker', 'inspect', '--format', '{{json .NetworkSettings.Ports}}', name]))
            url = 'http://127.0.0.1:' + binding['3000/tcp'][0]['HostPort']
            urls.append(url)
            for _ in range(30):
                try:
                    urllib.request.urlopen(url + '/', timeout=2).close()
                    break
                except Exception:
                    time.sleep(1)
            else:
                raise RuntimeError('MetalExpress artifact did not become ready')
        result = subprocess.run(['node', str(ROOT/'scripts/website-release/check-metalexpress.cjs'),
                                 '--url', urls[1], '--baseline-url', urls[0]],
                                capture_output=True, text=True)
        evidence = json.loads(result.stdout)
        print(json.dumps({'image': ids[1], 'baseline_image': ids[0], 'profile': 'metalexpress', **evidence}, indent=2))
        return 0 if result.returncode == 0 and evidence['passed'] else 1
    finally:
        for name in names:
            subprocess.run(['docker', 'rm', '-f', name], capture_output=True)

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image')
    parser.add_argument('--profile', choices=['carboncraft', 'metalexpress'], default='carboncraft')
    parser.add_argument('--baseline-image')
    args = parser.parse_args()
    try:
        if args.profile == 'metalexpress':
            if not args.baseline_image:
                parser.error('MetalExpress requires its exact immutable production baseline')
            raise SystemExit(check_metalexpress_image(args.image, args.baseline_image))
        raise SystemExit(check_image(args.image))
    except Exception:
        print(json.dumps({'passed': False, 'error': 'website_release_check_failed; inspect local Docker/browser dependencies'}))
        raise SystemExit(1)
