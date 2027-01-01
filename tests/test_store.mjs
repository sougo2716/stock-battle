import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fetchDashboard, loadViewerRole, saveViewerRole } from '../assets/js/store.js';

const fixture = JSON.parse(readFileSync(new URL('../data/dashboard.json', import.meta.url), 'utf8'));

function storage(t) {
  const values = new Map();
  globalThis.window = { localStorage: {
    getItem: key => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
  }};
  const original = globalThis.fetch;
  t.after(() => {
    delete globalThis.window;
    globalThis.fetch = original;
  });
}

test('an incomplete or missing response never replaces the last valid snapshot', async t => {
  storage(t);
  globalThis.fetch = async () => Response.json({});
  await assert.rejects(fetchDashboard(), /Invalid dashboard/);
  globalThis.fetch = async () => Response.json(fixture);
  const live = await fetchDashboard();
  assert.equal(live.meta.isOfflineCache, false);
  for (const response of [Response.json({...fixture, players:{}}), new Response('bad'), new Response('', {status:503})]) {
    globalThis.fetch = async () => response;
    const cached = await fetchDashboard();
    assert.equal(cached.meta.isOfflineCache, true);
    assert.deepEqual(cached.players, live.players);
  }
});

test('a stale service worker response cannot displace a more recent saved dashboard', async t => {
  storage(t);
  globalThis.fetch = async () => Response.json(fixture);
  await fetchDashboard();
  const stale = {...fixture, meta:{...fixture.meta, updatedAt:'2000-01-01T00:00:00Z'}};
  globalThis.fetch = async () => Response.json(stale, {headers:{'X-Stock-Battle-Offline':'1'}});
  const cached = await fetchDashboard();
  assert.equal(cached.meta.isOfflineCache, true);
  assert.equal(cached.meta.updatedAt, fixture.meta.updatedAt);
});

test('role survives read-only storage in the current session', t => {
  storage(t);
  saveViewerRole('sogo');
  window.localStorage.setItem = () => { throw new Error('quota exceeded'); };
  saveViewerRole('rico');
  assert.equal(loadViewerRole(), 'rico');
});
