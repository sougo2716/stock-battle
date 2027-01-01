// Calendar labels follow the current Japan date, independently of market-data refreshes.
const DAY_MS = 24 * 60 * 60 * 1000;
const JST_OFFSET_MS = 9 * 60 * 60 * 1000;

function parseCalendarDay(value) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(value || ''));
  if (!match) return null;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const date = new Date(Date.UTC(year, month - 1, day));
  if (date.getUTCFullYear() !== year || date.getUTCMonth() !== month - 1 || date.getUTCDate() !== day) return null;
  return Math.floor(date.getTime() / DAY_MS);
}

export function millisecondsUntilNextJstDay(now = Date.now()) {
  return DAY_MS - ((now + JST_OFFSET_MS) % DAY_MS);
}

export function withCurrentCalendar(meta, now = new Date()) {
  if (meta.mode === 'demo') return meta;
  const startDay = parseCalendarDay(meta.startDate);
  const endDay = parseCalendarDay(meta.endDate);
  const currentMs = now instanceof Date ? now.getTime() : NaN;
  if (startDay === null || !Number.isFinite(currentMs) ||
      (meta.endDate != null && (endDay === null || endDay < startDay))) return meta;

  const today = Math.floor((currentMs + JST_OFFSET_MS) / DAY_MS);
  const isPreSeason = !meta.isFinished && today < startDay;
  const effectiveDay = endDay === null ? today : meta.isFinished ? endDay : Math.min(today, endDay);
  return {
    ...meta,
    isPreSeason,
    daysUntilStart: isPreSeason ? startDay - today : 0,
    daysElapsed: isPreSeason ? 0 : Math.max(1, effectiveDay - startDay + 1),
    daysRemaining: endDay === null ? meta.daysRemaining : endDay - Math.max(startDay - 1, effectiveDay),
    isAfterEndPending: !meta.isFinished && endDay !== null && today > endDay,
  };
}

export function formatJpy(value) {
  const rounded = Math.round(Number(value) || 0);
  const abs = Math.abs(rounded).toLocaleString('ja-JP');
  return rounded < 0 ? `-¥${abs}` : `¥${abs}`;
}

export function formatSignedJpy(value) {
  const rounded = Math.round(Number(value) || 0);
  const abs = Math.abs(rounded).toLocaleString('ja-JP');
  if (rounded > 0) return `+¥${abs}`;
  if (rounded < 0) return `-¥${abs}`;
  return `¥0`;
}

export function formatSignedPct(value, digits = 2) {
  const num = Number(value) || 0;
  const fixed = Math.abs(num).toFixed(digits);
  if (num > 0) return `+${fixed}%`;
  if (num < 0) return `-${fixed}%`;
  return `0.${'0'.repeat(digits)}%`;
}

export function formatManAxis(jpy) {
  const man = (Number(jpy) || 0) / 10000;
  const rounded = Number(man.toFixed(1));
  return `${rounded}万`;
}

export function formatDisplayAsset(ticker, assetType) {
  const cleanTicker = String(ticker || '').replace(/\.T$/i, '');
  if (assetType === 'US_STOCK') {
    return { badge: '米国株', cls: 'market-badge--us', code: cleanTicker };
  }
  if (assetType === 'ETF') {
    return { badge: 'ETF', cls: 'market-badge--etf', code: cleanTicker };
  }
  return { badge: '日本株', cls: 'market-badge--jp', code: cleanTicker };
}

export function formatSideJa(side) {
  const s = String(side || 'BUY').toUpperCase();
  if (s === 'SELL') return '売却';
  if (s === 'DIVIDEND') return '配当';
  if (s === 'SPLIT') return '分割';
  return '購入';
}

export function formatNativePrice(value, currency = 'JPY') {
  const num = Number(value) || 0;
  if (currency === 'USD') {
    return `$${num.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }
  return `¥${Math.round(num).toLocaleString('ja-JP')}`;
}

export function formatShares(shares) {
  const num = Number(shares) || 0;
  const formatted = Number.isInteger(num)
    ? num.toLocaleString('ja-JP')
    : Number(num.toFixed(4)).toString();
  return `${formatted}株`;
}

export function formatShortDate(isoDate) {
  if (!isoDate) return '';
  const parts = isoDate.split('-');
  if (parts.length !== 3) return isoDate;
  return `${Number(parts[1])}/${Number(parts[2])}`;
}

export function formatUpdatedFriendly(isoTimestamp) {
  if (!isoTimestamp) return '';
  const d = new Date(Date.parse(isoTimestamp) + JST_OFFSET_MS);
  if (Number.isNaN(d.getTime())) return isoTimestamp;
  const m = d.getUTCMonth() + 1;
  const day = d.getUTCDate();
  const hh = String(d.getUTCHours()).padStart(2, '0');
  const mm = String(d.getUTCMinutes()).padStart(2, '0');
  return `${m}/${day} ${hh}:${mm}`;
}

export function pnlClass(value) {
  const num = Number(value) || 0;
  if (num > 0) return 'text-pos';
  if (num < 0) return 'text-neg';
  return 'text-muted';
}

export function escapeHtml(str) {
  return String(str ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}
