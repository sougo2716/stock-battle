import {
  escapeHtml,
  formatDisplayAsset,
  formatJpy,
  formatNativePrice,
  formatShares,
  formatSignedJpy,
  formatSignedPct,
  pnlClass,
} from '../format.js?v=8';
import { sectionIcon } from './icons.js?v=8';
import { renderMascot } from './mascots.js?v=8';

function resolvePlayerTheme(player) {
  const custom = String(player?.style || '').trim();
  if (custom && custom !== '未設定') {
    return custom;
  }
  const holdings = player?.holdings || [];
  if (holdings.length === 0) {
    return '現金100%・エントリー待ち';
  }
  const hasUsd = holdings.some((h) => h.currency === 'USD' || h.assetType === 'US_STOCK');
  const hasJpy = holdings.some((h) => h.currency === 'JPY' || h.assetType === 'JP_STOCK');
  const allEtf = holdings.every((h) => h.assetType === 'ETF');
  if (allEtf) return 'ETFコツコツ運用';
  if (hasUsd && hasJpy) return '日米ミックス運用';
  if (hasUsd) return '米国株フォーカス';
  return '日本株フォーカス';
}

export function renderPortfolioSection(
  container,
  data,
  state,
  { onSelectPlayer, onToggleHolding }
) {
  const players = data.players;
  const activeId = state.activePlayerId || 'sogo';
  const player = players[activeId];

  const totalEq = Math.max(1, player.totalEquityJpy || 1);
  const investPct = Number(((player.stockValueJpy / totalEq) * 100).toFixed(1));
  const cashPct = Number(Math.max(0, 100 - investPct).toFixed(1));
  const investSegCls = activeId === 'sogo' ? 'alloc-seg--invest-sogo' : 'alloc-seg--invest-rico';

  container.innerHTML = `
    <section class="card" aria-label="持ち株と買った理由">
      <div class="section-head">
        <h2 class="section-title">${sectionIcon('bag')}<span>持ち株 &amp; 買った理由</span></h2>
        <span class="section-sub">タップで詳細</span>
      </div>

      <div class="player-tabs" role="tablist">
        ${['sogo', 'rico']
          .map((pid) => {
            const p = players[pid];
            const isActive = pid === activeId;
            return `
              <button
                type="button"
                role="tab"
                aria-selected="${isActive}"
                class="player-tab ${isActive ? 'is-active' : ''}"
                data-player="${pid}"
              >
                <span class="player-tab__left">
                  ${renderMascot(pid, { mood: 'tie', size: 22 })}
                  <span>${escapeHtml(p.name)}</span>
                </span>
                <span class="player-tab__count">${p.holdings.length}銘柄</span>
              </button>
            `;
          })
          .join('')}
      </div>

      <div class="portfolio-summary-strip">
        <span class="style-pill">テーマ: ${escapeHtml(resolvePlayerTheme(player))}</span>
        <span>通算損益 <strong class="${pnlClass(player.totalPnlJpy)}">${formatSignedJpy(player.totalPnlJpy)}</strong></span>
      </div>

      <div class="alloc-bar" aria-label="投資中と現金の割合">
        <div class="${investSegCls}" style="width: ${investPct}%"></div>
        <div class="alloc-seg--cash" style="width: ${cashPct}%"></div>
      </div>

      <div class="alloc-legend">
        <span class="alloc-legend-item">
          <span class="alloc-swatch ${investSegCls}"></span>
          <span>株に投資中 ${investPct.toFixed(0)}%（${formatJpy(player.stockValueJpy)}）</span>
        </span>
        <span class="alloc-legend-item">
          <span class="alloc-swatch alloc-seg--cash"></span>
          <span>現金 ${cashPct.toFixed(0)}%</span>
        </span>
      </div>

      <div class="holdings-list">
        ${
          player.holdings.length === 0
            ? `<p class="text-muted" style="text-align:center; padding:10px 0;">まだ保有している銘柄がありません。</p>`
            : player.holdings
                .map((h) => renderHoldingCard(h, activeId, state.expandedTickers.has(`${activeId}:${h.ticker}`)))
                .join('')
        }

        <div class="cash-row">
          <div class="cash-row__left">
            <span class="market-badge market-badge--cash">現金</span>
            <div>
              <div class="cash-row__title">使える現金（買付余力）</div>
              <div class="cash-row__sub">
                ${
                  (player.dividendsJpy || 0) > 0
                    ? `これまでの累計配当: ${formatJpy(player.dividendsJpy)}`
                    : '次の株を買うための資金'
                }
              </div>
            </div>
          </div>
          <div class="cash-row__val">
            <div>${formatJpy(player.cashJpy)}</div>
            <div class="cash-row__sub">${Number(player.cashRatioPct).toFixed(1)}%</div>
          </div>
        </div>
      </div>
    </section>
  `;

  container.querySelectorAll('.player-tab[data-player]').forEach((btn) => {
    btn.addEventListener('click', () => onSelectPlayer(btn.getAttribute('data-player')));
  });

  container.querySelectorAll('.holding-card__summary[data-holding-key]').forEach((btn) => {
    btn.addEventListener('click', () => onToggleHolding(btn.getAttribute('data-holding-key')));
  });
}

function renderHoldingCard(h, playerId, isExpanded) {
  const assetInfo = formatDisplayAsset(h.ticker, h.assetType);
  const pnlCls = pnlClass(h.unrealizedPnlJpy);
  const key = `${playerId}:${h.ticker}`;
  const realizedAndDiv = (h.realizedPnlJpy || 0) + (h.dividendsJpy || 0);

  return `
    <article class="holding-card ${isExpanded ? 'is-expanded' : ''}">
      <button type="button" class="holding-card__summary" data-holding-key="${escapeHtml(key)}" aria-expanded="${isExpanded}">
        <div class="holding-card__top">
          <div class="holding-card__identity">
            <div class="holding-card__badges">
              <span class="market-badge ${assetInfo.cls}">${assetInfo.badge}</span>
              <span class="holding-card__ticker">${escapeHtml(assetInfo.code)}</span>
            </div>
            <div class="holding-card__name">${escapeHtml(h.name)}</div>
            <div class="holding-card__shares">
              ${formatShares(h.shares)} ・ いま ${formatNativePrice(h.currentPriceNative, h.currency)}
            </div>
          </div>

          <div class="holding-card__right">
            <div class="holding-card__numbers">
              <div class="holding-card__val">${formatJpy(h.marketValueJpy)}</div>
              <div class="holding-card__pnl ${pnlCls}">
                ${formatSignedJpy(h.unrealizedPnlJpy)} (${formatSignedPct(h.unrealizedPnlPct)})
              </div>
            </div>
            <span class="holding-card__chevron" aria-hidden="true">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">
                <polyline points="6 9 12 15 18 9"/>
              </svg>
            </span>
          </div>
        </div>

        ${
          h.thesis
            ? `<div class="thesis-line thesis-line--${escapeHtml(playerId)}">理由: ${escapeHtml(h.thesis)}</div>`
            : ''
        }
      </button>

      ${
        isExpanded
          ? `
        <div class="holding-card__details">
          <div class="detail-kv">
            <span class="detail-kv__k">買ったときの値段</span>
            <span class="detail-kv__v">${formatNativePrice(h.avgCostNative, h.currency)}</span>
          </div>
          <div class="detail-kv">
            <span class="detail-kv__k">投資した金額</span>
            <span class="detail-kv__v">${formatJpy(h.costBasisJpy)}</span>
          </div>
          <div class="detail-kv">
            <span class="detail-kv__k">持ち株の割合</span>
            <span class="detail-kv__v">${Number(h.weightPct).toFixed(1)}%</span>
          </div>
          <div class="detail-kv">
            <span class="detail-kv__k">前回比の値動き</span>
            <span class="detail-kv__v ${pnlClass(h.dayChangeJpy)}">${formatSignedJpy(h.dayChangeJpy)}</span>
          </div>
          ${
            h.currency === 'USD'
              ? `
            <div class="detail-kv">
              <span class="detail-kv__k">円安・円高の影響</span>
              <span class="detail-kv__v ${pnlClass(h.fxPnlJpy)}">${formatSignedJpy(h.fxPnlJpy)}</span>
            </div>
          `
              : ''
          }
          ${
            realizedAndDiv !== 0
              ? `
            <div class="detail-kv" ${h.currency === 'USD' ? '' : 'style="grid-column: 1 / -1;"'}>
              <span class="detail-kv__k">確定損益・配当</span>
              <span class="detail-kv__v ${pnlClass(realizedAndDiv)}">${formatSignedJpy(realizedAndDiv)}</span>
            </div>
          `
              : ''
          }
        </div>
      `
          : ''
      }
    </article>
  `;
}
