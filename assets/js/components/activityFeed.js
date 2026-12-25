import {
  escapeHtml,
  formatDisplayAsset,
  formatJpy,
  formatNativePrice,
  formatShares,
  formatShortDate,
  formatSideJa,
} from '../format.js?v=8';
import { sectionIcon } from './icons.js?v=8';

const INITIAL_VISIBLE_TRADES = 4;

export function renderActivityFeed(
  container,
  data,
  state,
  { onChangeTab, onToggleShowAll }
) {
  const activeTab = state.feedTab || 'trades';
  const trades = data.recentTrades || [];
  const reports = data.reports || [];

  container.innerHTML = `
    <section class="card" aria-label="売買とAI実況">
      <div class="section-head">
        <h2 class="section-title">${sectionIcon('log')}<span>売買 &amp; AI実況</span></h2>
        <div class="segmented" role="tablist">
          <button type="button" class="segmented__btn ${activeTab === 'trades' ? 'is-active' : ''}" data-feed-tab="trades">
            売買ログ (${trades.length})
          </button>
          <button type="button" class="segmented__btn ${activeTab === 'reports' ? 'is-active' : ''}" data-feed-tab="reports">
            AI実況 (${reports.length})
          </button>
        </div>
      </div>

      ${activeTab === 'trades' ? renderTradesList(trades, state.showAllTrades) : renderReportsList(reports)}
    </section>
  `;

  container.querySelectorAll('[data-feed-tab]').forEach((btn) => {
    btn.addEventListener('click', () => onChangeTab(btn.getAttribute('data-feed-tab')));
  });

  const showMoreBtn = container.querySelector('#btn-toggle-trades');
  if (showMoreBtn && onToggleShowAll) {
    showMoreBtn.addEventListener('click', onToggleShowAll);
  }
}

function sideBadgeClass(side) {
  if (side === 'SELL') return 'side-pill--sell';
  if (side === 'DIVIDEND') return 'side-pill--div';
  if (side === 'SPLIT') return 'side-pill--split';
  return 'side-pill--buy';
}

function renderTradesList(trades, showAll) {
  if (trades.length === 0) {
    return `<p class="text-muted">まだ取引がありません。最初の取引スクショをLINEでSogoに送ろう！</p>`;
  }

  const visibleTrades = showAll ? trades : trades.slice(0, INITIAL_VISIBLE_TRADES);

  return `
    <div class="feed-list">
      ${visibleTrades
        .map((tr) => {
          const isSogo = tr.playerId === 'sogo';
          const side = (tr.side || 'BUY').toUpperCase();
          const assetInfo = formatDisplayAsset(tr.ticker, tr.assetType);
          const fxNum = Number(tr.fxRate);
          const fxNote =
            tr.currency === 'USD' && Number.isFinite(fxNum) && fxNum > 0
              ? ` (1ドル=${fxNum.toFixed(1)}円)`
              : '';
          const feeVal = Math.round(Number(tr.feeJpy || 0));
          const feeNote = feeVal > 0 ? ` ・ 手数料 ${formatJpy(feeVal)}` : '';

          let subText = '';
          if (side === 'DIVIDEND') {
            subText = '配当金を受取（税引後）';
          } else if (side === 'SPLIT') {
            subText = `株式分割（${Number(tr.splitRatio || tr.shares)}倍）`;
          } else {
            subText = `${formatShares(tr.shares)} × ${formatNativePrice(tr.price, tr.currency)}${fxNote}${feeNote}`;
          }

          return `
            <article class="feed-item">
              <div class="feed-item__top">
                <div class="feed-item__badges">
                  <span class="player-pill player-pill--${isSogo ? 'sogo' : 'rico'}">
                    ${isSogo ? 'Sogo' : 'Rico'}
                  </span>
                  <span class="side-pill ${sideBadgeClass(side)}">${formatSideJa(side)}</span>
                </div>
                <span class="feed-item__date">${escapeHtml(formatShortDate(tr.date))}</span>
              </div>

              <div class="feed-item__main">
                <span class="feed-item__title">
                  ${escapeHtml(tr.name)}
                  <span class="holding-card__ticker">${escapeHtml(assetInfo.code)}</span>
                </span>
                <span class="feed-item__amount">${side === 'SPLIT' ? '---' : formatJpy(tr.totalJpy)}</span>
              </div>

              <div class="feed-item__sub">${escapeHtml(subText)}</div>

              ${
                tr.thesis
                  ? `<div class="thesis-line thesis-line--${isSogo ? 'sogo' : 'rico'}">理由: ${escapeHtml(tr.thesis)}</div>`
                  : ''
              }
            </article>
          `;
        })
        .join('')}
    </div>

    ${
      trades.length > INITIAL_VISIBLE_TRADES
        ? `
      <button type="button" class="btn-show-more" id="btn-toggle-trades">
        ${showAll ? '最新4件だけ表示する' : `すべての履歴を見る（全${trades.length}件）`}
      </button>
    `
        : ''
    }
  `;
}

function renderReportsList(reports) {
  if (reports.length === 0) {
    return `<p class="text-muted">週次AI実況レポートは毎週末に届きます。</p>`;
  }

  return `
    <div class="feed-list">
      ${reports
        .map((rep) => {
          const mvpIsSogo = rep.mvpPlayerId === 'sogo';
          const cleanMvp = String(rep.mvpTicker || '').replace(/\.T$/i, '');
          const deltaNum = Number(rep.leadDeltaJpy || 0);
          const spreadLabel =
            deltaNum === 0
              ? '週末 同点'
              : deltaNum > 0
                ? `週末 Sogo ${formatJpy(deltaNum)}差`
                : `週末 Rico ${formatJpy(Math.abs(deltaNum))}差`;
          const hasMvpTicker = cleanMvp && cleanMvp !== '-';
          const mvpHtml = hasMvpTicker
            ? `<span>今週の注目: <strong>${escapeHtml(cleanMvp)}</strong> (${mvpIsSogo ? 'Sogo' : 'Rico'})</span>`
            : `<span>今週の注目: <strong>ポジション調整</strong></span>`;
          return `
            <article class="report-card">
              <div class="report-card__head">
                <span class="report-card__week">${escapeHtml(rep.weekLabel)}</span>
                <span class="report-card__period">${escapeHtml(rep.period)}</span>
              </div>
              <h3 class="report-card__headline">${escapeHtml(rep.headline)}</h3>
              <p class="report-card__body">${escapeHtml(rep.summary)}</p>
              <div class="report-card__mvp">
                ${mvpHtml}
                <span>${escapeHtml(spreadLabel)}</span>
              </div>
            </article>
          `;
        })
        .join('')}
    </div>
  `;
}
