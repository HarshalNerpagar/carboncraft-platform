const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');

// Execute the real shell control flow in a private project fixture. Docker,
// browser probes and sleep are replaced; no production release/lock is touched.
const wrapper = path.resolve(__dirname, '../../deploy-website-next.sh');
const dispatcher = `#!/usr/bin/python3
import json,os,pathlib,sys
p=pathlib.Path(os.environ['RELEASE_TEST_STATE']); s=json.loads(p.read_text())
name=pathlib.Path(sys.argv[0]).name; a=sys.argv[1:]; mode=os.environ['RELEASE_TEST_MODE']
def save():p.write_text(json.dumps(s))
def emit(value):print(value if isinstance(value,str) else json.dumps(value))
def compose_config():
 files=[a[i+1] for i,v in enumerate(a[:-1]) if v=='-f']
 return json.loads(pathlib.Path(files[0]).read_text()) if files else None
if name=='python3':
 if a and a[0]=='scripts/check-release-website.py':
  s['candidate_probes']+=1;save();emit({'passed':mode!='candidate_rejected'});sys.exit(1 if mode=='candidate_rejected' else 0)
 os.execv('/usr/bin/python3',['/usr/bin/python3']+a)
if name=='node':
 s['live_probes']+=1;s['live_probe_paths'].append(a[0]);save()
 failed=mode=='live_rejected' or (mode=='funnel_rejected' and a[0]=='scripts/check-website-funnel.cjs')
 emit({'passed':not failed});sys.exit(1 if failed else 0)
if name=='sleep':sys.exit(0)
assert name=='docker',name
if a[:2]==['compose','config']:
 emit({'name':'carboncraft','services':{'website-next':{'build':{'context':'./new-website','args':{'NEXT_PUBLIC_META_PIXEL_ID':'957103396186636'}},'environment':{'NODE_ENV':'production','UAE_CHECKOUT_ENABLED':'true','WEBSITE_API_KEY':'host-drift-test-value'}}}})
elif a and a[0]=='compose' and 'build' in a:
 s['build_config']=compose_config();s['tag']='sha256:new';save()
elif a and a[0]=='compose' and 'ps' in a:emit('fixture-container')
elif a and a[0]=='compose' and 'up' in a:
 assert '--no-deps' in a and '--no-build' in a
 files=[a[i+1] for i,v in enumerate(a[:-1]) if v=='-f']
 config=json.loads(pathlib.Path(files[0]).read_text()); override=json.loads(pathlib.Path(files[-1]).read_text())
 target=override['services']['website-next']['image']
 s['cutovers'].append({'image':target,'environment':config['services']['website-next']['environment']})
 s['current']='sha256:unexpected' if mode=='wrong_image' and target=='sha256:new' else target;save()
elif a[:2]==['image','inspect']:emit(s['tag'])
elif a and a[0]=='inspect':
 fmt=a[a.index('--format')+1]
 if fmt=='{{.Image}}':emit(s['current'])
 elif fmt=='{{json .Config.Env}}':emit(['NODE_ENV=production','UAE_CHECKOUT_ENABLED=false','WEBSITE_API_KEY=deployed-test-value'])
 elif '.State.Health' in fmt:emit('healthy')
 else:raise AssertionError('unexpected inspect format')
elif a and a[0]=='tag':s['tag']=a[1];s['tag_restores']+=1;save()
else:raise AssertionError('unexpected mocked docker invocation: '+repr(a))
`;

function run(mode) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'cc-release-wrapper-test-'));
  try {
    const scripts = path.join(root, 'scripts'), bin = path.join(root, 'bin');
    fs.mkdirSync(scripts); fs.mkdirSync(bin);
    const source = fs.readFileSync(wrapper, 'utf8');
    assert.ok(source.includes('/run/carboncraft-mira-release.lock'), 'production shared lock remains present');
    fs.writeFileSync(path.join(scripts, 'deploy-website-next.sh'), source.replace('/run/carboncraft-mira-release.lock', path.join(root, 'release.lock')));
    const mock = path.join(bin, 'dispatcher'); fs.writeFileSync(mock, dispatcher, { mode: 0o755 });
    for (const name of ['docker', 'python3', 'node', 'sleep']) fs.symlinkSync(mock, path.join(bin, name));
    const statePath = path.join(root, 'state.json');
    fs.writeFileSync(statePath, JSON.stringify({ current:'sha256:old', tag:'sha256:old', candidate_probes:0, live_probes:0, live_probe_paths:[], cutovers:[], tag_restores:0 }));
    const result = spawnSync('bash', [path.join(scripts, 'deploy-website-next.sh')], {
      encoding:'utf8', timeout:15000,
      env:{ ...process.env, PATH:bin+path.delimiter+process.env.PATH, RELEASE_TEST_STATE:statePath, RELEASE_TEST_MODE:mode },
    });
    assert.ifError(result.error);
    const state = JSON.parse(fs.readFileSync(statePath, 'utf8'));
    const receiptsRoot = path.join(root, 'output/website-releases');
    const receipts = fs.existsSync(receiptsRoot) ? fs.readdirSync(receiptsRoot).map(dir => {
      const file = path.join(receiptsRoot, dir, 'result.json');
      return fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, 'utf8')) : null;
    }).filter(Boolean) : [];
    return { status:result.status, stderr:result.stderr, state, receipts };
  } finally { fs.rmSync(root, { recursive:true, force:true }); }
}

function assertRuntimePreserved(state) {
  const expected = { NODE_ENV:'production', UAE_CHECKOUT_ENABLED:'false', WEBSITE_API_KEY:'deployed-test-value' };
  assert.deepEqual(state.build_config.services['website-next'].environment, expected);
  assert.equal(state.build_config.services['website-next'].build.args.NEXT_PUBLIC_META_PIXEL_ID, '957103396186636');
  for (const step of state.cutovers) assert.deepEqual(step.environment, expected);
}

test('candidate rejection restores mutable tag without touching current website', () => {
  const r = run('candidate_rejected');
  assert.equal(r.status, 1, r.stderr); assert.equal(r.state.current, 'sha256:old');
  assert.equal(r.state.tag, 'sha256:old'); assert.equal(r.state.tag_restores, 1);
  assert.deepEqual(r.state.cutovers, []); assert.equal(r.state.live_probes, 0);
  assert.equal(r.receipts[0].status, 'blocked_before_cutover'); assertRuntimePreserved(r.state);
});

test('failed public probe restores old image, runtime settings and mutable tag', () => {
  const r = run('live_rejected');
  assert.equal(r.status, 1, r.stderr);
  assert.deepEqual(r.state.cutovers.map(v => v.image), ['sha256:new', 'sha256:old']);
  assert.equal(r.state.current, 'sha256:old'); assert.equal(r.state.tag, 'sha256:old');
  assert.equal(r.state.live_probes, 1); assert.equal(r.receipts[0].status, 'rolled_back');
  assertRuntimePreserved(r.state);
});

test('healthy container with wrong immutable image cannot pass release', () => {
  const r = run('wrong_image');
  assert.equal(r.status, 1, r.stderr);
  assert.deepEqual(r.state.cutovers.map(v => v.image), ['sha256:new', 'sha256:old']);
  assert.equal(r.state.current, 'sha256:old'); assert.equal(r.state.tag, 'sha256:old');
  assert.equal(r.state.live_probes, 0); assert.equal(r.receipts[0].status, 'rolled_back');
});

test('successful release keeps verified immutable image and records runtime-preserving cutover', () => {
  const r = run('success');
  assert.equal(r.status, 0, r.stderr); assert.equal(r.state.current, 'sha256:new');
  assert.equal(r.state.tag, 'sha256:new'); assert.equal(r.state.candidate_probes, 1);
  assert.deepEqual(r.state.live_probe_paths, ['scripts/website-release/check-tracking.cjs', 'scripts/check-website-funnel.cjs']); assert.equal(r.state.cutovers.length, 1);
  assert.equal(r.receipts[0].status, 'verified'); assert.equal(r.receipts[0].image, 'sha256:new');
  assertRuntimePreserved(r.state);
});

test('failed checkout funnel probe also rolls back after initial tracking passes', () => {
  const r = run('funnel_rejected');
  assert.equal(r.status, 1, r.stderr);
  assert.equal(r.state.live_probes, 2);
  assert.deepEqual(r.state.cutovers.map(v => v.image), ['sha256:new', 'sha256:old']);
  assert.equal(r.state.current, 'sha256:old'); assert.equal(r.state.tag, 'sha256:old');
  assert.equal(r.receipts[0].status, 'rolled_back'); assertRuntimePreserved(r.state);
});
