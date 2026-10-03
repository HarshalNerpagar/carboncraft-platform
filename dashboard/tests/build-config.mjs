/** Exercise the actual Vite configuration without writing deployment artifacts. */
import assert from 'node:assert/strict';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { loadConfigFromFile } from 'vite';

const root = fileURLToPath(new URL('../', import.meta.url));
const originalCwd = process.cwd();
const original = { api: process.env.VITE_API_URL, environment: process.env.VITE_ENVIRONMENT };
const fixture = await mkdtemp(join(tmpdir(), 'carboncraft-build-config-'));
const cases = [
  { name: 'missing', value: undefined, fail: true },
  { name: 'blank', value: '  ', fail: true },
  { name: 'relative', value: '/admin', fail: true },
  { name: 'malformed', value: 'not a URL', fail: true },
  { name: 'plain HTTP', value: 'http://api.example.test/admin', fail: true },
  { name: 'non HTTP scheme', value: 'file:///admin', fail: true },
  { name: 'localhost', value: 'https://localhost/admin', fail: true },
  { name: 'loopback IPv4', value: 'https://127.0.0.1/admin', fail: true },
  { name: 'loopback IPv6', value: 'https://[::1]/admin', fail: true },
  { name: 'credentials', value: 'https://user:secret@api.example.test/admin', fail: true },
  { name: 'query', value: 'https://api.example.test/admin?x=1', fail: true },
  { name: 'fragment', value: 'https://api.example.test/admin#x', fail: true },
  { name: 'valid production', value: 'https://api-dashboard.carboncraft.in/admin' },
  { name: 'explicit production with custom mode', value: undefined, mode: 'release', environment: 'production', fail: true },
  { name: 'production mode cannot skip check', value: undefined, environment: 'development', fail: true },
  { name: 'development fixture', value: 'http://127.0.0.1:5197/api/v1/admin', command: 'serve', mode: 'development' },
];
try {
  process.chdir(fixture); // Do not read real developer/release dotenv files.
  for (const test of cases) {
    if (test.value === undefined) delete process.env.VITE_API_URL;
    else process.env.VITE_API_URL = test.value;
    if (test.environment === undefined) delete process.env.VITE_ENVIRONMENT;
    else process.env.VITE_ENVIRONMENT = test.environment;
    const load = () => loadConfigFromFile({ command: test.command || 'build', mode: test.mode || 'production' },
      join(root, 'vite.config.ts'), root, 'silent');
    if (test.fail) await assert.rejects(load, /VITE_API_URL/, test.name);
    else assert((await load())?.config.build.rollupOptions.input.dashboard === 'index.html', test.name);
  }
  // Vite's normal dotenv loading and explicit process-env override both work.
  delete process.env.VITE_API_URL;
  delete process.env.VITE_ENVIRONMENT;
  await writeFile(join(fixture, '.env.production'), 'VITE_API_URL=https://api.example.test/admin\n');
  assert(await loadConfigFromFile({ command: 'build', mode: 'production' }, join(root, 'vite.config.ts'), root, 'silent'));
  process.env.VITE_API_URL = 'http://localhost:8000/admin';
  await assert.rejects(() => loadConfigFromFile({ command: 'build', mode: 'production' },
    join(root, 'vite.config.ts'), root, 'silent'), /VITE_API_URL/);
  console.log(JSON.stringify({ checks: cases.length + 2, passed: true, deployment_artifacts_written: false }));
} finally {
  process.chdir(originalCwd);
  for (const [key, value] of [['VITE_API_URL', original.api], ['VITE_ENVIRONMENT', original.environment]]) {
    if (value === undefined) delete process.env[key]; else process.env[key] = value;
  }
  await rm(fixture, { recursive: true, force: true });
}
