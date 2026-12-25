import {
  escapeHtml,
  formatJpy,
  formatManAxis,
  formatShortDate,
  formatSideJa,
  formatSignedJpy,
  pnlClass,
} from '../format.js?v=8';
import { sectionIcon } from './icons.js?v=8';

const RANGES = [
  { id: '1W', label: '1週間', days: 7 },
  { id: '1M', label: '1ヶ月', days: 30 },
  { id: 'ALL', label: '全期間', days: Infinity },
];

function filterByCalendarDays(history, days) {
  if (!Number.isFinite(days) || history.length <= 1) return history;
  const lastDateStr = history[history.length - 1].date;
  const lastMs = new Date(`${lastDateStr}T00:00:00Z`).getTime();
  const cutoffMs = lastMs - days * 86400 * 1000;
  const filtered = history.filter((pt) => new Date(`${pt.date}T00:00:00Z`).getTime() >= cutoffMs);
  return filtered.length >= 2 ? filtered : history.slice(-2);
}

function isRecentReport(report, asOfDate) {
  if (!report || !report.generatedAt || !asOfDate) return true;
  const repMs = new Date(report.generatedAt.slice(0, 10) + 'T00:00:00Z').getTime();
  const asOfMs = new Date(`${asOfDate}T00:00:00Z`).getTime();
  return Math.abs(asOfMs - repMs) <= 8 * 86400 * 1000;
}

export function renderPerformanceChart(
  container,
  data,
  state,
  { onChangeRange, onOpenReports }
) {
  const fullHistory = data.history || [];
  const activeCount = data.meta?.activeTradesCount ?? (data.recentTrades || []).length;

  // Hide empty flat chart on Day-0 before trades begin
  if (activeCount === 0 || fullHistory.length < 2) {
    container.innerHTML = '';
    return;
  }

  const rangeDef = RANGES.find((r) => r.id === state.chartRange) || RANGES[2];
  const series = filterByCalendarDays(fullHistory, rangeDef.days);
  const baseline = data.meta.initialCapitalJpy || 100000;

  // Tighter viewBox (360px wide) keeps SVG axis labels at true ~11px on 390px screens
  const W = 360;
  const H = 186;
  const PAD = { top: 12, right: 10, bottom: 24, left: 42 };
  const innerW = W - PAD.left - PAD.right;
  const innerH = H - PAD.top - PAD.bottom;

  const values = [baseline];
  for (const pt of series) {
    values.push(pt.sogoEquity, pt.ricoEquity);
  }

  const rawMin = Math.min(...values);
  const rawMax = Math.max(...values);
  const rawSpan = rawMax - rawMin;
  const pad = Math.max(400, rawSpan * 0.14);
  let minV = rawMin - pad;
  let maxV = rawMax + pad;
  // Guarantee >= 4500 JPY total span (1500 JPY = 0.15万 per tick interval) so 0.1万 Y-axis labels never duplicate
  if (maxV - minV < 4500) {
    const mid = (minV + maxV) / 2;
    minV = mid - 2250;
    maxV = mid + 2250;
  }

  const xAt = (idx) =>
    series.length <= 1
      ? PAD.left + innerW / 2
      : PAD.left + (idx / (series.length - 1)) * innerW;

  const yAt = (val) => PAD.top + ((maxV - val) / (maxV - minV)) * innerH;

  const sogoPts = series.map((pt, i) => ({ x: xAt(i), y: yAt(pt.sogoEquity) }));
  const ricoPts = series.map((pt, i) => ({ x: xAt(i), y: yAt(pt.ricoEquity) }));

  const buildPath = (pts) =>
    pts.map((p, i) => `${i === 0 ? 'M' : 'L'}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ');

  const bottomY = PAD.top + innerH;
  const buildAreaPath = (pts) =>
    pts.length === 0
      ? ''
      : `${buildPath(pts)} L${pts[pts.length - 1].x.toFixed(1)},${bottomY.toFixed(1)} L${pts[0].x.toFixed(1)},${bottomY.toFixed(1)} Z`;

  const gridTicks = [0, 1 / 3, 2 / 3, 1].map((t) => {
    const val = minV + (maxV - minV) * (1 - t);
    const y = PAD.top + innerH * t;
    return { y, label: formatManAxis(val) };
  });

  const baseY = yAt(baseline);
  const showBaseline = baseY >= PAD.top && baseY <= bottomY;

  const xIndices =
    series.length >= 3
      ? [0, Math.floor((series.length - 1) / 2), series.length - 1]
      : series.map((_, i) => i);

  const eventCircles = series
    .map((pt, idx) => {
      if (!pt.events || pt.events.length === 0) return '';
      return pt.events
        .map((ev) => {
          const isSogo = ev.playerId === 'sogo';
          const cx = xAt(idx).toFixed(1);
          const cy = (isSogo ? sogoPts[idx].y : ricoPts[idx].y).toFixed(1);
          const col = isSogo ? '#0284C7' : '#DB2777';
          return `<circle cx="${cx}" cy="${cy}" r="3" fill="#FFFFFF" stroke="${col}" stroke-width="1.8" />`;
        })
        .join('');
    })
    .join('');

  const lastIdx = Math.max(0, series.length - 1);
  const latestReport = (data.reports && data.reports[0]) || null;
  const reportLabel = isRecentReport(latestReport, data.meta.asOfDate) ? '今週のAI実況' : '最新のAI実況';

  container.innerHTML = `
    <section class="card" aria-label="バトルの推移">
      <div class="section-head">
        <h2 class="section-title">${sectionIcon('chart')}<span>バトルの推移</span></h2>
        <div class="segmented" role="group" aria-label="表示期間">
          ${RANGES.map(
            (r) =>
              `<button type="button" class="segmented__btn ${
                rangeDef.id === r.id ? 'is-active' : ''
              }" data-range="${r.id}">${r.label}</button>`
          ).join('')}
        </div>
      </div>

      <div class="chart-readout" id="chart-readout"></div>

      <div class="chart-wrap">
        <svg class="chart-svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid meet" aria-label="総資産推移グラフ">
          <defs>
            <linearGradient id="gradSogoPastel" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stop-color="#38BDF8" stop-opacity="0.22" />
              <stop offset="100%" stop-color="#38BDF8" stop-opacity="0.0" />
            </linearGradient>
            <linearGradient id="gradRicoPastel" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stop-color="#F472B6" stop-opacity="0.18" />
              <stop offset="100%" stop-color="#F472B6" stop-opacity="0.0" />
            </linearGradient>
          </defs>

          ${gridTicks
            .map(
              (g) => `
            <line x1="${PAD.left}" y1="${g.y.toFixed(1)}" x2="${W - PAD.right}" y2="${g.y.toFixed(1)}" stroke="rgba(15,23,42,0.08)" stroke-width="1" />
            <text x="${PAD.left - 6}" y="${(g.y + 3.5).toFixed(1)}" text-anchor="end" fill="#475569" font-size="10.5" font-weight="700" font-family="Plus Jakarta Sans, Zen Maru Gothic, sans-serif">${escapeHtml(g.label)}</text>
          `
            )
            .join('')}

          ${
            showBaseline
              ? `<line x1="${PAD.left}" y1="${baseY.toFixed(1)}" x2="${W - PAD.right}" y2="${baseY.toFixed(1)}" stroke="rgba(15,23,42,0.30)" stroke-width="1" stroke-dasharray="4 4" />`
              : ''
          }

          <path d="${buildAreaPath(ricoPts)}" fill="url(#gradRicoPastel)" />
          <path d="${buildAreaPath(sogoPts)}" fill="url(#gradSogoPastel)" />
          <path d="${buildPath(ricoPts)}" fill="none" stroke="#DB2777" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" />
          <path d="${buildPath(sogoPts)}" fill="none" stroke="#0284C7" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" />

          ${eventCircles}

          <g id="chart-crosshair">
            <line id="ch-line" x1="${xAt(lastIdx).toFixed(1)}" y1="${PAD.top}" x2="${xAt(lastIdx).toFixed(1)}" y2="${bottomY}" stroke="rgba(15,23,42,0.28)" stroke-width="1" stroke-dasharray="3 3" />
            <circle id="ch-rico" cx="${xAt(lastIdx).toFixed(1)}" cy="${ricoPts[lastIdx]?.y.toFixed(1) || 0}" r="4.5" fill="#DB2777" stroke="#FFFFFF" stroke-width="2" />
            <circle id="ch-sogo" cx="${xAt(lastIdx).toFixed(1)}" cy="${sogoPts[lastIdx]?.y.toFixed(1) || 0}" r="4.5" fill="#0284C7" stroke="#FFFFFF" stroke-width="2" />
          </g>

          ${xIndices
            .map((idx, pos) => {
              const anchor = pos === 0 ? 'start' : pos === xIndices.length - 1 ? 'end' : 'middle';
              return `<text x="${xAt(idx).toFixed(1)}" y="${H - 5}" text-anchor="${anchor}" fill="#475569" font-size="10.5" font-weight="700" font-family="Plus Jakarta Sans, sans-serif">${escapeHtml(formatShortDate(series[idx]?.date))}</text>`;
            })
            .join('')}
        </svg>
      </div>

      <div class="chart-hint">
        <span id="chart-event-note">指でなぞると日別の差額が見れます</span>
        <span>点線: 10万円</span>
      </div>

      ${
        latestReport
          ? `
        <button type="button" class="ai-teaser-btn" id="btn-ai-teaser">
          <div class="ai-teaser__content">
            <div class="ai-teaser__kicker">${escapeHtml(reportLabel)}（${escapeHtml(latestReport.weekLabel)}）</div>
            <div class="ai-teaser__headline">${escapeHtml(latestReport.headline)}</div>
          </div>
          <span class="ai-teaser__arrow" aria-hidden="true">→</span>
        </button>
      `
          : ''
      }
    </section>
  `;

  container.querySelectorAll('[data-range]').forEach((btn) => {
    btn.addEventListener('click', () => onChangeRange(btn.getAttribute('data-range')));
  });

  const teaserBtn = container.querySelector('#btn-ai-teaser');
  if (teaserBtn && onOpenReports) {
    teaserBtn.addEventListener('click', onOpenReports);
  }

  const readoutEl = container.querySelector('#chart-readout');
  const eventNoteEl = container.querySelector('#chart-event-note');
  const chLine = container.querySelector('#ch-line');
  const chSogo = container.querySelector('#ch-sogo');
  const chRico = container.querySelector('#ch-rico');
  const svgEl = container.querySelector('.chart-svg');

  const setCrosshair = (idx) => {
    const cx = xAt(idx).toFixed(1);
    chLine.setAttribute('x1', cx);
    chLine.setAttribute('x2', cx);
    chSogo.setAttribute('cx', cx);
    chSogo.setAttribute('cy', sogoPts[idx].y.toFixed(1));
    chRico.setAttribute('cx', cx);
    chRico.setAttribute('cy', ricoPts[idx].y.toFixed(1));
  };

  let isCurrentlyScrubbing = false;

  const updateReadout = (idx, isScrubbing = false) => {
    isCurrentlyScrubbing = isScrubbing;
    readoutEl.style.cursor = isScrubbing ? 'pointer' : 'default';

    if (!isScrubbing) {
      const firstPt = series[0];
      const lastPt = series[lastIdx];
      if (!firstPt || !lastPt) return;

      const baseEquitySogo = rangeDef.id === 'ALL' ? baseline : firstPt.sogoEquity;
      const baseEquityRico = rangeDef.id === 'ALL' ? baseline : firstPt.ricoEquity;
      const sogoDelta = lastPt.sogoEquity - baseEquitySogo;
      const ricoDelta = lastPt.ricoEquity - baseEquityRico;

      readoutEl.innerHTML = `
        <div class="chart-readout__side">
          <span class="chart-readout__name text-sogo">● Sogo</span>
          <span class="chart-readout__value ${pnlClass(sogoDelta)}">${formatSignedJpy(sogoDelta)}</span>
        </div>
        <div class="chart-readout__center">
          <span>期間増減 (${escapeHtml(rangeDef.label)})</span>
          <span class="chart-readout__spread">${escapeHtml(formatShortDate(firstPt.date))}〜${escapeHtml(formatShortDate(lastPt.date))}</span>
        </div>
        <div class="chart-readout__side chart-readout__side--right">
          <span class="chart-readout__name text-rico">Rico ●</span>
          <span class="chart-readout__value ${pnlClass(ricoDelta)}">${formatSignedJpy(ricoDelta)}</span>
        </div>
      `;
      eventNoteEl.textContent = '指でなぞると日別の差額が見れます';
      setCrosshair(lastIdx);
      return;
    }

    const pt = series[idx];
    if (!pt) return;
    const spreadText =
      pt.spreadJpy === 0
        ? '同点'
        : pt.spreadJpy > 0
          ? `Sogo ${formatJpy(pt.spreadJpy)}差`
          : `Rico ${formatJpy(Math.abs(pt.spreadJpy))}差`;

    readoutEl.innerHTML = `
      <div class="chart-readout__side">
        <span class="chart-readout__name text-sogo">● Sogo</span>
        <span class="chart-readout__value">${formatJpy(pt.sogoEquity)}</span>
      </div>
      <div class="chart-readout__center">
        <span>${escapeHtml(formatShortDate(pt.date))} <small>(戻す)</small></span>
        <span class="chart-readout__spread">${escapeHtml(spreadText)}</span>
      </div>
      <div class="chart-readout__side chart-readout__side--right">
        <span class="chart-readout__name text-rico">Rico ●</span>
        <span class="chart-readout__value">${formatJpy(pt.ricoEquity)}</span>
      </div>
    `;

    if (pt.events && pt.events.length > 0) {
      const ev = pt.events[0];
      const who = ev.playerId === 'sogo' ? 'Sogo' : 'Rico';
      const weekendNote = ev.date && pt.date && ev.date !== pt.date ? '（週末約定・直近終値反映）' : '';
      const extra = pt.events.length > 1 ? `（ほか${pt.events.length - 1}件）` : '';
      const sideUpper = String(ev.side || 'BUY').toUpperCase();
      let actionDesc = `${who} が ${ev.name} を${formatSideJa(sideUpper)}`;
      if (sideUpper === 'DIVIDEND') {
        actionDesc = `${who} が ${ev.name} の配当を受取`;
      } else if (sideUpper === 'SPLIT') {
        actionDesc = `${who} の ${ev.name} が株式分割`;
      }
      eventNoteEl.textContent = `${actionDesc}${weekendNote}${extra}`;
    } else {
      eventNoteEl.textContent = '指でなぞると日別の差額が見れます';
    }

    setCrosshair(idx);
  };

  updateReadout(lastIdx, false);

  readoutEl.addEventListener('click', () => {
    if (isCurrentlyScrubbing) {
      updateReadout(lastIdx, false);
    }
  });

  const scrubAtClientX = (clientX) => {
    if (!svgEl || series.length === 0) return;
    const rect = svgEl.getBoundingClientRect();
    const relX = ((clientX - rect.left) / Math.max(rect.width, 1)) * W;
    const ratio = Math.max(0, Math.min(1, (relX - PAD.left) / innerW));
    const idx = Math.round(ratio * (series.length - 1));
    updateReadout(idx, true);
  };

  svgEl.addEventListener('pointerdown', (e) => {
    scrubAtClientX(e.clientX);
  });
  svgEl.addEventListener('pointermove', (e) => {
    if (e.pointerType === 'mouse' || e.buttons > 0) {
      scrubAtClientX(e.clientX);
    }
  });
  svgEl.addEventListener(
    'touchmove',
    (e) => {
      if (e.touches && e.touches[0]) {
        scrubAtClientX(e.touches[0].clientX);
      }
    },
    { passive: true }
  );
  svgEl.addEventListener('pointerleave', (e) => {
    // On desktop mouse, leaving the chart resets to range summary; on touch, keep the selected date pinned until user taps (戻す)
    if (!e.pointerType || e.pointerType === 'mouse') {
      updateReadout(lastIdx, false);
    }
  });
  svgEl.addEventListener('pointercancel', () => {
    updateReadout(lastIdx, false);
  });
}
