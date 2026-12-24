import { useLiveQuery } from 'dexie-react-hooks';
import { useMemo, useRef, useState } from 'react';
import type { Nav } from '../App';
import { assetTrend, cashNow, loadCash, saveCash, type CashNote, type TradeMark } from '../lib/assetTrend';
import { useHistory, type Latest } from '../lib/data';
import { db } from '../lib/db';
import { dateJa, dir, signedYen, yen } from '../lib/format';
import { chartDays, PERIOD_LABEL, usePeriod } from '../lib/period';
import { mdLabel, niceStep, useWidth } from './LineChart';
import { Card, Pct } from './ui';

/** 今年でない日が入る範囲は 24/2/26、今年だけなら 2/26 */
function dayLabel(x: string, years: boolean): string {
  return years ? `${x.slice(2, 4)}/${mdLabel(x)}` : mdLabel(x);
}

const PAD = { top: 24, right: 12, bottom: 22, left: 48 };

/** 目盛り用に「万円」へ短くする */
function man(v: number, step: number): string {
  if (v === 0) return '0';
  const digits = step < 10000 ? 1 : 0;
  return `${(v / 10000).toFixed(digits).replace('-', '−')}万`;
}

/**
 * 円の 1 本線チャート。触れた日の値は上の欄と縦線の上に出す。指を離しても選んだ日は残る。
 * 売買した日には三角の目印（買い＝線の下で上向き、売り＝線の上で下向き）。近くを押すとその日に吸い付く
 */
function YenChart({
  dates,
  values,
  marks,
  label,
  signedValues,
  thisYear,
  sel,
  onSel,
}: {
  dates: string[];
  values: number[];
  marks: TradeMark[];
  label: string;
  signedValues: boolean;
  /** この年の外の日付には年を付ける */
  thisYear: string;
  sel: number | null;
  onSel: (i: number) => void;
}) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const height = 200;
  const n = values.length;
  const at = sel != null && sel >= 0 && sel < n ? sel : n - 1;

  let lo = Math.min(...values);
  let hi = Math.max(...values);
  if (hi - lo < 1000) {
    lo -= 500;
    hi += 500;
  }
  const step = niceStep(hi - lo);
  lo = Math.floor(lo / step) * step;
  hi = Math.ceil(hi / step) * step;
  const ticks: number[] = [];
  for (let v = lo; v <= hi + step / 2; v += step) ticks.push(Math.round(v));

  const iw = width - PAD.left - PAD.right;
  const ih = height - PAD.top - PAD.bottom;
  const x = (i: number) => PAD.left + (n <= 1 ? 0 : (i / (n - 1)) * iw);
  const y = (v: number) => PAD.top + (1 - (v - lo) / (hi - lo)) * ih;
  const show = (v: number) => (signedValues ? `${signedYen(v)}円` : `¥${yen(Math.round(v))}`);

  const years = dates[0].slice(0, 4) !== thisYear || dates[n - 1].slice(0, 4) !== thisYear;
  const pill = `${dayLabel(dates[at], years)} ${show(values[at])}`;
  const pillW = pill.length * 7 + 14;
  const pillX = Math.max(PAD.left, Math.min(PAD.left + iw - pillW, x(at) - pillW / 2));

  const days = [...new Set(marks.map((m) => m.i))];
  // 1 日の幅が狭い（6ヶ月・1年）ときは、重なって読めないので三角を小さくする
  const small = iw / Math.max(1, n - 1) < 3.5;
  const pick = (e: React.PointerEvent<SVGSVGElement>, snap: boolean) => {
    const r = e.currentTarget.getBoundingClientRect();
    const px = e.clientX - r.left;
    if (snap && days.length) {
      const near = days.reduce((a, b) => (Math.abs(x(b) - px) < Math.abs(x(a) - px) ? b : a));
      if (Math.abs(x(near) - px) <= 12) return onSel(near);
    }
    onSel(Math.max(0, Math.min(n - 1, Math.round(((px - PAD.left) / iw) * (n - 1)))));
  };
  const xl = [0, Math.floor((n - 1) / 2), n - 1];

  return (
    <div className="chart" ref={ref}>
      <div className="chart-readout" aria-live="polite">
        <span className="chart-date">{years ? `${dates[at].slice(0, 4)}/` : ''}{dateJa(dates[at])}</span>
        <span className="chart-val">
          <i className="key key-main" aria-hidden />
          <span className="muted">{label}</span> <strong>{show(values[at])}</strong>
        </span>
      </div>
      <svg
        width={width}
        height={height}
        role="img"
        aria-label={`${label}の推移。売買 ${marks.length} 件の目印つき`}
        onPointerMove={(e) => (e.pointerType === 'mouse' && !e.buttons ? undefined : pick(e, false))}
        onPointerDown={(e) => pick(e, true)}
        style={{ touchAction: 'pan-y' }}
      >
        {ticks.map((t) => (
          <g key={t}>
            <line x1={PAD.left} x2={PAD.left + iw} y1={y(t)} y2={y(t)} className={t === 0 ? 'axis-zero' : 'grid'} />
            <text x={PAD.left - 6} y={y(t) + 4} className="tick" textAnchor="end">
              {man(t, step)}
            </text>
          </g>
        ))}
        {xl.map((i, k) => (
          <text key={k} x={x(i)} y={height - 6} className="tick" textAnchor={k === 0 ? 'start' : k === 2 ? 'end' : 'middle'}>
            {dayLabel(dates[i], years)}
          </text>
        ))}
        <path d={values.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join('')} className="line line-main" />
        {sel != null && (
          <g className="price-pill">
            <line x1={x(at)} x2={x(at)} y1={PAD.top} y2={PAD.top + ih} className="crosshair" />
            <rect x={pillX} y={2} width={pillW} height={18} rx={5} />
            <text x={pillX + pillW / 2} y={15} textAnchor="middle">
              {pill}
            </text>
          </g>
        )}
        <circle cx={x(at)} cy={y(values[at])} r={4} className="dot dot-main" />
        {days.map((i) => {
          const here = marks.filter((m) => m.i === i);
          const buy = here.some((m) => m.side === 'buy');
          const sell = here.some((m) => m.side === 'sell');
          // 買いは線の下、売りは線の上。端からはみ出さないように止める
          const half = sel === i ? 6 : small ? 3 : 4.5;
          const yb = Math.min(PAD.top + ih - half * 1.6, y(values[i]) + 7);
          const ys = Math.max(PAD.top + half * 1.6, y(values[i]) - 7);
          return (
            <g key={i} className="tm">
              {buy && <path className="tm-buy" d={triPath(x(i), yb, 'buy', half)} />}
              {sell && <path className="tm-sell" d={triPath(x(i), ys, 'sell', half)} />}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

/** 角の丸い小さな三角。買いは上向き（線の下）、売りは下向き（線の上）。(x, y) は線に近い側の先端 */
function triPath(x: number, y: number, side: 'buy' | 'sell', half: number): string {
  const h = half * 1.6 * (side === 'buy' ? 1 : -1);
  return `M${x},${y}L${x + half},${y + h}L${x - half},${y + h}Z`;
}

/** 一覧・凡例用の三角と「買い／売り」 */
function SideTag({ side }: { side: 'buy' | 'sell' }) {
  return (
    <span className={`tm-tag tm-${side}`}>
      <svg width={12} height={12} aria-hidden>
        <path d={triPath(6, side === 'buy' ? 2.5 : 9.5, side, 4.2)} />
      </svg>
      {side === 'buy' ? '買い' : '売り'}
    </span>
  );
}

/** 全期間の小さな線。明るい枠がいま見ている範囲で、左右になぞると動く */
function Scrubber({ values, days, back, onBack, label }: { values: number[]; days: number; back: number; onBack: (b: number) => void; label: string }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const grab = useRef<{ px: number; back: number } | null>(null);
  const h = 44;
  const n = values.length;
  const max = n - 1 - days;
  const lo = Math.min(...values);
  const span = Math.max(...values) - lo || 1;
  const x = (i: number) => (i / (n - 1)) * width;
  const y = (v: number) => 6 + (1 - (v - lo) / span) * (h - 12);
  const right = n - 1 - back;
  const left = right - days;
  // 枠が細すぎると持てないので、見た目の幅は最低 20
  const w = Math.max(20, x(right) - x(left));
  const wx = Math.max(0, Math.min(width - w, (x(left) + x(right)) / 2 - w / 2));
  const clamp = (b: number) => Math.max(0, Math.min(max, Math.round(b)));

  return (
    <div className="scrub" ref={ref}>
      <svg
        width={width}
        height={h}
        role="slider"
        tabIndex={0}
        aria-label="見る範囲"
        aria-valuemin={0}
        aria-valuemax={max}
        aria-valuenow={max - back}
        aria-valuetext={label}
        style={{ touchAction: 'none' }}
        onKeyDown={(e) => {
          if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
          e.preventDefault();
          onBack(clamp(back + (e.key === 'ArrowLeft' ? 1 : -1)));
        }}
        onPointerDown={(e) => {
          const px = e.clientX - e.currentTarget.getBoundingClientRect().left;
          e.currentTarget.setPointerCapture(e.pointerId);
          let b = back;
          // 枠の外を押したら、そこが真ん中になるように飛ぶ
          if (px < wx - 8 || px > wx + w + 8) {
            b = clamp(n - 1 - ((px / width) * (n - 1) + days / 2));
            onBack(b);
          }
          grab.current = { px, back: b };
        }}
        onPointerMove={(e) => {
          if (!grab.current) return;
          const px = e.clientX - e.currentTarget.getBoundingClientRect().left;
          onBack(clamp(grab.current.back - ((px - grab.current.px) / width) * (n - 1)));
        }}
        onPointerUp={() => (grab.current = null)}
        onPointerCancel={() => (grab.current = null)}
      >
        <path d={values.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join('')} className="scrub-line" />
        <rect x={wx + 1} y={1} width={Math.max(1, w - 2)} height={h - 2} rx={6} className="scrub-win" />
      </svg>
    </div>
  );
}

function MarkRow({ m, nav }: { m: TradeMark; nav: Nav }) {
  return (
    <button type="button" className="tm-row" onClick={() => m.code && nav.open({ kind: 'stock', code: m.code })}>
      <SideTag side={m.side} />
      <span className="tm-name">
        {m.name}
        <span className="muted num">
          {' '}
          {dayLabel(m.date, m.date.slice(0, 4) !== String(new Date().getFullYear()))}・{yen(m.qty)}株 ¥{yen(m.price, m.price % 1 ? 1 : 0)}
        </span>
      </span>
      {m.pl != null && (
        <span className="pct num" data-dir={dir(m.pl)}>
          {signedYen(m.pl)}
        </span>
      )}
    </button>
  );
}

/** 自分の売買だけの資産の推移（個別株＋預り金）。入金や投信の積立では動かない */
export function AssetTrendCard({ d, nav }: { d: Latest; nav: Nav }) {
  const trades = useLiveQuery(() => db.trades.toArray(), []);
  const per = usePeriod();
  const [cash, setCash] = useState<CashNote | null>(loadCash);
  const [edit, setEdit] = useState<string | null>(null);
  const [err, setErr] = useState('');
  /** 最新から何営業日さかのぼって見ているか */
  const [backRaw, setBack] = useState(0);
  /** 選んだ日（YYYY-MM-DD） */
  const [sel, setSel] = useState<string | null>(null);
  const [list, setList] = useState(false);
  const [full, setFull] = useState(false);
  const hist = useHistory(d.asof);
  const t = useMemo(() => (trades ? assetTrend(trades, d, hist ?? null) : null), [trades, d, hist]);
  if (!trades || !t || t.dates.length < 2) return null;

  const now = cash ? cashNow(cash, trades) : null;
  const pnlEnd = t.pnl[t.pnl.length - 1];
  const totalEnd = now == null ? null : now + t.value;
  const n = t.dates.length;
  const span = full ? n - 1 : Math.min(n - 1, chartDays(per));
  // 残りがわずか（1年など）なら動かす意味がないので、いつも最新
  const canSlide = n - 1 - span > span * 0.1;
  const back = canSlide ? Math.min(backRaw, n - 1 - span) : 0;
  const right = n - 1 - back;
  const start = right - span;
  const all = totalEnd == null ? t.pnl : t.pnl.map((v) => totalEnd - (pnlEnd - v));
  const dates = t.dates.slice(start, right + 1);
  const values = all.slice(start, right + 1);
  const marks = t.marks.filter((m) => m.i >= start && m.i <= right);
  // 1 日のチャートは線にならないので 5 日ぶん描くが、増減は選んだ期間で出す
  const from = full ? 0 : Math.max(0, right - Number(per));
  const diff = t.pnl[right] - t.pnl[from];
  const baseTotal = totalEnd == null ? null : all[from];
  const thisYear = d.asof.slice(0, 4);
  const years = dates[0].slice(0, 4) !== thisYear;
  const rangeText = `${dayLabel(dates[0], years)}〜${dayLabel(dates[dates.length - 1], years)}`;
  const selAt = sel ? t.dates.indexOf(sel) : -1;
  const selIn = selAt >= start && selAt <= right ? selAt - start : null;
  const picked = selIn == null ? [] : marks.filter((m) => m.i === selAt);

  const save = () => {
    const v = Number((edit ?? '').normalize('NFKC').replace(/[,\s¥円]/g, ''));
    if (!(edit ?? '').trim() || !Number.isFinite(v) || v < 0) {
      setErr('0 以上の金額を数字で入れてください');
      return;
    }
    const c = { amount: Math.round(v), at: Date.now() };
    if (!saveCash(c)) {
      setErr('この端末に保存できませんでした');
      return;
    }
    setCash(c);
    setEdit(null);
    setErr('');
  };

  return (
    <Card
      title="売買だけの資産推移"
      action={
        <button
          type="button"
          className="link-btn"
          onClick={() => {
            setErr('');
            setEdit(edit == null ? (now == null ? '' : String(Math.round(now))) : null);
          }}
        >
          {edit != null ? 'やめる' : cash ? '預り金を直す' : '＋ 預り金'}
        </button>
      }
    >
      {edit != null && (
        <form
          className="cash-form"
          onSubmit={(e) => {
            e.preventDefault();
            save();
          }}
        >
          <label htmlFor="cash-in">いまの預り金（円）</label>
          <div>
            <input id="cash-in" inputMode="numeric" autoComplete="off" value={edit} onChange={(e) => setEdit(e.target.value)} placeholder="例: 500000" />
            <button type="submit" className="btn">
              保存
            </button>
          </div>
          {err && <p className="small warn-text">{err}</p>}
          <p className="note">証券口座に置いてある現金。この端末だけに保存。あとから記録した売買ぶんは自動で足し引きします。</p>
        </form>
      )}
      <div className="at-head">
        <div>
          <div className="k">{totalEnd == null ? '累計の損益（確定＋含み）' : '個別株＋預り金'}</div>
          <div className="v num">{totalEnd == null ? `${signedYen(pnlEnd)}円` : `¥${yen(Math.round(totalEnd))}`}</div>
          {now != null && (
            <div className="sub num">
              株 ¥{yen(Math.round(t.value))}・預り金 ¥{yen(Math.round(now))}
            </div>
          )}
        </div>
        <div className="at-diff">
          <div className="k">{full ? '全期間' : back ? rangeText : PERIOD_LABEL[per]}の増減</div>
          <div className="v num">
            <span className="pct" data-dir={dir(diff)}>
              {signedYen(diff)}
            </span>
          </div>
          {baseTotal != null && baseTotal > 0 && <Pct v={diff / baseTotal} />}
        </div>
      </div>
      <YenChart
        dates={dates}
        values={values}
        marks={marks.map((m) => ({ ...m, i: m.i - start }))}
        label={totalEnd == null ? '累計の損益' : '個別株＋預り金'}
        signedValues={totalEnd == null}
        thisYear={thisYear}
        sel={selIn}
        onSel={(i) => setSel(dates[i])}
      />
      {canSlide && <Scrubber values={all} days={span} back={back} onBack={setBack} label={rangeText} />}
      <div className="scrub-cap">
        <span className="num">{canSlide ? `◀ なぞって移動 ▶　${rangeText}` : rangeText}</span>
        <span>
          {back > 0 && (
            <button type="button" className="link-btn" onClick={() => setBack(0)}>
              最新へ
            </button>
          )}
          <button type="button" className="link-btn" onClick={() => setFull(!full)}>
            {full ? `${PERIOD_LABEL[per]}に戻す` : '全期間'}
          </button>
        </span>
      </div>
      {hist === undefined && <p className="note">1 年より前を読み込み中…</p>}
      {hist === null && <p className="note">1 年より前の株価を読めなかったので、直近 1 年だけ表示しています。</p>}
      {picked.length > 0 && (
        <div className="tm-picked">
          {picked.map((m, i) => (
            <MarkRow key={i} m={m} nav={nav} />
          ))}
        </div>
      )}
      {marks.length > 0 && (
        <p className="tm-key">
          <SideTag side="buy" />
          <SideTag side="sell" />
          <span>押すと中身が出ます</span>
        </p>
      )}
      {marks.length > 0 ? (
        <button type="button" className="link-btn tm-toggle" onClick={() => setList(!list)}>
          {list ? '一覧を閉じる' : `この範囲の売買 ${marks.length} 件を見る`}
        </button>
      ) : (
        <p className="note">この範囲に売買はありません。</p>
      )}
      {list && marks.length > 0 && (
        <div className="tm-list">
          {[...marks].reverse().map((m, i) => (
            <MarkRow key={i} m={m} nav={nav} />
          ))}
        </div>
      )}
      <p className="note">
        入金・出金や投信の積立では動きません（いまの金額から売買の損益だけをさかのぼって計算）。手数料・税・配当は含みません。
        {t.estimated.length > 0 && <> 株価の履歴がない {t.estimated.length} 銘柄は、持っていた間を買値と売値の直線でつないだ目安です。</>}
      </p>
    </Card>
  );
}
