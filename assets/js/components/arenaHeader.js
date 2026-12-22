import {
  escapeHtml,
  formatJpy,
  formatShortDate,
  formatSignedJpy,
  formatSignedPct,
  pnlClass,
} from '../format.js?v=6';
import { renderMascot } from './mascots.js?v=6';

export function renderArenaHeader(
  container,
  data,
  { myPlayerId, onSelectPlayer, onOpenGuide, onReload }
) {
  const { meta, scoreboard, players } = data;
  const sogo = players.sogo;
  const rico = players.rico;
  const leader = players[scoreboard.leaderId];
  const trailer = players[scoreboard.trailerId];
  const warnings = meta.warnings || [];
  const activeCount = meta.activeTradesCount ?? (data.recentTrades || []).length;

  const sogoMood = scoreboard.isTie ? 'tie' : scoreboard.leaderId === 'sogo' ? 'win' : 'chase';
  const ricoMood = scoreboard.isTie ? 'tie' : scoreboard.leaderId === 'rico' ? 'win' : 'chase';

  const healthMessage = meta.isOfflineCache
    ? 'オフラインのため、前回取得したデータを表示しています。'
    : warnings.length > 0
      ? `${warnings[0]}${warnings.length > 1 ? `（ほか${warnings.length - 1}件）` : ''}`
      : '';

  // Single-direction bar from center (50%): scales dynamically with max observed spread
  const diff = sogo.totalEquityJpy - rico.totalEquityJpy;
  const maxSpread = Math.max(
    10000,
    ...(data.history || []).map((pt) => Math.abs(pt.spreadJpy || 0))
  );
  const ratio = Math.min(46, (Math.abs(diff) / maxSpread) * 44);
  const barLeft = diff >= 0 ? 50 - ratio : 50;
  const barWidth = Math.max(diff === 0 ? 0 : 3, ratio);
  const barFillCls = diff >= 0 ? 'tug-bar-fill--sogo' : 'tug-bar-fill--rico';

  const toOvertake = scoreboard.toOvertakeJpy ?? (scoreboard.isTie ? 0 : scoreboard.leadAmountJpy + 1);
  const dm = scoreboard.dailyMover;
  const moverWho = dm ? (dm.playerId === 'sogo' ? 'Sogo' : 'Rico') : '';

  const jpAsOf = meta.priceSources?.jpStockAsOf;
  const usAsOf = meta.priceSources?.usStockAsOf;
  const asOfLabel =
    jpAsOf && usAsOf && jpAsOf !== usAsOf
      ? `日本株${formatShortDate(jpAsOf)}・米株${formatShortDate(usAsOf)}${meta.isFinished ? '確定' : '終値'}`
      : `${formatShortDate(meta.asOfDate)}${meta.isFinished ? '最終確定' : '終値時点'}`;

  container.innerHTML = `
    <header class="top-header">
      <div class="top-header__brand">
        <h1 class="brand-title">Sogo vs Rico</h1>
        <span class="day-pill">Day ${meta.daysElapsed}</span>
        ${
          meta.isFinished
            ? `<span class="day-pill day-pill--remain">決着</span>`
            : meta.daysRemaining != null
              ? `<span class="day-pill day-pill--remain">残り${meta.daysRemaining}日</span>`
              : ''
        }
      </div>
      <div class="top-header__actions">
        <button type="button" class="btn-help btn-refresh" id="btn-refresh-top" aria-label="最新データに更新" title="最新データに更新">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="M21 12a9 9 0 1 1-2.64-6.36"/>
            <polyline points="21 3 21 9 15 9"/>
          </svg>
        </button>
        <button type="button" class="btn-help" id="btn-open-guide" aria-label="使い方を見る">?</button>
      </div>
    </header>

    ${
      healthMessage
        ? `
      <div class="health-banner" role="status">
        <span>⚠️ ${escapeHtml(healthMessage)}</span>
        <button type="button" class="health-banner__btn" id="btn-health-reload">再読み込み</button>
      </div>
    `
        : ''
    }

    ${
      activeCount === 0
        ? renderDayZeroHero(meta, sogo, rico)
        : `
      <section class="card arena-hero" aria-label="対戦スコアボード">
        <div class="lead-hero ${scoreboard.isTie ? '' : `lead-hero--${scoreboard.leaderId}`}">
          <div class="lead-hero__top">
            <svg width="15" height="15" viewBox="0 0 24 24" fill="#D97706" aria-hidden="true">
              <path d="M5 16L3 5l5.5 5L12 4l3.5 6L21 5l-2 11H5zm14 3c0 .6-.4 1-1 1H6c-.6 0-1-.4-1-1v-1h14v1z"/>
            </svg>
            <span>${
              meta.isFinished
                ? scoreboard.isTie
                  ? '🏆 シーズン決着！引き分け！'
                  : `🏆 シーズン決着！${escapeHtml(leader.name)} の優勝！`
                : scoreboard.isTie
                  ? '現在ぴったり同点！'
                  : `${escapeHtml(leader.name)} がリード中`
            }</span>
          </div>
          <div class="lead-hero__amount">
            ${scoreboard.isTie ? '¥0 差' : `${formatJpy(scoreboard.leadAmountJpy)} 差`}
          </div>
          ${
            scoreboard.dailyHeadline
              ? `<div class="lead-hero__daily">${escapeHtml(scoreboard.dailyHeadline)}</div>`
              : ''
          }
          ${
            dm
              ? `
            <div class="daily-mover-chip">
              <span class="daily-mover-chip__label">今日の主役</span>
              <span class="daily-mover-chip__name">${escapeHtml(moverWho)}の${escapeHtml(dm.name)}</span>
              <span class="daily-mover-chip__val ${pnlClass(dm.dayChangeJpy)}">${formatSignedJpy(dm.dayChangeJpy)}</span>
            </div>
          `
              : ''
          }
          <div class="lead-hero__sub">
            ${
              meta.isFinished
                ? `最終確定 ・ これまで逆転 ${scoreboard.leadChangesCount}回`
                : scoreboard.isTie
                  ? `これまで逆転 ${scoreboard.leadChangesCount}回`
                  : `${escapeHtml(trailer.name)} はあと ${formatJpy(toOvertake)} で逆転 ・ 逆転 ${scoreboard.leadChangesCount}回`
            }
          </div>
          <div class="lead-hero__asof">${escapeHtml(asOfLabel)}</div>
        </div>

        <div class="vs-grid">
          <div class="vs-emblem" aria-hidden="true">VS</div>
          ${renderPlayerArenaCard(sogo, sogoMood, scoreboard.leaderId === 'sogo' && !scoreboard.isTie, myPlayerId === 'sogo')}
          ${renderPlayerArenaCard(rico, ricoMood, scoreboard.leaderId === 'rico' && !scoreboard.isTie, myPlayerId === 'rico')}
        </div>

        <div class="tug-block">
          <div class="tug-track" role="img" aria-label="リード状況バー">
            <div class="tug-bar-fill ${barFillCls}" style="left: ${barLeft.toFixed(1)}%; width: ${barWidth.toFixed(1)}%"></div>
            <div class="tug-center-mark"></div>
          </div>
          <div class="tug-caption">
            <span class="text-sogo">Sogo</span>
            <span>同点</span>
            <span class="text-rico">Rico</span>
          </div>
        </div>
      </section>
    `
    }
  `;

  container.querySelector('#btn-open-guide').addEventListener('click', onOpenGuide);

  const refreshBtn = container.querySelector('#btn-refresh-top');
  if (refreshBtn && onReload) {
    refreshBtn.addEventListener('click', onReload);
  }

  const reloadBtn = container.querySelector('#btn-health-reload');
  if (reloadBtn && onReload) {
    reloadBtn.addEventListener('click', onReload);
  }

  container.querySelectorAll('.arena-card[data-player]').forEach((card) => {
    const activate = () => onSelectPlayer(card.getAttribute('data-player'));
    card.addEventListener('click', activate);
    card.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        activate();
      }
    });
  });
}

function renderDayZeroHero(meta, sogo, rico) {
  return `
    <section class="card day0-hero" aria-label="バトル開幕">
      <div class="day0-mascots">
        ${renderMascot('sogo', { mood: 'tie', size: 46 })}
        <span style="font-weight:800; color:var(--ink-secondary); font-size:13px;">VS</span>
        ${renderMascot('rico', { mood: 'tie', size: 46 })}
      </div>
      <h2 class="day0-title">ふたりの10万円バトル、開幕！</h2>
      <p class="day0-sub">
        お互いに ${formatJpy(meta.initialCapitalJpy)} からのスタート。<br/>
        最初の取引スクショをLINEで送ろう！
      </p>
      <div class="vs-grid" style="text-align:left;">
        <div class="arena-card arena-card--sogo">
          <div class="player-tag">${escapeHtml(sogo.name)}</div>
          <div class="arena-card__equity">${formatJpy(sogo.totalEquityJpy)}</div>
        </div>
        <div class="arena-card arena-card--rico">
          <div class="player-tag">${escapeHtml(rico.name)}</div>
          <div class="arena-card__equity">${formatJpy(rico.totalEquityJpy)}</div>
        </div>
      </div>
    </section>
  `;
}

function renderPlayerArenaCard(player, mood, isLeader, isMe) {
  const retPos = Number(player.totalReturnPct) >= 0;
  const retPillClass = retPos ? 'ret-pill--pos' : 'ret-pill--neg';
  const leaderClass = isLeader ? 'arena-card--leader' : '';

  return `
    <div
      class="arena-card arena-card--${escapeHtml(player.id)} ${leaderClass}"
      data-player="${escapeHtml(player.id)}"
      role="button"
      tabindex="0"
      aria-label="${escapeHtml(player.name)}の持ち株を見る"
    >
      <div class="arena-card__top">
        <span class="player-tag">
          ${renderMascot(player.id, { mood, size: 36 })}
          <span>${escapeHtml(player.name)}</span>
        </span>
        ${isMe ? `<span class="day-pill" style="font-size:9.5px; padding:1px 6px;">あなた</span>` : ''}
      </div>

      <div class="arena-card__equity">${formatJpy(player.totalEquityJpy)}</div>

      <div class="arena-card__meta">
        <span class="ret-pill ${retPillClass}">${formatSignedPct(player.totalReturnPct)}</span>
        <span class="arena-card__day ${pnlClass(player.dayChangeJpy)}">前回比 ${formatSignedJpy(player.dayChangeJpy)}</span>
      </div>
    </div>
  `;
}
