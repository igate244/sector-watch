import { useRef, useState } from 'react';
import { HoldChip } from '../components/HoldChip';
import { FINAL_STOP, holdCheck } from '../lib/holdCheck';
import { earningsAhead } from '../lib/earnings';
import { setStop, stopOf, useStops } from '../lib/stops';
import { EarningsNote } from '../components/EarningsNote';
import { askGemini, promptForHold, promptForHoldings } from '../lib/askGemini';
import { AssetTrendCard } from '../components/AssetTrendCard';
import { TradeStatsCard } from '../components/TradeStatsCard';
import type { Nav } from '../App';
import { loadCodes, stockByCode, type DataState, type Latest, type Stock } from '../lib/data';
import { db } from '../lib/db';
import { dir, signedYen, yen } from '../lib/format';
import { codeKey, decodeCsv, parseRakutenCsv, toTrade, type ParsedTrade } from '../lib/rakutenCsv';
import { usePositions } from '../lib/useHoldings';
import { Card, Chg, Count, Empty, Pct, Segmented, SettingsButton, SignalBadge, TopBar } from '../components/ui';
import StockChart from '../components/StockChart';
import type { Position } from '../lib/holdings';
import { shortName } from './SectorsScreen';
import { PERIOD_LABEL, retOf, usePeriod } from '../lib/period';
import { togglePin, usePins } from '../lib/pins';
import { useHeldCodes } from '../lib/useHoldings';
import { EarningsLine, StockRow } from '../components/parts';

type View = 'hold' | 'pin';

/** 保有タブ。上の切り替えで「保有」と「ピン留め」を行き来する（次に開いたときも同じほう） */
export default function HoldingsScreen({ state, nav }: { state: DataState; nav: Nav }) {
  const [view, setViewState] = useState<View>(() => {
    try {
      return localStorage.getItem('sw.holdView') === 'pin' ? 'pin' : 'hold';
    } catch {
      return 'hold';
    }
  });
  const pins = usePins();
  const setView = (v: View) => {
    setViewState(v);
    try {
      localStorage.setItem('sw.holdView', v);
    } catch {
      /* 覚えられなくても切り替えはできる */
    }
  };
  return (
    <>
      <TopBar
        title={view === 'pin' ? 'ピン留め' : '保有'}
        right={
          <span className="topbar-right">
            {view === 'hold' && (
              <button type="button" className="link-btn" onClick={() => nav.open({ kind: 'trades', code: '', name: '', addNew: true })}>
                ＋ 記録
              </button>
            )}
            <SettingsButton nav={nav} />
          </span>
        }
      />
      <div className="chart-win view-switch">
        <Segmented
          label="保有とピン留めの切り替え"
          value={view}
          onChange={setView}
          options={[
            ['hold', '保有'],
            ['pin', `★ ピン ${pins?.length ?? 0}`],
          ]}
        />
      </div>
      {view === 'pin' ? <PinnedView state={state} nav={nav} /> : <HoldView state={state} nav={nav} />}
    </>
  );
}

/** ピン留めした銘柄だけの一覧 */
function PinnedView({ state, nav }: { state: DataState; nav: Nav }) {
  const pins = usePins();
  const held = useHeldCodes();
  const per = usePeriod();
  const [sort, setSort] = useState<'at' | 'up' | 'down'>('at');
  const d = state.data;
  const by = d ? stockByCode(d) : new Map<string, Stock>();
  if (!pins) return null;
  if (!pins.length) {
    return (
      <Card title={<>ピン留め <Count n={0} /></>}>
        <Empty>まだありません。銘柄の詳細画面の右上にある ☆ を押すと、ここに並びます</Empty>
      </Card>
    );
  }
  const rows = pins.flatMap((p) => {
    const s = by.get(p.code);
    return s ? [{ p, s, r: retOf(s, per) }] : [];
  });
  const missing = d ? pins.filter((p) => !by.has(p.code)) : [];
  if (sort !== 'at') rows.sort((a, b) => (sort === 'up' ? (b.r ?? -9) - (a.r ?? -9) : (a.r ?? 9) - (b.r ?? 9)));
  return (
    <>
      <Card
        title={<>ピン留め <Count n={pins.length} /></>}
        action={
          <Segmented
            label="並び順"
            value={sort}
            onChange={setSort}
            options={[
              ['at', '追加順'],
              ['up', '上昇'],
              ['down', '下落'],
            ]}
          />
        }
      >
        <p className="note" style={{ margin: 0 }}>
          チャート: {PERIOD_LABEL[per]}（期間は下のバー）。名前を押すと詳細、外すときは詳細の右上の ★
        </p>
      </Card>
      {d &&
        rows.map(({ s }) => {
          return (
            <Card key={s.code}>
              <div className="list pin-head">
                <StockRow s={s} compact showSector held={held.has(s.code)} onOpen={() => nav.open({ kind: 'stock', code: s.code })} />
              </div>
              <StockChart d={d} s={s} per={per} label={shortName(s.name)} height={150} />
            </Card>
          );
        })}
      {missing.length > 0 && (
        <Card title="株価のない銘柄">
          <div className="list">
            {missing.map((p) => (
              <div key={p.code} className="row">
                <span className="row-main">
                  <span className="row-title">{p.name}</span>
                  <span className="row-sub muted small">
                    {p.code} · 銘柄リストから外れたので株価なし
                  </span>
                </span>
                <span className="row-side">
                  <button type="button" className="link-btn" onClick={() => void togglePin(p.code, p.name)}>
                    外す
                  </button>
                </span>
              </div>
            ))}
          </div>
        </Card>
      )}
    </>
  );
}

function HoldView({ state, nav }: { state: DataState; nav: Nav }) {
  const positions = usePositions();
  const stops = useStops();
  const [showClosed, setShowClosed] = useState(false);
  const d = state.data;
  const by = d ? stockByCode(d) : new Map();

  const open = (positions ?? []).filter((p) => p.qty > 0);
  const closed = (positions ?? []).filter((p) => p.qty === 0);
  let value = 0;
  let cost = 0;
  let unpriced = 0;
  for (const p of open) {
    const s = by.get(p.code);
    if (s) {
      value += s.last * p.qty;
      cost += p.cost;
    } else unpriced++;
  }
  const realized = (positions ?? []).reduce((a, p) => a + p.realized, 0);

  // 株価のある保有。今日の損益は「終値 − 前日の終値」× 株数
  const priced: HoldRow[] = open.flatMap((p) => {
    const s = by.get(p.code);
    if (!s) return [];
    const r1 = s.dec['1']?.r ?? 0;
    const val = s.last * p.qty;
    return [{ p, s, val, pnl: val - p.cost, pnlR: p.cost ? val / p.cost - 1 : null, day: val - val / (1 + r1), dayR: s.dec['1']?.r ?? null }];
  });
  const dayPnl = priced.reduce((a, r) => a + r.day, 0);
  const [sort, setSort] = useState<'value' | 'pnl' | 'day'>('value');
  const [opened, setOpened] = useState<string | null>(null);
  const sortedPriced = [...priced].sort((a, b) =>
    sort === 'value' ? b.val - a.val : sort === 'pnl' ? (b.pnlR ?? 0) - (a.pnlR ?? 0) : (b.dayR ?? 0) - (a.dayR ?? 0),
  );

  return (
    <>
      <Card>
        <div className="hold-summary">
          <div>
            <div className="k">評価額</div>
            <div className="v num">¥{yen(value)}</div>
          </div>
          <div>
            <div className="k">評価損益</div>
            <div className="v num">
              <span className="pct" data-dir={dir(cost ? value / cost - 1 : 0)}>
                {signedYen(value - cost)}
              </span>
            </div>
            <Pct v={cost ? value / cost - 1 : null} />
          </div>
          <div>
            <div className="k">今日の損益</div>
            <div className="v num">
              <span className="pct" data-dir={dir(dayPnl)}>
                {signedYen(dayPnl)}
              </span>
            </div>
            <Pct v={value - dayPnl ? dayPnl / (value - dayPnl) : null} />
          </div>
        </div>
        <p className="note" style={{ margin: '8px 0 0' }}>
          確定損益（記録した期間） {signedYen(realized)} 円・手数料と税は含まない
          {unpriced > 0 && <>。銘柄リストにない {unpriced} 銘柄は株価がないので評価額に入っていません</>}
        </p>
      </Card>

      {d && <AssetTrendCard d={d} nav={nav} />}

      {priced.length > 0 && <Allocation rows={priced} />}

      {!positions ? null : !open.length ? (
        <Card title={<>保有中 <Count n={0} /></>}>
          <Empty>記録がありません。右上の「＋ 記録」か、下の CSV 取り込みから入れてください</Empty>
        </Card>
      ) : (
        <Card
          title={<>保有中 <Count n={open.length} /></>}
          action={
            <Segmented
              label="並び順"
              value={sort}
              onChange={setSort}
              options={[
                ['value', '金額'],
                ['pnl', '損益'],
                ['day', '前日比'],
              ]}
            />
          }
        >
          <div className="htable-head" aria-hidden>
            <span>銘柄・株数・平均取得</span>
            <span>前日比</span>
            <span>損益</span>
          </div>
          <div className="list">
            {sortedPriced.map((r) => (
              <HoldingRow key={r.p.code} r={r} total={value} d={d!} nav={nav} open={opened === r.p.code} onToggle={() => setOpened(opened === r.p.code ? null : r.p.code)} />
            ))}
            {open
              .filter((p) => !by.get(p.code))
              .map((p) => (
                <NoPriceRow key={p.code || p.name} p={p} nav={nav} />
              ))}
          </div>
          {d && priced.length > 0 && (
            <>
              <button
                type="button"
                className="btn ask-pro hold-ask"
                onClick={() =>
                  askGemini(promptForHoldings(priced.map((r) => ({ s: r.s, qty: r.p.qty, avg: r.p.avg, firstBuy: r.p.firstBuy, stop: stopOf(stops, r.s.code) })), d.asof))
                }
              >
                ✦ 保有 {priced.length} 銘柄をまとめて AI に聞く
              </button>
              <p className="note">✓ 大丈夫・⚠ 注意（この銘柄だけの下げ）・⏸ 待つ（市場全体のせいで −10% 超）・✋ 見直し（それ以外で −10% 超。銘柄を押すと変えられます）はアプリの数字での目安。押すと質問をコピーして Gemini を開きます。</p>
            </>
          )}
        </Card>
      )}

      <TradeStatsCard d={d ?? null} nav={nav} />

      <CsvImport />

      {closed.length > 0 && (
        <Card
          title={`売却済み ${closed.length}`}
          action={
            <button type="button" className="link-btn" onClick={() => setShowClosed((v) => !v)}>
              {showClosed ? '閉じる' : '開く'}
            </button>
          }
        >
          {showClosed && (
            <div className="list">
              {closed.map((p) => (
                <button key={p.code || p.name} type="button" className="row" onClick={() => nav.open({ kind: 'trades', code: p.code, name: p.name })}>
                  <span className="row-main">
                    <span className="row-title">{by.get(p.code)?.name ?? p.name}</span>
                    <span className="row-sub muted small">
                      {p.code} · 最後の取引 {p.lastTrade}
                    </span>
                  </span>
                  <span className="row-side">
                    <strong className="pct" data-dir={p.realized >= 0 ? 'up' : 'down'}>
                      {signedYen(p.realized)}
                    </strong>
                  </span>
                </button>
              ))}
            </div>
          )}
        </Card>
      )}
    </>
  );
}

interface HoldRow {
  p: Position;
  s: Stock;
  val: number;
  pnl: number;
  pnlR: number | null;
  day: number;
  dayR: number | null;
}

/** 1 行で数字を全部。タップでチャートと詳細を開く */
function HoldingRow({
  r,
  total,
  d,
  nav,
  open,
  onToggle,
}: {
  r: HoldRow;
  total: number;
  d: Latest;
  nav: Nav;
  open: boolean;
  onToggle: () => void;
}) {
  const { p, s } = r;
  const per = usePeriod();
  const stop = stopOf(useStops(), s.code);
  const hc = holdCheck(s, p.avg, p.firstBuy, d, stop);
  const ahead = earningsAhead(s, true);
  return (
    <div className="hrow" data-open={open}>
      <button type="button" className="hrow-main" onClick={onToggle} aria-expanded={open}>
        <span className="hrow-name">
          <span className="row-title hrow-title">
            <span className="hrow-title-n">{s.name}</span>
            <HoldChip c={hc} />
          </span>
          <span className="row-sub">
            <span className="num">{p.qty.toLocaleString('ja-JP')}株</span>
            <span className="num">¥{yen(p.avg, 0)}→{s.last.toLocaleString('ja-JP')}</span>
            <span className="num">{total ? Math.round((r.val / total) * 100) : 0}%</span>
          </span>
          <EarningsLine s={s} held />
        </span>
        <span className="hrow-day">
          <Pct v={r.dayR} />
          <span className="num small" data-dir={dir(r.day)}>
            {signedYen(Math.round(r.day))}
          </span>
        </span>
        <span className="hrow-pnl">
          <span className="yen num" data-dir={dir(r.pnl)}>
            {signedYen(Math.round(r.pnl))}
          </span>
          <Chg v={r.pnlR} />
        </span>
      </button>
      {open && (
        <div className="hrow-detail">
          <div className="row-sub" style={{ marginBottom: 4 }}>
            <span className="num">{s.code}</span>
            <span>{s.sector}</span>
            <span className="num">評価額 ¥{yen(r.val)}</span>
            <SignalBadge label={s.signal.label} days={s.signal.days} capped={s.signal.capped} />
          </div>
          <p className={`hold-reason hold-${hc.level}`}>
            <span aria-hidden>{hc.icon}</span> {hc.reason}
            {hc.gemini && <span className="muted">（夜の Gemini の見立て: {hc.gemini}）</span>}
          </p>
          {ahead && <EarningsNote e={ahead} />}
          <StopPicker code={s.code} avg={p.avg} stop={stop} line={hc.level === 'wait' ? FINAL_STOP : stop} />
          <button
            type="button"
            className="btn ask-pro hold-ask"
            onClick={() => askGemini(promptForHold({ s, qty: p.qty, avg: p.avg, firstBuy: p.firstBuy, stop }))}
          >
            ✦ このまま持ってて大丈夫？（Gemini に聞く）
          </button>
          <p className="note" style={{ margin: '0 0 2px' }}>チャート: {PERIOD_LABEL[per]}（期間は下のバー）</p>
          <StockChart d={d} s={s} per={per} label={shortName(s.name)} height={160} refLine={{ price: p.avg, label: '取得' }} />
          <div className="btn-row">
            <button type="button" className="btn" onClick={() => nav.open({ kind: 'stock', code: p.code })}>
              銘柄の詳細
            </button>
            <button type="button" className="btn" onClick={() => nav.open({ kind: 'trades', code: p.code, name: s.name })}>
              取引の記録
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

const STOPS: [string, string][] = [
  ['-0.05', '−5%'],
  ['-0.1', '−10%'],
  ['-0.15', '−15%'],
  ['-0.2', '−20%'],
  ['none', 'なし'],
];

/** 見直しライン（取得単価から何 % 下げたら ✋ を出すか）を銘柄ごとに選ぶ */
function StopPicker({ code, avg, stop, line }: { code: string; avg: number; stop: number | null; line: number | null }) {
  return (
    <div className="stop-pick">
      <div className="stop-head">
        <span>見直しライン</span>
        <span className="muted num">{line == null ? '✋ は出しません' : `¥${yen(avg * (1 + line), 0)} を割ったら ✋`}</span>
      </div>
      <Segmented label="見直しライン" value={stop == null ? 'none' : String(stop)} onChange={(v) => void setStop(code, v === 'none' ? null : Number(v))} options={STOPS} />
    </div>
  );
}

/* 配分の円グラフ。色は検証済みの 6 色（隣どうしが色覚の違いでも見分けられる）＋「その他」は灰色 */
const SLICE = ['var(--c1)', 'var(--c2)', 'var(--c3)', 'var(--c4)', 'var(--c5)', 'var(--c6)'];

function Allocation({ rows }: { rows: HoldRow[] }) {
  const [by, setBy] = useState<'stock' | 'sector'>('stock');
  const [hi, setHi] = useState<number | null>(null);
  const total = rows.reduce((a, r) => a + r.val, 0);
  const groups = new Map<string, number>();
  for (const r of rows) {
    const k = by === 'stock' ? r.s.name : r.s.sector;
    groups.set(k, (groups.get(k) ?? 0) + r.val);
  }
  let parts = [...groups.entries()].map(([name, v]) => ({ name, v })).sort((a, b) => b.v - a.v);
  if (parts.length > 6) {
    const rest = parts.slice(5).reduce((a, x) => a + x.v, 0);
    parts = [...parts.slice(0, 5), { name: `その他 ${groups.size - 5}`, v: rest }];
  }
  const R = 70;
  const r0 = 46;
  let acc = 0;
  const arcs = parts.map((x, i) => {
    const a0 = (acc / total) * Math.PI * 2;
    acc += x.v;
    const a1 = (acc / total) * Math.PI * 2;
    return { ...x, a0, a1, color: x.name.startsWith('その他') ? 'var(--muted)' : SLICE[i] };
  });
  const pt = (a: number, rad: number) => [80 + rad * Math.sin(a), 80 - rad * Math.cos(a)];
  const path = (a0: number, a1: number) => {
    if (a1 - a0 >= Math.PI * 2 - 1e-6) a1 = a0 + Math.PI * 2 - 1e-4;
    const big = a1 - a0 > Math.PI ? 1 : 0;
    const [x0, y0] = pt(a0, R);
    const [x1, y1] = pt(a1, R);
    const [x2, y2] = pt(a1, r0);
    const [x3, y3] = pt(a0, r0);
    return `M${x0},${y0}A${R},${R} 0 ${big} 1 ${x1},${y1}L${x2},${y2}A${r0},${r0} 0 ${big} 0 ${x3},${y3}Z`;
  };
  const sel = hi != null ? arcs[hi] : null;
  return (
    <Card
      title="配分"
      action={
        <Segmented
          label="配分の分け方"
          value={by}
          onChange={(v) => {
            setBy(v);
            setHi(null);
          }}
          options={[
            ['stock', '銘柄'],
            ['sector', 'セクター'],
          ]}
        />
      }
    >
      <div className="alloc">
        <svg viewBox="0 0 160 160" className="donut" role="img" aria-label={`${by === 'stock' ? '銘柄' : 'セクター'}ごとの評価額の配分`}>
          {arcs.map((x, i) => (
            <path
              key={x.name}
              d={path(x.a0, x.a1)}
              fill={x.color}
              className="slice"
              data-dim={hi != null && hi !== i}
              onClick={() => setHi(hi === i ? null : i)}
            />
          ))}
          <text x="80" y="76" className="donut-k" textAnchor="middle">
            {sel ? sel.name.slice(0, 8) : '評価額'}
          </text>
          <text x="80" y="94" className="donut-v" textAnchor="middle">
            {sel ? `${Math.round((sel.v / total) * 100)}%` : `¥${Math.round(total / 10000).toLocaleString('ja-JP')}万`}
          </text>
        </svg>
        <ul className="alloc-list">
          {arcs.map((x, i) => (
            <li key={x.name} data-dim={hi != null && hi !== i} onClick={() => setHi(hi === i ? null : i)}>
              <i style={{ background: x.color }} aria-hidden />
              <span className="nm">{x.name}</span>
              <span className="num pc">{((x.v / total) * 100).toFixed(1)}%</span>
            </li>
          ))}
        </ul>
      </div>
    </Card>
  );
}

function NoPriceRow({ p, nav }: { p: Position; nav: Nav }) {
  return (
    <>
      <button type="button" className="row" onClick={() => nav.open({ kind: 'trades', code: p.code, name: p.name })}>
        <span className="row-main">
          <span className="row-title">{p.name}</span>
          <span className="row-sub">
            <span className="num">{p.code || 'コード不明'}</span>
            <span className="num">{p.qty.toLocaleString('ja-JP')}株</span>
            <span className="num">平均 ¥{yen(p.avg, 0)}</span>
          </span>
        </span>
        <span className="row-side muted small">株価なし</span>
      </button>
    </>
  );
}

function CsvImport() {
  const input = useRef<HTMLInputElement>(null);
  const [preview, setPreview] = useState<{ rows: ParsedTrade[]; dup: number } | null>(null);
  const [msg, setMsg] = useState('');

  const onFile = async (f: File | undefined) => {
    if (!f) return;
    setMsg('');
    try {
      const rows = parseRakutenCsv(decodeCsv(await f.arrayBuffer()), await loadCodes());
      const all = await db.trades.toArray();
      const have = new Set(all.map((t) => t.key));
      // 別の形式の CSV で取り込み済みの取引も除く（日付・コード・売買・単価・株数が同じものを、件数ぶんだけ）
      const left = new Map<string, number>();
      for (const t of all) {
        const k = codeKey(t);
        if (k) left.set(k, (left.get(k) ?? 0) + 1);
      }
      const fresh = rows.filter((r) => {
        if (have.has(r.trade.key)) {
          const k = codeKey(r.trade);
          if (k && left.get(k)) left.set(k, left.get(k)! - 1);
          return false;
        }
        return true;
      }).filter((r) => {
        const k = codeKey(r.trade);
        if (k && left.get(k)) {
          left.set(k, left.get(k)! - 1);
          return false;
        }
        return true;
      });
      setPreview({ rows: fresh, dup: rows.length - fresh.length });
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
    } finally {
      if (input.current) input.current.value = '';
    }
  };

  const save = async () => {
    if (!preview) return;
    try {
      await db.trades.bulkAdd(preview.rows.map(toTrade));
      setMsg(`${preview.rows.length} 件を取り込みました`);
    } catch (e) {
      setMsg(`取り込みに失敗しました: ${e instanceof Error ? e.message : String(e)}`);
    }
    setPreview(null);
  };

  return (
    <Card title="楽天証券の取引履歴を取り込む">
      <p className="muted small">
        楽天証券の「取引履歴」または「国内株式の取引履歴」の CSV を選ぶ。国内株式（現物）の購入・売却だけを取り込み、
        投信・配当・入出金・信用は無視する。同じ取引は 2 回入らない。
      </p>
      <input ref={input} type="file" accept=".csv,text/csv" hidden onChange={(e) => void onFile(e.target.files?.[0])} />
      <button type="button" className="btn" onClick={() => input.current?.click()}>
        CSV を選ぶ
      </button>
      {msg && <p className="small">{msg}</p>}
      {preview && (
        <div className="preview">
          <p className="small">
            新しい取引 {preview.rows.length} 件{preview.dup > 0 && `（取り込み済みの ${preview.dup} 件は除外）`}
          </p>
          {preview.rows.some((r) => r.unresolved) && (
            <p className="warn-text small">
              銘柄コードが分からないものがあります（{preview.rows.filter((r) => r.unresolved).map((r) => r.trade.name).join('、')}）。
              取り込んだあと、取引の記録画面で直せます。
            </p>
          )}
          <ul className="preview-list small">
            {preview.rows.slice(0, 8).map((r) => (
              <li key={r.trade.key}>
                {r.trade.date} {r.trade.side === 'buy' ? '買' : '売'} {r.trade.name}（{r.trade.code || '?'}）{yen(r.trade.price, 1)}円 × {r.trade.qty}
              </li>
            ))}
            {preview.rows.length > 8 && <li>…ほか {preview.rows.length - 8} 件</li>}
          </ul>
          <div className="btn-row">
            <button type="button" className="btn primary" onClick={() => void save()} disabled={!preview.rows.length}>
              取り込む
            </button>
            <button type="button" className="btn" onClick={() => setPreview(null)}>
              やめる
            </button>
          </div>
        </div>
      )}
    </Card>
  );
}
