import { renderArenaHeader } from './components/arenaHeader.js?v=9';
import { renderPerformanceChart } from './components/performanceChart.js?v=9';
import { renderPortfolioSection } from './components/portfolioSection.js?v=9';
import { renderActivityFeed } from './components/activityFeed.js?v=9';
import { renderGuideModal } from './components/guideModal.js?v=9';
import { escapeHtml, formatShortDate, formatUpdatedFriendly, withCurrentCalendar, millisecondsUntilNextJstDay } from './format.js?v=9';
import { CONFIG } from './config.js?v=9';
import {
  fetchDashboard,
  loadViewerRole,
  saveViewerRole,
} from './store.js?v=9';

const params = new URLSearchParams(window.location.search);

const state = {
  dashboard: null,
  viewerRole: loadViewerRole(),
  activePlayerId: null,
  chartRange: 'ALL',
  feedTab: 'trades',
  expandedTickers: new Set(),
  showAllTrades: false,
  isGuideOpen: false,
  showDebugInfo: params.get('debug') === '1',
  footerTapCount: 0,
  lastRefreshMs: 0,
  refreshing: false,
  nextMidnight: 0,
};
let midnightTimer;

const appEl = document.getElementById('app');
const modalRoot = document.getElementById('modal-root');
const toastRoot = document.getElementById('toast-root');

function showToast(message, tone = 'ok') {
  const el = document.createElement('div');
  el.className = tone && tone !== 'ok' ? `toast toast--${tone}` : 'toast';
  el.textContent = message;
  toastRoot.appendChild(el);
  setTimeout(() => el.remove(), 3400);
}

function resolveDefaultTabPlayer(data) {
  if (state.viewerRole === 'sogo' || state.viewerRole === 'rico') {
    return state.viewerRole;
  }
  return data.scoreboard.leaderId || 'sogo';
}

function applyViewerRole(role, save = true) {
  const prevRole = state.viewerRole;
  state.viewerRole = role;
  if (save) saveViewerRole(role);
  state.activePlayerId = null;
  renderShell();
  if (state.isGuideOpen) openGuideModal(true);
  if (save && role !== prevRole) {
    const roleLabel = role === 'sogo' ? 'Sogo' : role === 'rico' ? 'Rico' : '観戦';
    showToast(`${roleLabel}モードに設定しました`);
  }
}

function syncViewerRole() {
  const role = loadViewerRole();
  if (role !== state.viewerRole) applyViewerRole(role, false);
}

function renderShell() {
  if (!state.dashboard) return;

  if (!state.activePlayerId) {
    state.activePlayerId = resolveDefaultTabPlayer(state.dashboard);
  }

  // Rebroadcast the date even if the page stays open offline through midnight.
  const now = Date.now();
  const delay = millisecondsUntilNextJstDay(now);
  state.nextMidnight = now + delay;
  clearTimeout(midnightTimer);
  midnightTimer = setTimeout(renderShell, delay);
  const meta = withCurrentCalendar(state.dashboard.meta, new Date(now));
  const viewData = { ...state.dashboard, meta };
  const activeCount = meta.activeTradesCount ?? (state.dashboard.recentTrades || []).length;
  const hasReports = (state.dashboard.reports || []).length > 0;
  const isDayZeroClean = activeCount === 0 && !hasReports && !meta.isFinished && !meta.isAfterEndPending;

  const myPlayerBadge =
    state.viewerRole === 'sogo' || state.viewerRole === 'rico' ? state.viewerRole : null;

  const updated = escapeHtml(formatUpdatedFriendly(meta.updatedAt));
  const fxDate = meta.priceSources?.fxAsOf;
  const footerStatus = meta.isAfterEndPending
    ? `最終結果を集計中（更新 ${updated}）`
    : activeCount === 0 && !meta.isFinished
    ? `${meta.isPreSeason ? '開幕待機中' : '初取引待ち'}（${fxDate ? '為替 ' + escapeHtml(formatShortDate(fxDate)) + ' ・ ' : ''}更新 ${updated}）`
    : meta.asOfDate
      ? `${escapeHtml(formatShortDate(meta.asOfDate))}${meta.isFinished ? '最終確定' : '終値時点'}（更新 ${updated}）`
      : '待機中';

  appEl.innerHTML = `
    <div id="arena-root"></div>
    ${
      isDayZeroClean
        ? ''
        : `
      <div id="chart-root"></div>
      <div id="portfolio-root"></div>
      <div id="feed-root"></div>
    `
    }
    <footer class="app-footer" id="app-footer">
      Sogo vs Rico ・ ${footerStatus}
    </footer>
  `;

  renderArenaHeader(document.getElementById('arena-root'), viewData, {
    myPlayerId: myPlayerBadge,
    viewerRole: state.viewerRole,
    onSelectPlayer: (pid) => {
      if (isDayZeroClean) {
        applyViewerRole(pid, true);
        return;
      }
      state.activePlayerId = pid;
      renderPortfolioOnly();
      document.getElementById('portfolio-root')?.scrollIntoView({
        behavior: 'smooth',
        block: 'start',
      });
    },
    onQuickRole: (role) => applyViewerRole(role, true),
    onOpenGuide: () => openGuideModal(false),
    onReload: () => refreshDashboard(true, true),
  });

  if (!isDayZeroClean) {
    renderChartOnly();
    renderPortfolioOnly();
    renderFeedOnly();
  }

  document.getElementById('app-footer')?.addEventListener('click', () => {
    state.footerTapCount += 1;
    if (state.footerTapCount >= 5 && !state.showDebugInfo) {
      state.showDebugInfo = true;
      showToast('管理情報を有効化しました（右上の ? から確認できます）');
    }
  });
}

function renderChartOnly() {
  const el = document.getElementById('chart-root');
  if (!el || !state.dashboard) return;
  renderPerformanceChart(el, state.dashboard, state, {
    onChangeRange: (rangeId) => {
      state.chartRange = rangeId;
      renderChartOnly();
    },
    onOpenReports: () => {
      state.feedTab = 'reports';
      renderFeedOnly();
      document.getElementById('feed-root')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    },
  });
}

function renderPortfolioOnly() {
  const el = document.getElementById('portfolio-root');
  if (!el || !state.dashboard) return;
  renderPortfolioSection(el, state.dashboard, state, {
    onSelectPlayer: (pid) => {
      state.activePlayerId = pid;
      renderPortfolioOnly();
    },
    onToggleHolding: (key) => {
      if (state.expandedTickers.has(key)) {
        state.expandedTickers.delete(key);
      } else {
        state.expandedTickers.add(key);
      }
      renderPortfolioOnly();
    },
  });
}

function renderFeedOnly() {
  const el = document.getElementById('feed-root');
  if (!el || !state.dashboard) return;
  renderActivityFeed(el, state.dashboard, state, {
    onChangeTab: (tab) => {
      state.feedTab = tab;
      renderFeedOnly();
    },
    onToggleShowAll: () => {
      state.showAllTrades = !state.showAllTrades;
      renderFeedOnly();
    },
  });
}

function openGuideModal(skipAnimation = false) {
  if (!state.dashboard) return;
  state.isGuideOpen = true;
  document.body.style.overflow = 'hidden';
  renderGuideModal(modalRoot, {
    data: state.dashboard,
    viewerRole: state.viewerRole,
    showDebugInfo: state.showDebugInfo,
    skipAnimation,
    onChangeRole: (role) => applyViewerRole(role),
    onClose: closeModal,
  });
}

function closeModal() {
  state.isGuideOpen = false;
  document.body.style.overflow = '';
  modalRoot.innerHTML = '';
}

async function refreshDashboard(force = false, showSuccessToast = false) {
  const now = Date.now();
  if (state.refreshing || (!force && now - state.lastRefreshMs < 15000)) return;
  state.refreshing = true;
  state.lastRefreshMs = now;

  const refreshBtn = document.getElementById('btn-refresh-top');
  if (showSuccessToast && refreshBtn) {
    refreshBtn.classList.add('is-spinning');
  }

  try {
    state.dashboard = await fetchDashboard();
    renderShell();
    if (state.isGuideOpen) {
      openGuideModal(true);
    }
    if (showSuccessToast) {
      if (state.dashboard?.meta?.isOfflineCache) {
        showToast('最新データを取得できず、保存済みデータを表示しています', 'warn');
      } else {
        showToast('最新データに更新しました', 'ok');
      }
    }
  } catch (err) {
    if (!state.dashboard) {
      appEl.innerHTML = `
        <div class="card" style="text-align:center; padding: 30px 18px;">
          <h2 style="margin:0 0 8px; font-size:16px;">データの読み込みに失敗しました</h2>
          <p class="text-muted" style="margin-bottom:14px;">通信環境をご確認のうえ、再読み込みしてください。</p>
          <button type="button" class="btn-primary" id="btn-retry-boot">再読み込み</button>
        </div>
      `;
      document.getElementById('btn-retry-boot')?.addEventListener('click', () => refreshDashboard(true, false));
    } else if (force) {
      showToast('更新データを取得できませんでした', 'error');
    }
  } finally {
    state.refreshing = false;
    document.getElementById('btn-refresh-top')?.classList.remove('is-spinning');
  }
}

setInterval(() => {
  if (document.visibilityState === 'visible') {
    refreshDashboard(false);
  }
}, 180000);

if ('serviceWorker' in navigator) {
  navigator.serviceWorker.register('./sw.js').catch(() => {});
}

function resumeDashboard() {
  syncViewerRole();
  if (Date.now() >= state.nextMidnight) renderShell();
  refreshDashboard(false);
}

window.addEventListener('storage', (event) => {
  if (event.key === CONFIG.roleKey || event.key === null) syncViewerRole();
});

window.addEventListener('online', () => refreshDashboard(true));

document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible') resumeDashboard();
});

window.addEventListener('pageshow', (e) => {
  if (e.persisted) {
    resumeDashboard();
  }
});

window.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && state.isGuideOpen) {
    closeModal();
  }
});

refreshDashboard(true);
