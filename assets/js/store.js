import { CONFIG } from './config.js?v=8';

const memoryFallback = new Map();
const VALID_ROLES = new Set(['sogo', 'rico', 'guest']);

export function safeGetItem(key) {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return memoryFallback.has(key) ? memoryFallback.get(key) : null;
  }
}

export function safeSetItem(key, value) {
  memoryFallback.set(key, value);
  try {
    window.localStorage.setItem(key, value);
    return true;
  } catch {
    return false;
  }
}

export function loadViewerRole() {
  const role = safeGetItem(CONFIG.roleKey);
  return VALID_ROLES.has(role) ? role : null;
}

export function saveViewerRole(role) {
  if (!VALID_ROLES.has(role)) return;
  safeSetItem(CONFIG.roleKey, role);
}

function loadCachedDashboard() {
  try {
    const raw = safeGetItem(CONFIG.cacheKey);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    return parsed && parsed.players && parsed.scoreboard ? parsed : null;
  } catch {
    return null;
  }
}

function saveCachedDashboard(data) {
  try {
    safeSetItem(CONFIG.cacheKey, JSON.stringify(data));
  } catch {
    // Ignore storage quota errors cleanly
  }
}

export async function fetchDashboard() {
  const sep = CONFIG.dataUrl.includes('?') ? '&' : '?';
  const url = `${CONFIG.dataUrl}${sep}t=${Date.now()}`;

  try {
    const res = await fetch(url, { cache: 'no-store' });
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    const fromSwOffline = res.headers.get('X-Stock-Battle-Offline') === '1';
    const data = await res.json();
    if (!fromSwOffline) {
      saveCachedDashboard(data);
    }
    return {
      ...data,
      meta: {
        ...(data.meta || {}),
        isOfflineCache: fromSwOffline,
      },
    };
  } catch (err) {
    const cached = loadCachedDashboard();
    if (cached) {
      return {
        ...cached,
        meta: {
          ...(cached.meta || {}),
          isOfflineCache: true,
        },
      };
    }
    throw err;
  }
}
