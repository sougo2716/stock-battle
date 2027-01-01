import {
  escapeHtml,
  formatJpy,
  formatShortDate,
  formatSignedJpy,
  formatSignedPct,
  pnlClass,
} from '../format.js?v=9';
import { sectionIcon } from './icons.js?v=9';
import { renderMascot } from './mascots.js?v=9';

export function renderArenaHeader(
  container,
  data,
  { myPlayerId, viewerRole, onSelectPlayer, onQuickRole, onOpenGuide, onReload }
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
    ? 'オフラインまたは更新エラーのため、前回のデータを表示しています。'
    : warnings.length > 0
      ? `${warnings[0]}${warnings.length > 1 ? `（ほか${warnings.length - 1}件）` : ''}`
      : '';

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
  let asOfLabel = `${formatShortDate(meta.asOfDate)}${meta.isFinished ? '最終確定' : '終値'}`;
  if (jpAsOf && usAsOf) {
    asOfLabel =
      jpAsOf !== usAsOf
        ? `日本株${formatShortDate(jpAsOf)}・米株${formatShortDate(usAsOf)}${meta.isFinished ? '確定' : '終値'}`
        : `${formatShortDate(jpAsOf)}${meta.isFinished ? '最終確定' : '終値'}`;
  } else if (jpAsOf) {
    asOfLabel = `${formatShortDate(jpAsOf)}${meta.isFinished ? '最終確定' : '終値'}`;
  } else if (usAsOf) {
    asOfLabel = `米株${formatShortDate(usAsOf)}${meta.isFinished ? '最終確定' : '終値'}`;
  }

  const headerPills = meta.isPreSeason
    ? `
        <span class="day-pill">${escapeHtml(formatShortDate(meta.startDate))} 開幕</span>
        ${
          meta.daysUntilStart > 0
            ? `<span class="day-pill day-pill--remain">あと${meta.daysUntilStart}日</span>`
            : ''
        }
      `
    : `
        <span class="day-pill">Day ${meta.daysElapsed}</span>
        ${
          meta.isFinished
            ? `<span class="day-pill day-pill--remain">決着</span>`
            : meta.isAfterEndPending
              ? `<span class="day-pill">集計中</span>`
              : meta.daysRemaining === 0
              ? `<span class="day-pill day-pill--remain day-pill--final">本日最終日</span>`
              : meta.daysRemaining != null
                ? `<span class="day-pill day-pill--remain">残り${meta.daysRemaining}日</span>`
                : ''
        }
      `;

  const roleOnboardHtml = !viewerRole
    ? `
      <div class="role-onboard" role="region" aria-label="表示プレイヤーの選択">
        <span class="role-onboard__label">あなたの表示を選択</span>
        <div class="role-onboard__actions">
          <button type="button" class="role-onboard__btn role-onboard__btn--sogo" data-quick-role="sogo">
            ${renderMascot('sogo', { mood: 'tie', size: 18 })}
            <span>Sogo</span>
          </button>
          <button type="button" class="role-onboard__btn role-onboard__btn--rico" data-quick-role="rico">
            ${renderMascot('rico', { mood: 'tie', size: 18 })}
            <span>Rico</span>
          </button>
          <button type="button" class="role-onboard__btn" data-quick-role="guest">
            <span>観戦</span>
          </button>
        </div>
      </div>
    `
    : '';

  const heroThemeCls = scoreboard.isTie
    ? 'arena-hero--tie'
    : `arena-hero--${scoreboard.leaderId}`;

  const badgeThemeCls = scoreboard.isTie
    ? ''
    : `lead-badge--${scoreboard.leaderId}`;

  const statusText = meta.isAfterEndPending
    ? '最終結果を集計中'
    : meta.isFinished
    ? scoreboard.isTie
      ? 'シーズン決着・引き分け'
      : `シーズン優勝・${escapeHtml(leader.name)}`
    : scoreboard.isTie
      ? '現在ぴったり同点'
      : `${escapeHtml(leader.name)} リード`;

  const tugCenterText = meta.isAfterEndPending
    ? '確定前のスコア'
    : meta.isFinished
    ? `最終確定 ・ 逆転 ${scoreboard.leadChangesCount}回`
    : scoreboard.isTie
      ? `同点デッドヒート ・ 逆転 ${scoreboard.leadChangesCount}回`
      : `${escapeHtml(trailer.name)} あと ${formatJpy(toOvertake)} で逆転（逆転 ${scoreboard.leadChangesCount}回）`;

  container.innerHTML = `
    <header class="top-header">
      <div class="top-header__brand">
        <h1 class="brand-title">Sogo vs Rico</h1>
        ${headerPills}
      </div>
      <div class="top-header__actions">
        <button type="button" class="btn-help btn-refresh" id="btn-refresh-top" aria-label="最新データに更新" title="最新データに更新">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="M21 12a9 9 0 1 1-2.64-6.36"/>
            <polyline points="21 3 21 9 15 9"/>
          </svg>
        </button>
        <button type="button" class="btn-help" id="btn-open-guide" aria-label="使い方を見る">?</button>
      </div>
    </header>

    ${roleOnboardHtml}

    ${
      healthMessage
        ? `
      <div class="health-banner" role="status">
        <span>${escapeHtml(healthMessage)}</span>
        <button type="button" class="health-banner__btn" id="btn-health-reload">再試行</button>
      </div>
    `
        : ''
    }

    ${
      activeCount === 0 && !meta.isFinished && !meta.isAfterEndPending
        ? renderDayZeroExperience(meta, sogo, rico, myPlayerId)
        : `
      <section class="card arena-hero ${heroThemeCls}" aria-label="対戦スコアボード">
        <div class="lead-hero">
          <div class="lead-hero__bar">
            <span class="lead-badge ${badgeThemeCls}">
              <svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                <path d="M5 16L3 5l5.5 5L12 4l3.5 6L21 5l-2 11H5zm14 3c0 .6-.4 1-1 1H6c-.6 0-1-.4-1-1v-1h14v1z"/>
              </svg>
              <span>${statusText}</span>
            </span>
            <span class="lead-hero__asof">${escapeHtml(asOfLabel)}</span>
          </div>

          <div class="lead-hero__center">
            <div class="lead-hero__amount">
              ${scoreboard.isTie ? '¥0' : formatJpy(scoreboard.leadAmountJpy)}<span class="lead-hero__unit">差</span>
            </div>
            ${
              scoreboard.dailyHeadline && !meta.isAfterEndPending
                ? `<div class="lead-hero__daily">${escapeHtml(scoreboard.dailyHeadline)}</div>`
                : ''
            }
            ${
              dm
                ? `
              <div class="daily-mover-line">
                <span class="daily-mover-line__tag">今日の主役</span>
                <span class="daily-mover-line__name">${escapeHtml(moverWho)}の${escapeHtml(dm.name)}</span>
                <span class="daily-mover-line__val ${pnlClass(dm.dayChangeJpy)}">${formatSignedJpy(dm.dayChangeJpy)}</span>
              </div>
            `
                : ''
            }
          </div>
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
            <span class="tug-caption__center">${tugCenterText}</span>
            <span class="text-rico">Rico</span>
          </div>
        </div>
      </section>
    `
    }
  `;

  container.querySelector('#btn-open-guide')?.addEventListener('click', onOpenGuide);

  container.querySelectorAll('[data-quick-role]').forEach((btn) => {
    btn.addEventListener('click', () => {
      if (onQuickRole) onQuickRole(btn.getAttribute('data-quick-role'));
    });
  });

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

function renderDayZeroExperience(meta, sogo, rico, myPlayerId) {
  const periodRange =
    meta.startDate && meta.endDate
      ? `${escapeHtml(formatShortDate(meta.startDate))}〜${escapeHtml(formatShortDate(meta.endDate))}`
      : escapeHtml(formatShortDate(meta.startDate));

  const kickoffBadge = meta.isPreSeason
    ? meta.daysUntilStart > 0
      ? `開幕まであと${meta.daysUntilStart}日`
      : `${escapeHtml(formatShortDate(meta.startDate))} 開幕`
    : 'シーズン開幕';

  const fxText = meta.usdjpy ? `USD/JPY ¥${Number(meta.usdjpy).toFixed(2)}` : '';

  const titleHtml = meta.isPreSeason
    ? `ふたりの10万円バトル、<span class="u-nowrap">${escapeHtml(formatShortDate(meta.startDate))} 開幕</span>`
    : `ふたりの10万円バトル、<span class="u-nowrap">スタート</span>`;

  const subHtml = meta.isPreSeason
    ? `期間 <span class="u-nowrap">${periodRange}</span> ・ 元手 <span class="u-nowrap">${formatJpy(meta.initialCapitalJpy)}</span>`
    : `元手 <span class="u-nowrap">${formatJpy(meta.initialCapitalJpy)}</span> ・ 期間 <span class="u-nowrap">${periodRange}</span>`;

  const renderStartCard = (p) => {
    const isMe = myPlayerId === p.id;
    const isHighlighted = isMe;
    return `
      <div
        class="arena-card arena-card--${escapeHtml(p.id)} ${isHighlighted ? 'arena-card--leader' : ''}"
        data-player="${escapeHtml(p.id)}"
        role="button"
        tabindex="0"
        aria-label="${escapeHtml(p.name)}を選択、総資産 ${formatJpy(p.totalEquityJpy)}"
        aria-pressed="${isMe}"
      >
        <div class="arena-card__top">
          <span class="player-tag">
            ${renderMascot(p.id, { mood: 'tie', size: 32 })}
            <span>${escapeHtml(p.name)}</span>
          </span>
          ${isMe ? `<span class="day-pill me-pill">あなた</span>` : ''}
        </div>
        <div class="arena-card__equity">${formatJpy(p.totalEquityJpy)}</div>
        <div class="arena-card__meta">
          <span class="arena-card__day text-muted">買付余力 100%</span>
        </div>
      </div>
    `;
  };

  return `
    <section class="card day0-hero" aria-label="バトル開幕">
      <div class="day0-hero__top">
        <span class="day0-kickoff-badge">${kickoffBadge}</span>
        ${fxText ? `<span class="day0-fx-pill">${escapeHtml(fxText)}</span>` : ''}
      </div>

      <div class="day0-center">
        <div class="day0-mascots">
          ${renderMascot('sogo', { mood: 'tie', size: 46 })}
          <span class="day0-vs-dot">VS</span>
          ${renderMascot('rico', { mood: 'tie', size: 46 })}
        </div>
        <h2 class="day0-title">${titleHtml}</h2>
        <p class="day0-sub">${subHtml}</p>
      </div>

      <div class="vs-grid">
        <div class="vs-emblem" aria-hidden="true">VS</div>
        ${renderStartCard(sogo)}
        ${renderStartCard(rico)}
      </div>
    </section>

    <section class="card" aria-label="スタートガイド">
      <div class="section-head">
        <h2 class="section-title">${sectionIcon('bag')}<span>スタートガイド</span></h2>
        <span class="section-sub">${meta.endDate ? `${escapeHtml(formatShortDate(meta.endDate))} 決着` : 'ルール'}</span>
      </div>
      <div class="day0-guide-list">
        <div class="day0-guide-item">
          <span class="day0-guide-item__num">1</span>
          <div>
            <div class="day0-guide-item__title">ホーム画面に追加してワンタップ起動</div>
            <div class="day0-guide-item__desc">iPhoneはSafariの共有ボタン、AndroidはChromeのメニューから「ホーム画面に追加」しておくとすぐ開けます。</div>
          </div>
        </div>
        <div class="day0-guide-item">
          <span class="day0-guide-item__num">2</span>
          <div>
            <div class="day0-guide-item__title">取引したら約定スクショをLINEするだけ</div>
            <div class="day0-guide-item__desc">銘柄・株数・約定価格が分かる画像と一言メモをSogoへ。口座番号や氏名は隠してください。Sogoが登録すると反映されます。</div>
          </div>
        </div>
        <div class="day0-guide-item">
          <span class="day0-guide-item__num">3</span>
          <div>
            <div class="day0-guide-item__title">最初の取引が入るとグラフ＆持ち株が解禁</div>
            <div class="day0-guide-item__desc">平日の朝・昼・WBS前後に株価と為替を自動更新。${escapeHtml(formatShortDate(meta.endDate || '2027-03-31'))}時点の総資産（評価額＋現金）で勝敗が決まります。</div>
          </div>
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
      aria-label="${escapeHtml(player.name)}の持ち株を見る、総資産 ${formatJpy(player.totalEquityJpy)}、損益率 ${formatSignedPct(player.totalReturnPct)}"
    >
      <div class="arena-card__top">
        <span class="player-tag">
          ${renderMascot(player.id, { mood, size: 36 })}
          <span>${escapeHtml(player.name)}</span>
        </span>
        ${isMe ? `<span class="day-pill me-pill">あなた</span>` : ''}
      </div>

      <div class="arena-card__equity">${formatJpy(player.totalEquityJpy)}</div>

      <div class="arena-card__meta">
        <span class="ret-pill ${retPillClass}">${formatSignedPct(player.totalReturnPct)}</span>
        <span class="arena-card__day ${pnlClass(player.dayChangeJpy)}">前日 ${formatSignedJpy(player.dayChangeJpy)}</span>
      </div>
    </div>
  `;
}
