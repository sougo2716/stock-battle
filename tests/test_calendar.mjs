import test from 'node:test';
import assert from 'node:assert/strict';
import { withCurrentCalendar, millisecondsUntilNextJstDay, formatUpdatedFriendly } from '../assets/js/format.js';
import { renderArenaHeader } from '../assets/js/components/arenaHeader.js';

const base = {
  startDate: '2027-01-01', endDate: '2027-03-31', isFinished: false,
  isPreSeason: true, daysUntilStart: 2, daysElapsed: 0, daysRemaining: 90,
  asOfDate: '2026-12-30', updatedAt: '2026-12-30T23:39:00+09:00',
};
const at = iso => withCurrentCalendar(base, new Date(iso));

test('midnight timer and refresh label are both in Japan time', () => {
  assert.equal(millisecondsUntilNextJstDay(Date.parse('2026-12-31T14:59:59.999Z')), 1);
  assert.equal(millisecondsUntilNextJstDay(Date.parse('2026-12-31T15:00:00Z')), 86400000);
  assert.equal(formatUpdatedFriendly('2026-12-31T15:00:00Z'), '1/1 00:00');
  assert.equal(at('2026-12-17T00:00:00Z').daysRemaining, 90);
  const demo = {...base, mode: 'demo'};
  assert.equal(withCurrentCalendar(demo, new Date('2027-01-05')), demo);
});

test('countdown changes at midnight Japan time without a market-data update', () => {
  assert.equal(at('2026-12-30T14:59:59Z').daysUntilStart, 2);
  const midnight = at('2026-12-30T15:00:00Z');
  assert.equal(midnight.daysUntilStart, 1);
  assert.equal(midnight.isPreSeason, true);
  assert.equal(midnight.asOfDate, base.asOfDate);
  assert.equal(midnight.updatedAt, base.updatedAt);
  assert.equal(base.daysUntilStart, 2);
});

test('start day and final day follow the calendar, including year rollover', () => {
  const start = at('2026-12-31T15:00:00Z');
  assert.equal(start.isPreSeason, false);
  assert.equal(start.daysUntilStart, 0);
  assert.equal(start.daysElapsed, 1);
  assert.equal(start.daysRemaining, 89);
  const finalDay = at('2027-03-30T15:00:00Z');
  assert.equal(finalDay.daysElapsed, 90);
  assert.equal(finalDay.daysRemaining, 0);
  assert.equal(finalDay.isAfterEndPending, false);
});

test('after the end, old data is not presented as a final result', () => {
  const pending = at('2027-03-31T15:00:00Z');
  assert.equal(pending.daysElapsed, 90);
  assert.equal(pending.daysRemaining, 0);
  assert.equal(pending.isFinished, false);
  assert.equal(pending.isAfterEndPending, true);
  const finished = withCurrentCalendar({...base, isFinished:true}, new Date('2027-03-31T15:00:00Z'));
  assert.equal(finished.isFinished, true);
  assert.equal(finished.isAfterEndPending, false);
});

test('invalid dates fall back to the supplied metadata', () => {
  const invalid = {...base, startDate:'2027-02-30'};
  assert.equal(withCurrentCalendar(invalid), invalid);
  const reversed = {...base, endDate:'2026-12-31'};
  assert.equal(withCurrentCalendar(reversed), reversed);
  const invalidEnd = {...base, endDate:'2027-03-32'};
  assert.equal(withCurrentCalendar(invalidEnd), invalidEnd);
  assert.equal(withCurrentCalendar(base, new Date('bad')), base);
});

test('calendar data appears consistently in both opening labels', () => {
  const data = {
    meta: {...base, activeTradesCount:0, initialCapitalJpy:100000},
    scoreboard: {isTie:true, leaderId:null, trailerId:null, leadAmountJpy:0, leadChangesCount:0},
    players: {
      sogo:{id:'sogo', name:'Sogo', totalEquityJpy:100000},
      rico:{id:'rico', name:'Rico', totalEquityJpy:100000},
    },
    recentTrades:[], history:[],
  };
  const root = { innerHTML:'', querySelector:()=>null, querySelectorAll:()=>[] };
  const callbacks = {myPlayerId:null, viewerRole:null, onSelectPlayer:()=>{}, onQuickRole:()=>{}, onOpenGuide:()=>{}, onReload:()=>{}};
  renderArenaHeader(root, {...data, meta:withCurrentCalendar(data.meta, new Date('2026-12-30T15:00:00Z'))}, callbacks);
  assert.match(root.innerHTML, /あと1日/);
  assert.match(root.innerHTML, /開幕まであと1日/);
  assert.doesNotMatch(root.innerHTML, /あと2日/);
  renderArenaHeader(root, {...data, meta:withCurrentCalendar(data.meta, new Date('2026-12-31T15:00:00Z'))}, callbacks);
  assert.match(root.innerHTML, /Day 1/);
  assert.match(root.innerHTML, /シーズン開幕/);
  renderArenaHeader(root, {...data, meta:at('2027-03-31T15:00:00Z')}, callbacks);
  assert.match(root.innerHTML, /最終結果を集計中/);
  assert.doesNotMatch(root.innerHTML, /シーズン開幕|本日最終日|最終確定/);
});
