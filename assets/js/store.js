import { CONFIG } from './config.js?v=9';

const memoryFallback = new Map();
const VALID_ROLES = new Set(['sogo', 'rico', 'guest']);

export function safeGetItem(key) {
  if (memoryFallback.has(key)) return memoryFallback.get(key);
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function safeSetItem(key, value) {
  try {
    window.localStorage.setItem(key, value);
    memoryFallback.delete(key);
    return true;
  } catch {
    memoryFallback.set(key, value);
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

function isDashboard(data) {
  const board = data?.scoreboard;
  return typeof data?.meta?.startDate === 'string' &&
    typeof board?.isTie === 'boolean' &&
    (board.isTie || (data.players?.[board.leaderId] && data.players?.[board.trailerId])) &&
    ['sogo', 'rico'].every(id => {
      const player = data.players?.[id];
      return player?.id === id && Number.isFinite(player.totalEquityJpy) && Array.isArray(player.holdings);
    }) &&
    Array.isArray(data.history) && Array.isArray(data.recentTrades);
}

function loadCachedDashboard() {
  try {
    const raw = safeGetItem(CONFIG.cacheKey);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    return isDashboard(parsed) ? parsed : null;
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

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 12000);
  try {
    const res = await fetch(url, { cache: 'no-store', signal: controller.signal });
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    const fromSwOffline = res.headers.get('X-Stock-Battle-Offline') === '1';
    const data = await res.json();
    if (!isDashboard(data)) throw new Error('Invalid dashboard');
    // The app may have received a newer response before the worker took control.
    if (fromSwOffline) {
      const cached = loadCachedDashboard();
      if (cached && Date.parse(cached.meta.updatedAt) > Date.parse(data.meta.updatedAt)) {
        return { ...cached, meta: { ...cached.meta, isOfflineCache: true } };
      }
    }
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
  } finally {
    clearTimeout(timeout);
  }
}
