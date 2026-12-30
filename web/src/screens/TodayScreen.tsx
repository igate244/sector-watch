import { useState } from 'react';
import type { Nav } from '../App';
import { type DataState, type Latest, type MarketBlock, type MarketEvent, type Stock } from '../lib/data';
import { asHorizon, chartDays, PERIOD_LABEL, PERIODS, retOf, usePeriod, winRet, type Period } from '../lib/period';
import { useHeldCodes, usePositions } from '../lib/useHoldings';
import { usePinnedCodes } from '../lib/pins';
import { holdCheck } from '../lib/holdCheck';
import { stopOf, useStops } from '../lib/stops';
import { TodoCard } from '../components/TodoCard';
import { HoldChip } from '../components/HoldChip';
import { Freshness, Loading, StockRow } from '../components/parts';
import { Card, Count, Empty, Pct, Segmented, SettingsButton, TopBar } from '../components/ui';
import LineChart from '../components/LineChart';
import { askGemini, promptForEarnings, promptForEvent, promptForHoldings } from '../lib/askGemini';

export default function TodayScreen({ state, nav }: { state: DataState; nav: Nav }) {
  const h = usePeriod();
  const held = useHeldCodes();
  const d = state.data;

  return (
    <>
      <TopBar title="今日" right={<SettingsButton nav={nav} />} />
      <Freshness state={state} />
      <Loading state={state} />
      {d && (
        <>
          <TodoCard d={d} nav={nav} />
          <Card>
            <div className="market-grid">
              <MarketKpi m={d.market.n225} label="日経平均" h={h} />
              {d.market.topix && <MarketKpi m={d.market.topix} label="TOPIX（1306）" h={h} />}
            </div>
            <MarketChart d={d} h={h} />
            <div className="hz-strip" aria-label="日経平均の期間別騰落率">
              {PERIODS.map(([x, lab]) => (
                <div key={x} data-on={x === h}>
                  <span className="k">{lab}</span>
                  <Pct v={mret(d.market.n225, x)} />
                </div>
              ))}
            </div>
            {d.market_comment && <MarketComment c={d.market_comment} />}
          </Card>

          <div className="summary">
            <button type="button" data-kind="buy" onClick={() => nav.signals('buy')}>
              <span className="k">買い候補</span>
              <span className="v">{count(d.stocks, 'buy')}</span>
              <NewCount stocks={d.stocks} k="buy" />
            </button>
            <button type="button" data-kind="caution" onClick={() => nav.signals('caution')}>
              <span className="k">要注意</span>
              <span className="v">{count(d.stocks, 'caution')}</span>
              <NewCount stocks={d.stocks} k="caution" />
            </button>
            <button type="button" data-kind="rise" onClick={() => nav.signals('rise')}>
              <span className="k">初動候補</span>
              <span className="v">{count(d.stocks, 'rise')}</span>
              <NewCount stocks={d.stocks} k="rise" />
            </button>
          </div>

          <Schedule
            events={d.events ?? []}
            held={held}
            nav={nav}
            sectors={d.sectors.map((x) => x.name)}
            heldNames={d.stocks.filter((x) => held.has(x.code)).map((x) => x.name)}
          />

          <HeldToday d={d} stocks={d.stocks.filter((s) => held.has(s.code))} h={h} nav={nav} />

          <Ranking stocks={d.stocks} h={h} held={held} nav={nav} />

        </>
      )}
    </>
  );
}

/** 市場のひとこと（Gemini）。長いので 2 行に畳み、タップで全部 */
function MarketComment({ c }: { c: NonNullable<Latest['market_comment']> }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="comment">
      <button type="button" className="comment-btn" data-open={open} onClick={() => setOpen(!open)}>
        {c.session === 'midday' && <span className="comment-tag">前場</span>}
        {c.text}
      </button>
      {open && <Sources list={c.sources} />}
    </div>
  );
}

function MarketKpi({ m, label, h }: { m: MarketBlock; label: string; h: Period }) {
  return (
    <div className="kpi">
      <div className="kpi-label">
        <span>{label}</span>
        <span>{PERIOD_LABEL[h]}</span>
      </div>
      <div className="kpi-val">{m.last?.toLocaleString('ja-JP', { maximumFractionDigits: 2 })}</div>
      <Pct v={mret(m, h)} />
    </div>
  );
}

const STEP: Record<string, string> = { '5m': '5分足', '15m': '15分足', '60m': '60分足' };

/** 市場の騰落率（1・5・20・60 日は計算済み、6ヶ月・1年は series から） */
function mret(m: MarketBlock, p: Period): number | null {
  const h = asHorizon(p);
  return h ? m.ret[h] : winRet(m.series, Number(p));
}

/** 日経平均と TOPIX を 1 枚に重ねる。1日・5日・1ヶ月は分足、3ヶ月〜は日足。期間の始め（前の日の終値）を 0% にそろえる */
function MarketChart({ d, h }: { d: Latest; h: Period }) {
  const intra = h === '1' || h === '5' || h === '20' ? d.market.intraday?.[h] : undefined;
  if (intra && intra.n225) {
    const series = [
      { label: '日経平均', values: intra.n225, kind: 'main' as const },
      ...(intra.topix ? [{ label: 'TOPIX', values: intra.topix, kind: 'sector' as const }] : []),
    ];
    const lastDay = intra.t[intra.t.length - 1].slice(0, 10);
    const hm = (s: string) => (s.slice(0, 10) === lastDay ? s.slice(11, 16) : '前日');
    const md = (s: string) => `${Number(s.slice(5, 7))}/${Number(s.slice(8, 10))}`;
    return (
      <>
        <LineChart
          dates={intra.t}
          days={intra.t.length - 1}
          height={160}
          series={series}
          fmtX={h === '1' ? hm : md}
          fmtRead={(s) => `${md(s)} ${s.slice(11, 16)}`}
        />
        <p className="note" style={{ margin: '2px 0 0' }}>
          {STEP[intra.interval] ?? intra.interval}・前の日の終値を 0%
        </p>
      </>
    );
  }
  // 分足がないとき（古いデータ・取得失敗）は日足
  return (
    <LineChart
      dates={d.dates}
      days={chartDays(h)}
      height={160}
      series={[
        { label: '日経平均', values: d.market.n225.series, kind: 'main' },
        ...(d.market.topix ? [{ label: 'TOPIX', values: d.market.topix.series, kind: 'sector' as const }] : []),
      ]}
    />
  );
}

/** 保有株。動きの大きい順に 5 つまで、1 行ずつ詰めて */
const ORDER = ['review', 'warn', 'wait', 'ok'];

function HeldToday({ d, stocks, h, nav }: { d: Latest; stocks: Stock[]; h: Period; nav: Nav }) {
  const [all, setAll] = useState(false);
  const pos = usePositions();
  const stops = useStops();
  if (!stocks.length) return null;
  const avgOf = new Map((pos ?? []).filter((p) => p.qty > 0).map((p) => [p.code, p]));
  const checks = stocks.flatMap((s) => {
    const p = avgOf.get(s.code);
    return p ? [{ s, p, c: holdCheck(s, p.avg, p.firstBuy, d, stopOf(stops, s.code)) }] : [];
  });
  const alerts = checks.filter((x) => x.c.level !== 'ok').sort((a, b) => ORDER.indexOf(a.c.level) - ORDER.indexOf(b.c.level));
  const list = [...stocks].sort((a, b) => Math.abs(retOf(b, h) ?? 0) - Math.abs(retOf(a, h) ?? 0));
  return (
    <Card title={<>保有株 <Count n={stocks.length} /></>} action={<span className="note" style={{ margin: 0 }}>動きの大きい順</span>}>
      <div className="list">
        {(all ? list : list.slice(0, 5)).map((s) => (
          <StockRow key={s.code} s={s} showSector compact mine onOpen={() => nav.open({ kind: 'stock', code: s.code })} />
        ))}
      </div>
      {list.length > 5 && (
        <button type="button" className="link-btn block" onClick={() => setAll(!all)}>
          {all ? '閉じる' : `残り ${list.length - 5} 件を見る`}
        </button>
      )}
      {checks.length > 0 && (
        <div className="held-check">
          {alerts.length ? (
            alerts.map((x) => (
              <button key={x.s.code} type="button" className="held-alert" onClick={() => nav.open({ kind: 'stock', code: x.s.code })}>
                <HoldChip c={x.c} />
                <span className="held-alert-t">
                  <b>{x.s.name}</b> {x.c.reason}
                </span>
              </button>
            ))
          ) : (
            <p className="small hold-ok">✓ 保有 {checks.length} 銘柄とも、アプリの数字では気になる点なし</p>
          )}
          <button
            type="button"
            className="btn ask-pro hold-ask"
            onClick={() => askGemini(promptForHoldings(checks.map((x) => ({ s: x.s, qty: x.p.qty, avg: x.p.avg, firstBuy: x.p.firstBuy, stop: stopOf(stops, x.s.code) })), d.asof))}
          >
            ✦ 保有をまとめて「持ってて大丈夫？」を AI に聞く
          </button>
        </div>
      )}
    </Card>
  );
}

/** 上昇率（下落率）ランキング。期間は下のバー */
function Ranking({ stocks, h, held, nav }: { stocks: Stock[]; h: Period; held: Set<string>; nav: Nav }) {
  const pinned = usePinnedCodes();
  const [side, setSide] = useState<'up' | 'down'>('up');
  const [all, setAll] = useState(false);
  const list = stocks
    .map((s) => ({ s, r: retOf(s, h) }))
    .filter((x): x is { s: Stock; r: number } => x.r != null)
    .sort((a, b) => (side === 'up' ? b.r - a.r : a.r - b.r))
    .map((x) => x.s);
  const shown = list.slice(0, all ? 30 : 5);
  return (
    <>
      <div id="sec-rank" />
      <Card
        title={side === 'up' ? '上昇率ランキング' : '下落率ランキング'}
        action={
          <Segmented
            label="上昇か下落か"
            value={side}
            onChange={setSide}
            options={[
              ['up', '上昇'],
              ['down', '下落'],
            ]}
          />
        }
      >
        <p className="note">{PERIOD_LABEL[h]}・{stocks.length} 銘柄中。円は 1 株あたりの値幅</p>
        <div className="list">
          {shown.map((s, i) => (
            <StockRow key={s.code} s={s} rank={i + 1} showSector held={held.has(s.code)} pinned={pinned.has(s.code)} onOpen={() => nav.open({ kind: 'stock', code: s.code })} />
          ))}
        </div>
        {list.length > 5 && (
          <button type="button" className="link-btn block" onClick={() => setAll(!all)}>
            {all ? '5 位までにする' : '30 位まで見る'}
          </button>
        )}
      </Card>
    </>
  );
}

const WD = ['日', '月', '火', '水', '木', '金', '土'];

/** これからの予定（大きなイベント・SQ・決算）。2 週間ぶん、「もっと見る」で先まで */
function AskButton({ onAsk }: { onAsk: () => void }) {
  return (
    <button type="button" className="ask-btn" onClick={onAsk} aria-label="Gemini に聞く（質問をコピーして開く）">
      ✦ 聞く
    </button>
  );
}

function Schedule({
  events,
  held,
  nav,
  sectors,
  heldNames,
}: {
  events: MarketEvent[];
  held: Set<string>;
  nav: Nav;
  sectors: string[];
  heldNames: string[];
}) {
  const [more, setMore] = useState(false);
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const daysTo = (iso: string) => Math.round((new Date(iso + 'T00:00:00').getTime() - today.getTime()) / 86400000);
  const upcoming = events.filter((e) => daysTo(e.date) >= 0);
  const limit = more ? 120 : 7;
  const shown = upcoming.filter((e) => daysTo(e.date) <= limit);
  // 畳んでいるときは、直近の 3 日分（＋7 日以内の重要な予定）だけ
  const days = [...new Set(shown.map((e) => e.date))];
  const keepDays = more ? new Set(days) : new Set([...days.slice(0, 3), ...shown.filter((e) => e.level === '大').map((e) => e.date)]);
  const byDate = new Map<string, MarketEvent[]>();
  for (const e of shown) if (keepDays.has(e.date)) byDate.set(e.date, [...(byDate.get(e.date) ?? []), e]);
  const nextBig = upcoming.find((e) => e.level === '大');
  return (
    <>
      <div id="sec-schedule" />
      <Card title={<>予定 <Count n={shown.length} /></>} action={<span className="note" style={{ margin: 0 }}>{more ? '4 ヶ月先まで' : '1 週間'}</span>}>
        {!shown.length ? (
          <Empty>
            1 週間以内の予定はありません
            {nextBig && `。次の大きな予定は ${Number(nextBig.date.slice(5, 7))}/${Number(nextBig.date.slice(8, 10))} ${nextBig.title}`}
          </Empty>
        ) : (
          <div className="sched">
            {[...byDate.entries()].map(([date, list]) => {
              const dt = new Date(date + 'T00:00:00');
              const n = daysTo(date);
              const earn = list.filter((e) => e.kind === 'earnings');
              const heldEarn = earn.filter((e) => e.code && held.has(e.code));
              const otherEarn = earn.filter((e) => !(e.code && held.has(e.code)));
              return (
                <div className="sched-day" key={date}>
                  <div className="sched-date">
                    <span className="num">
                      {dt.getMonth() + 1}/{dt.getDate()}
                    </span>
                    <span className="wd">({WD[dt.getDay()]})</span>
                    <span className="in">{n === 0 ? '今日' : n === 1 ? '明日' : `${n}日後`}</span>
                  </div>
                  <div className="sched-items">
                    {list
                      .filter((e) => e.kind !== 'earnings')
                      .map((e, i) => (
                        <div key={i} className="sched-item" data-level={e.level}>
                          <span className="lvl">{e.level === '大' ? '重要' : e.kind === 'sq' ? 'SQ' : '予定'}</span>
                          <span className="ttl">
                            <span className="rg">{e.region === '米国' ? '米' : '日'}</span>
                            {e.title}
                            {e.time && <span className="tm"> {e.time}</span>}
                            {e.memo && <span className="memo">{e.memo}</span>}
                          </span>
                          <AskButton onAsk={() => askGemini(promptForEvent(e, sectors, heldNames))} />
                        </div>
                      ))}
                    {[...heldEarn, ...otherEarn].length > 0 && (
                      <div className="sched-item" data-level="決算">
                        <span className="lvl">決算</span>
                        <span className="ttl earn-list">
                          {[...heldEarn, ...otherEarn].slice(0, more ? 99 : 6).map((e) => (
                            <button key={e.code} type="button" className="earn-chip" data-held={!!(e.code && held.has(e.code))} onClick={() => e.code && nav.open({ kind: 'stock', code: e.code })}>
                              {e.title.replace(/ 決算$/, '')}
                              {e.code && held.has(e.code) && <span className="held-tag">保有</span>}
                            </button>
                          ))}
                          {!more && earn.length > 6 && <span className="muted small">ほか {earn.length - 6} 社</span>}
                        </span>
                        <AskButton
                          onAsk={() =>
                            askGemini(
                              promptForEarnings(
                                date,
                                [...heldEarn, ...otherEarn].slice(0, 8).map((x) => ({ name: x.title.replace(/ 決算$/, ''), code: x.code })),
                                sectors,
                                heldNames,
                              ),
                            )
                          }
                        />
                      </div>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
        <button type="button" className="link-btn block" onClick={() => setMore(!more)}>
          {more ? '1 週間にする' : '先の予定も見る'}
        </button>
      </Card>
    </>
  );
}

function count(list: Stock[], label: Stock['signal']['label']) {
  return list.filter((s) => s.signal.label === label).length;
}

export function Sources({ list }: { list: { title: string; url: string; date?: string }[] }) {
  if (!list.length) return null;
  return (
    <ul className="sources">
      {list.map((s, i) => (
        <li key={i}>
          <a href={s.url} target="_blank" rel="noreferrer">
            {s.title || s.url}
          </a>
          {s.date && <span className="muted small"> {s.date.slice(5).replace('-', '/')}</span>}
        </li>
      ))}
    </ul>
  );
}

/** その判定に今日なった銘柄の数 */
function NewCount({ stocks, k }: { stocks: { signal: { label: string; days?: number } }[]; k: string }) {
  const n = stocks.filter((x) => x.signal.label === k && x.signal.days === 1).length;
  return n ? <span className="new-n">うち新 {n}</span> : null;
}
