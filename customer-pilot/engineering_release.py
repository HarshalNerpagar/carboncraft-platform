"""Publish exact tested backend patches; no model commands execute on the host."""
import fcntl
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import time

from engineering_policy import writable

SERVICES = ('backend', 'queue-worker', 'scheduler')
UNITS = ('carboncraft-pilot.service', 'carboncraft-pilot-design.service')
IDLE_SCRIPT = '''import asyncio
from sqlalchemy import select,func
from app.core.database import async_session_maker
from app.models.customer_pilot import PilotRun, PilotDesignJob
from app.models.customer_pilot_collaboration import PilotStaffEntry
async def main():
 async with async_session_maker() as db:
  counts=[await db.scalar(select(func.count()).select_from(c).where(c.status.in_(['running','sending','executing']))) for c in (PilotRun,PilotDesignJob,PilotStaffEntry)]
  print(sum(counts))
asyncio.run(main())
'''


def run(*args, data=None, timeout=180):
    if args[:2] == ('git', '-C'):
        args = ('git', '-c', 'safe.directory='+str(Path(args[2]).resolve()), *args[1:])
    return subprocess.run(args, input=data, check=True, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, timeout=timeout).stdout.decode().strip()


def release(engine, package):
    directory, repo = engine.directory, engine.repo
    patch = (directory/'change.patch').read_bytes()
    if hashlib.sha256(patch).hexdigest() != package['package_id']:
        raise RuntimeError('release_artifact_changed')
    source, baseline = directory/'source', directory/'baseline'
    if any(not writable(p) for p in package['changed_files']):
        raise RuntimeError('release_scope_invalid')
    lock = open(engine.cfg['release_lock'], 'a')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise RuntimeError('another_release_in_progress') from None
    try:
        if run('git', '-C', str(repo), 'rev-parse', 'HEAD') != package['base_commit']:
            raise RuntimeError('source_changed_since_tests')
        if run('git', '-C', str(repo), 'diff', '--cached', '--name-only'):
            raise RuntimeError('unrelated_staged_changes')
        if run('git', '-C', str(repo), 'status', '--porcelain', '--', *package['changed_files']):
            raise RuntimeError('target_files_have_uncommitted_changes')
        for s in SERVICES:
            if run('docker', 'inspect', '--format', '{{.Image}}', 'carboncraft_'+s.replace('-', '_')) != package['images'][s]:
                raise RuntimeError('production_changed_since_tests')
        # The patch was tested against this baseline. A differently deployed
        # revision must not be silently replaced by a repository snapshot.
        for p in package['changed_files']:
            if not p.startswith('backend/app/'):
                continue
            if (baseline/p).exists():
                actual = subprocess.check_output(['docker', 'exec', 'carboncraft_backend', 'cat', '/app/'+p[len('backend/'):]])
                if actual != (baseline/p).read_bytes():
                    raise RuntimeError('deployed_source_differs_from_baseline')
        context = directory/'release'
        context.mkdir(exist_ok=True)
        for p in package['changed_files']:
            if p.startswith('backend/app/'):
                target = context/p[len('backend/'):]
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source/p, target)
        if not (context/'app').exists():
            raise RuntimeError('no_executable_change')
        rollback_tags = {s: 'carboncraft-before-engineered-'+s+':'+package['package_id'][:16] for s in SERVICES}
        for s in SERVICES:
            run('docker', 'tag', package['images'][s], rollback_tags[s])
        (context/'Dockerfile').write_text('FROM '+rollback_tags['backend']+'\nUSER root\nCOPY --chown=appuser:appuser app/ /app/app/\nUSER appuser\n')
        tag = 'carboncraft-mira-engineered:'+package['package_id'][:16]
        run('docker', 'build', '-t', tag, str(context), timeout=240)
        image = run('docker', 'image', 'inspect', '--format', '{{.Id}}', tag)
        # Host-owned contracts preserve features outside this scoped patch.
        for check in ('check-release-schema.py', 'check-release-checkout.py'):
            run('python3', str(repo/'scripts'/check), image, timeout=180)
        override = directory/'deploy.json'
        rollback = directory/'rollback.json'
        override.write_text(json.dumps({'services': {s: {'image': image} for s in SERVICES}}))
        rollback.write_text(json.dumps({'services': {s: {'image': package['images'][s]} for s in SERVICES}}))
        compose = ['docker', 'compose', '--project-directory', str(repo), '-p', 'carboncraft', '-f', engine.cfg['compose_file']]
        rendered = json.loads(run(*compose, 'config', '--format', 'json'))
        for s in SERVICES:
            expected_env = rendered['services'][s].get('environment', {})
            actual_config = json.loads(run('docker', 'inspect', 'carboncraft_'+s.replace('-', '_')))[0]['Config']
            actual_env = dict(x.split('=', 1) for x in actual_config['Env'])
            if any(str(v) != actual_env.get(k) for k, v in expected_env.items()):
                raise RuntimeError('release_configuration_differs_from_live')
        # No model controls compose, environment, Dockerfile or release commands.
        for _ in range(24):
            active = run('docker', 'exec', '-i', 'carboncraft_backend', 'python', data=IDLE_SCRIPT.encode())
            if active.splitlines()[-1] == '0':
                break
            time.sleep(5)
        else:
            raise RuntimeError('customer_work_still_active')
        engine.progress('deploying', 'Tests and source checks passed. Applying the saved rollback-protected release.')
        journal = {'package_id': package['package_id'], 'old_images': package['images'], 'new_image': image, 'phase': 'prepared'}
        journal_path = directory/'release-journal.json'
        def save(phase):
            journal['phase'] = phase
            journal_path.write_text(json.dumps(journal, indent=2))
        save('prepared')
        # Atomic git-index application refuses unexpected paths or changed source.
        run('git', '-C', str(repo), 'apply', '--check', '--index', str(directory/'change.patch'))
        run('git', '-C', str(repo), 'apply', '--index', str(directory/'change.patch'))
        identity = ['-c', 'user.name=Mira engineering', '-c', 'user.email=mira-engineering@carboncraft.in']
        run('git', '-C', str(repo), *identity, 'commit', '-m', 'Mira engineering: '+package['package_id'][:16])
        commit = run('git', '-C', str(repo), 'rev-parse', 'HEAD')
        journal['commit'] = commit
        save('committed')
        started = False
        try:
            run('systemctl', 'stop', *UNITS)
            if run('docker', 'exec', '-i', 'carboncraft_backend', 'python', data=IDLE_SCRIPT.encode()).splitlines()[-1] != '0':
                raise RuntimeError('customer_work_became_active')
            for s in SERVICES:
                if run('docker', 'inspect', '--format', '{{.Image}}', 'carboncraft_'+s.replace('-', '_')) != package['images'][s]:
                    raise RuntimeError('concurrent_production_release')
            save('deploying')
            started = True
            run(*compose, '-f', str(override), 'up', '-d', '--no-deps', '--no-build', *SERVICES)
            for _ in range(35):
                states = [run('docker', 'inspect', '--format', '{{.State.Health.Status}}', 'carboncraft_'+s.replace('-', '_')) for s in SERVICES]
                if all(s == 'healthy' for s in states):
                    break
                time.sleep(3)
            else:
                raise RuntimeError('release_health_check_failed')
            for p in package['changed_files']:
                if not p.startswith('backend/app/'):
                    continue
                expected = hashlib.sha256((source/p).read_bytes()).hexdigest()
                for s in SERVICES:
                    value = run('docker', 'exec', 'carboncraft_'+s.replace('-', '_'), 'sha256sum', '/app/'+p[len('backend/'):]).split()[0]
                    if value != expected:
                        raise RuntimeError('deployed_hash_mismatch')
            save('deployed')
            return commit
        except BaseException:
            if started:
                run(*compose, '-f', str(rollback), 'up', '-d', '--no-deps', '--no-build', *SERVICES)
                save('rolled_back')
            else:
                save('not_deployed')
            # Revert only our exact commit, and only while its affected paths
            # and index are unchanged. Unrelated work is never reset.
            if (run('git', '-C', str(repo), 'rev-parse', 'HEAD') == commit
                and not run('git', '-C', str(repo), 'diff', '--cached', '--name-only')
                and not run('git', '-C', str(repo), 'status', '--porcelain', '--', *package['changed_files'])):
                run('git', '-C', str(repo), *identity, 'revert', '--no-edit', commit)
                journal['rollback_commit'] = run('git', '-C', str(repo), 'rev-parse', 'HEAD')
                save(journal['phase'])
            raise
        finally:
            run('systemctl', 'start', *UNITS)
    finally:
        lock.close()
