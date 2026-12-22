import { renderArenaHeader } from './components/arenaHeader.js?v=6';
import { renderPerformanceChart } from './components/performanceChart.js?v=6';
import { renderPortfolioSection } from './components/portfolioSection.js?v=6';
import { renderActivityFeed } from './components/activityFeed.js?v=6';
import { renderGuideModal } from './components/guideModal.js?v=6';
import { escapeHtml, formatShortDate, formatUpdatedFriendly } from './format.js?v=6';
import {
  fetchDashboard,
  loadViewerRole,
  saveViewerRole,
} from './store.js?v=6';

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
};

const appEl = document.getElementById('app');
const modalRoot = document.getElementById('modal-root');
const toastRoot = document.getElementById('toast-root');

function showToast(message) {
  const el = document.createElement('div');
  el.className = 'toast';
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

function renderShell() {
  if (!state.dashboard) return;

  if (!state.activePlayerId) {
    state.activePlayerId = resolveDefaultTabPlayer(state.dashboard);
  }

  const meta = state.dashboard.meta || {};
  const myPlayerBadge =
    state.viewerRole === 'sogo' || state.viewerRole === 'rico' ? state.viewerRole : null;

  appEl.innerHTML = `
    <div id="arena-root"></div>
    <div id="chart-root"></div>
    <div id="portfolio-root"></div>
    <div id="feed-root"></div>
    <footer class="app-footer" id="app-footer">
      Sogo vs Rico ・ ${meta.asOfDate ? `${escapeHtml(formatShortDate(meta.asOfDate))}終値時点` : '待機中'}（更新 ${escapeHtml(formatUpdatedFriendly(meta.updatedAt))}）
    </footer>
  `;

  renderArenaHeader(document.getElementById('arena-root'), state.dashboard, {
    myPlayerId: myPlayerBadge,
    onSelectPlayer: (pid) => {
      state.activePlayerId = pid;
      renderPortfolioOnly();
      document.getElementById('portfolio-root')?.scrollIntoView({
        behavior: 'smooth',
        block: 'start',
      });
    },
    onOpenGuide: openGuideModal,
    onReload: () => refreshDashboard(true, true),
  });

  renderChartOnly();
  renderPortfolioOnly();
  renderFeedOnly();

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

function openGuideModal() {
  if (!state.dashboard) return;
  state.isGuideOpen = true;
  renderGuideModal(modalRoot, {
    data: state.dashboard,
    viewerRole: state.viewerRole,
    showDebugInfo: state.showDebugInfo,
    onChangeRole: (role) => {
      state.viewerRole = role;
      saveViewerRole(role);
      if (role === 'sogo' || role === 'rico') {
        state.activePlayerId = role;
      }
      renderShell();
      openGuideModal();
    },
    onClose: closeModal,
  });
}

function closeModal() {
  state.isGuideOpen = false;
  modalRoot.innerHTML = '';
}

async function refreshDashboard(force = false, showSuccessToast = false) {
  const now = Date.now();
  if (!force && now - state.lastRefreshMs < 15000) return;
  state.lastRefreshMs = now;

  const refreshBtn = document.getElementById('btn-refresh-top');
  if (showSuccessToast && refreshBtn) {
    refreshBtn.classList.add('is-spinning');
  }

  try {
    state.dashboard = await fetchDashboard();
    renderShell();
    if (state.isGuideOpen) {
      openGuideModal();
    }
    if (showSuccessToast && !state.dashboard?.meta?.isOfflineCache) {
      showToast('最新データに更新しました');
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
      showToast('更新データを取得できませんでした');
    }
  } finally {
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

document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible') {
    refreshDashboard(false);
  }
});

window.addEventListener('pageshow', (e) => {
  if (e.persisted) {
    refreshDashboard(false);
  }
});

window.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && state.isGuideOpen) {
    closeModal();
  }
});

refreshDashboard(true);
