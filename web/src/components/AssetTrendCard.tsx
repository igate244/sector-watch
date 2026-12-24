import { useLiveQuery } from 'dexie-react-hooks';
import { useMemo, useState } from 'react';
import { assetTrend, cashNow, loadCash, saveCash, type CashNote } from '../lib/assetTrend';
import type { Latest } from '../lib/data';
import { db } from '../lib/db';
import { dateJa, dir, signedYen, yen } from '../lib/format';
import { chartDays, PERIOD_LABEL, usePeriod } from '../lib/period';
import { mdLabel, niceStep, useWidth } from './LineChart';
import { Card, Pct } from './ui';

const PAD = { top: 24, right: 12, bottom: 22, left: 48 };

/** 目盛り用に「万円」へ短くする */
function man(v: number, step: number): string {
  if (v === 0) return '0';
  const digits = step < 10000 ? 1 : 0;
  return `${(v / 10000).toFixed(digits).replace('-', '−')}万`;
}

/** 円の 1 本線チャート。触れた日の値は上の欄と縦線の上に出す */
function YenChart({ dates, values, label, signedValues }: { dates: string[]; values: number[]; label: string; signedValues: boolean }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const height = 190;
  const n = values.length;
  const at = hover != null && hover < n ? hover : n - 1;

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

  const pill = `${mdLabel(dates[at])} ${show(values[at])}`;
  const pillW = pill.length * 7 + 14;
  const pillX = Math.max(PAD.left, Math.min(PAD.left + iw - pillW, x(at) - pillW / 2));
  const onMove = (e: React.PointerEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const i = Math.round(((e.clientX - r.left - PAD.left) / iw) * (n - 1));
    setHover(Math.max(0, Math.min(n - 1, i)));
  };
  const xl = [0, Math.floor((n - 1) / 2), n - 1];

  return (
    <div className="chart" ref={ref}>
      <div className="chart-readout" aria-live="polite">
        <span className="chart-date">{dateJa(dates[at])}</span>
        <span className="chart-val">
          <i className="key key-main" aria-hidden />
          <span className="muted">{label}</span> <strong>{show(values[at])}</strong>
        </span>
      </div>
      <svg
        width={width}
        height={height}
        role="img"
        aria-label={`${label}の推移`}
        onPointerMove={onMove}
        onPointerDown={onMove}
        onPointerLeave={() => setHover(null)}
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
            {mdLabel(dates[i])}
          </text>
        ))}
        <path d={values.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join('')} className="line line-main" />
        {hover != null && (
          <g className="price-pill">
            <line x1={x(at)} x2={x(at)} y1={PAD.top} y2={PAD.top + ih} className="crosshair" />
            <rect x={pillX} y={2} width={pillW} height={18} rx={5} />
            <text x={pillX + pillW / 2} y={15} textAnchor="middle">
              {pill}
            </text>
          </g>
        )}
        <circle cx={x(at)} cy={y(values[at])} r={4} className="dot dot-main" />
      </svg>
    </div>
  );
}

/** 自分の売買だけの資産の推移（個別株＋預り金）。入金や投信の積立では動かない */
export function AssetTrendCard({ d }: { d: Latest }) {
  const trades = useLiveQuery(() => db.trades.toArray(), []);
  const per = usePeriod();
  const [cash, setCash] = useState<CashNote | null>(loadCash);
  const [edit, setEdit] = useState<string | null>(null);
  const [err, setErr] = useState('');
  const t = useMemo(() => (trades ? assetTrend(trades, d) : null), [trades, d]);
  if (!trades || !t || t.dates.length < 2) return null;

  const now = cash ? cashNow(cash, trades) : null;
  const pnlEnd = t.pnl[t.pnl.length - 1];
  const totalEnd = now == null ? null : now + t.value;
  const start = Math.max(0, t.dates.length - 1 - chartDays(per));
  const dates = t.dates.slice(start);
  const pnl = t.pnl.slice(start);
  const values = totalEnd == null ? pnl : pnl.map((v) => totalEnd - (pnlEnd - v));
  // 1 日のチャートは線にならないので 5 日ぶん描くが、増減は選んだ期間で出す
  const base = t.pnl[Math.max(0, t.pnl.length - 1 - Number(per))];
  const diff = pnlEnd - base;
  const baseTotal = totalEnd == null ? null : totalEnd - diff;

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
          <div className="k">{PERIOD_LABEL[per]}の増減</div>
          <div className="v num">
            <span className="pct" data-dir={dir(diff)}>
              {signedYen(diff)}
            </span>
          </div>
          {baseTotal != null && baseTotal > 0 && <Pct v={diff / baseTotal} />}
        </div>
      </div>
      <YenChart dates={dates} values={values} label={totalEnd == null ? '累計の損益' : '個別株＋預り金'} signedValues={totalEnd == null} />
      <p className="note">
        入金・出金や投信の積立では動きません（いまの金額から売買の損益だけをさかのぼって計算）。手数料・税・配当は含みません。
        {t.estimated.length > 0 && <> 株価の履歴がない {t.estimated.length} 銘柄は、持っていた間を買値と売値の直線でつないだ目安です。</>}
      </p>
    </Card>
  );
}
