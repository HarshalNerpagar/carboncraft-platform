"""Offline disposable test runner. Candidate code never runs on the VPS host."""
import io
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile
import resource
import re
import time
from uuid import uuid4
from datetime import datetime, timezone


def command(args, *, data=None, timeout=180, check=True):
    def limits():
        resource.setrlimit(resource.RLIMIT_FSIZE, (2_000_000, 2_000_000))
    with tempfile.TemporaryFile() as output:
        r = subprocess.run(args, input=data, stdout=output, stderr=subprocess.STDOUT, timeout=timeout, preexec_fn=limits)
        output.seek(max(0, output.tell()-100000))
        r.stdout = output.read(100000)
    if check and r.returncode:
        error = RuntimeError('sandbox_command_failed')
        error.output = r.stdout.decode('utf-8', 'replace')[-4000:]
        raise error
    return r


def archive(tree, prefix=''):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w') as tar:
        for path in sorted(Path(tree).rglob('*')):
            if path.is_symlink():
                raise ValueError('symlink_in_source')
            if not path.is_file():
                continue
            rel = path.relative_to(tree).as_posix()
            if '__pycache__' in path.parts or rel.startswith('.git/'):
                continue
            content = path.read_bytes()
            info = tarfile.TarInfo(prefix + rel)
            info.size, info.mode, info.uid, info.gid = len(content), 0o444, 1000, 1000
            tar.addfile(info, io.BytesIO(content))
    return buffer.getvalue()


class Sandbox:
    def __init__(self, image):
        self.image = image

    def cleanup(self):
        """Reap only our labelled disposable resources after a supervisor crash."""
        names = command(['docker', 'ps', '-aq', '--filter', 'label=com.carboncraft.mira-engineering=test']).stdout.decode().split()
        for name in names:
            raw = command(['docker', 'inspect', name], check=False)
            if raw.returncode:
                continue
            obj = json.loads(raw.stdout)[0]
            created = datetime.fromisoformat(obj['Created'][:26].replace('Z', '+00:00')).replace(tzinfo=timezone.utc)
            if (datetime.now(timezone.utc)-created).total_seconds() > 900:
                command(['docker', 'rm', '-f', name], check=False)
        networks = command(['docker', 'network', 'ls', '-q', '--filter', 'label=com.carboncraft.mira-engineering=test']).stdout.decode().split()
        for name in networks:
            info = json.loads(command(['docker', 'network', 'inspect', name]).stdout)[0]
            if not info.get('Containers'):
                command(['docker', 'network', 'rm', name], check=False)

    def test(self, source, baseline, tests, *, canonical=False):
        tests = [t.removeprefix('backend/tests/') for t in tests]
        if not tests or len(tests) > 12 or any('/' in t or not t.startswith('test_customer_pilot') or not t.endswith('.py') for t in tests):
            raise ValueError('invalid_test_selection')
        for name in tests:
            if not ((baseline if canonical else source)/'backend/tests'/name).is_file():
                raise ValueError('test_not_found')
        suffix = uuid4().hex[:12]
        network, database, runner = 'mira-eng-net-'+suffix, 'mira-eng-db-'+suffix, 'mira-eng-test-'+suffix
        try:
            command(['docker', 'network', 'create', '--internal', '--label', 'com.carboncraft.mira-engineering=test', network])
            command(['docker', 'run', '-d', '--name', database, '--network', network,
                '--label', 'com.carboncraft.mira-engineering=test',
                '--memory', '768m', '--cpus', '1', '--pids-limit', '128',
                '-e', 'POSTGRES_USER=pilot_test', '-e', 'POSTGRES_PASSWORD=synthetic-only',
                '-e', 'POSTGRES_DB=engineering_customer_pilot_test',
                '--tmpfs', '/var/lib/postgresql/data:rw,size=512m', 'pgvector/pgvector:pg15'])
            for _ in range(25):
                if command(['docker', 'exec', database, 'pg_isready', '-U', 'pilot_test'], check=False).returncode == 0:
                    break
                time.sleep(.4)
            else:
                raise RuntimeError('test_database_unavailable')
            env = {
                'DATABASE_URL': f'postgresql+asyncpg://pilot_test:synthetic-only@{database}:5432/engineering_customer_pilot_test',
                'ENVIRONMENT': 'development', 'SECRET_KEY': 'engineering-disposable-test-key-not-a-real-secret-123456',
                'WHATSAPP_TOKEN': 'synthetic-test-token', 'WHATSAPP_PHONE_NUMBER_ID': 'synthetic-test-phone',
                'WHATSAPP_VERIFY_TOKEN': 'synthetic-test-verify', 'WHATSAPP_BUSINESS_ACCOUNT_ID': 'synthetic-test-account',
                'WHATSAPP_APP_SECRET': 'synthetic-test-app', 'PYTHONDONTWRITEBYTECODE': '1',
                'PYTHONPATH': '/checks:/app:/app/tests' if canonical else '/app:/app/tests',
                'HOME': '/tmp', 'REDIS_URL': 'redis://invalid.test:6379',
            }
            args = ['docker', 'run', '-d', '--name', runner, '--network', network,
                '--label', 'com.carboncraft.mira-engineering=test',
                '--user', '1000:1000', '--read-only', '--no-healthcheck', '--cap-drop', 'ALL',
                '--security-opt', 'no-new-privileges', '--memory', '1536m', '--cpus', '1', '--pids-limit', '128',
                '--tmpfs', '/tmp:rw,noexec,nosuid,size=128m,uid=1000,gid=1000',
                '--tmpfs', '/app:rw,nosuid,size=128m,uid=1000,gid=1000',
                '--mount', 'type=bind,src='+str((baseline/'backend/tests').resolve())+',dst=/checks,readonly',
                '--workdir', '/app', '--entrypoint', 'sleep']
            # A read-only mount prevents candidate code modifying the trusted
            # baseline tests. Outer job directories remain private on the host.
            checks = baseline/'backend/tests'
            for path in [checks, *checks.rglob('*')]:
                if path.is_symlink():
                    raise ValueError('symlink_in_checks')
                path.chmod(0o755 if path.is_dir() else 0o644)
            for key, value in env.items():
                args.extend(['-e', key+'='+value])
            command(args+[self.image, '480'])
            # Docker cp refuses read-only rootfs even for writable tmpfs. Load
            # our own regular-file-only archive as the unprivileged test user.
            extract = "import tarfile,sys; t=tarfile.open(fileobj=sys.stdin.buffer,mode='r|'); t.extractall(sys.argv[1],filter='data')"
            command(['docker', 'exec', '-i', runner, 'python', '-I', '-c', extract, '/app'], data=archive(source/'backend'))
            prefix = '/checks/' if canonical else '/app/tests/'
            # Fixed command, no model-provided shell/flags. Candidate test code
            # can execute only inside this offline, credential-free container.
            result = command(['docker', 'exec', runner, 'python', '-m', 'pytest', '--noconftest',
                '-p', 'no:cacheprovider', '--tb=short', '-q', *[prefix+t for t in tests]], timeout=360, check=False)
            output = result.stdout.decode('utf-8', 'replace')[-20000:]
            counts = re.findall(r'(\d+) passed', output)
            minimum = 50 if canonical and len(tests) >= 4 else 1
            passed = result.returncode == 0 and bool(counts) and int(counts[-1]) >= minimum
            return {'passed': passed, 'tests': tests, 'output': output}
        finally:
            for name in (runner, database):
                command(['docker', 'rm', '-f', name], check=False)
            command(['docker', 'network', 'rm', network], check=False)
