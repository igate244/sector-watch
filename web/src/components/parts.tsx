import type { DataState, Latest, Stock } from '../lib/data';
import { HORIZONS } from '../lib/data';
import { decOf, retOf, usePeriod, type Period } from '../lib/period';
import { businessDaysSince, dateJa, dir, HORIZON_LABEL, signed, timeJa } from '../lib/format';
import { earningsAhead, earningsText, nextEarnings } from '../lib/earnings';
import { Chg, DecompInline, Pct, SignalBadge } from './ui';

/** データの鮮度。古い値を最新と見間違えないよう、常に画面の上に出す */
export function Freshness({ state }: { state: DataState }) {
  const d = state.data;
  if (!d) return null;
  const late = businessDaysSince(d.asof);
  const midday = d.session === 'midday';
  const st = state.offline ? 'offline' : late >= 2 ? 'late' : midday ? 'midday' : 'ok';
  return (
    <div className="freshness" role="status" data-state={st}>
      <i className="dot-status" aria-hidden />
      <span>
        <span className="num">{dateJa(d.asof)}</span> {midday ? '前場・途中' : '終値'}
      </span>
      <span className="muted">· {timeJa(d.generated_at)} 計算</span>
      {state.offline && <span className="warn-text">· オフライン（前回の結果）</span>}
      {!state.offline && late >= 2 && <span className="warn-text">· 更新が止まっているかも</span>}
      <button type="button" className="link-btn" onClick={state.reload} disabled={state.loading}>
        {state.loading ? '読込中…' : '再読込'}
      </button>
    </div>
  );
}

export function Loading({ state }: { state: DataState }) {
  if (state.data) return null;
  if (state.error)
    return (
      <div className="card">
        <p>{state.error}</p>
        <p className="muted small">
          初回の計算がまだ終わっていないか、ネットに繋がっていません。
        </p>
        <button type="button" className="btn" onClick={state.reload}>
          もう一度読む
        </button>
      </div>
    );
  return <p className="empty">読み込み中…</p>;
}

/** 厳選の印。市場が下げていないのに業種だけで下げたものは成績が悪かったので、薄くして分ける */
function StrictTag({ s }: { s: Stock }) {
  const sectorOnly = (s.dec['20']?.m ?? -1) > -0.01;
  return (
    <span className="strict-tag" data-weak={sectorOnly}>
      {sectorOnly ? '厳選・業種安' : '厳選'}
    </span>
  );
}

export function StockRow({
  s,
  p,
  onOpen,
  showSector,
  held = false,
  mine = false,
  pinned,
  rank,
  compact,
}: {
  s: Stock;
  /** 期間（省略時はアプリ全体の期間） */
  p?: Period;
  onOpen: () => void;
  showSector?: boolean;
  held?: boolean;
  /** 保有株だけの一覧（「保有」の印は出さず、決算の近さだけ保有として見る） */
  mine?: boolean;
  /** ピン留めしている（名前の横に ★） */
  pinned?: boolean;
  /** ランキングの順位（付けると左に番号と値上がり幅を出す） */
  rank?: number;
  /** 内訳の行を出さず 2 行に詰める */
  compact?: boolean;
}) {
  const global = usePeriod();
  const per = p ?? global;
  const d = decOf(s, per);
  const r = retOf(s, per);
  return (
    <button type="button" className="row" onClick={onOpen}>
      <span className="row-main">
        <span className="row-title">
          {rank != null && <span className="rank">{rank}</span>}
          <span className="row-name">{s.name}</span>
          {pinned && <span className="pin-tag" aria-label="ピン留め">★</span>}
          {s.signal.strict && <StrictTag s={s} />}
          {held && <span className="held-tag">保有</span>}
          <EarningsSoon s={s} held={held || mine} />
        </span>
        <span className="row-sub">
          <span className="num">{s.code}</span>
          {showSector && <span>{s.sector}</span>}
          <span className="num">¥{s.last.toLocaleString('ja-JP')}</span>
          {rank != null && r != null && (
            <span className="pct num" data-dir={dir(r)}>
              {r >= 0 ? '+' : '−'}¥{Math.abs(Math.round(s.last - s.last / (1 + r))).toLocaleString('ja-JP')}
            </span>
          )}
          <SignalBadge label={s.signal.label} days={s.signal.days} capped={s.signal.capped} />
        </span>
        <EarningsLine s={s} held={held || mine} />
        {compact ? null : s.signal.label === 'rise' && s.rise && rank == null ? (
          <span className="hits">
            {s.rise.hits.map((x, i) => (
              <span key={x} className={i < 2 ? 'hit-main' : ''}>
                {x}
              </span>
            ))}
          </span>
        ) : (
          per !== '1' && <DecompInline d={d} />
        )}
      </span>
      <span className="row-side">
        <Chg v={r} />
      </span>
    </button>
  );
}

/**
 * セクターの温度表。1 行目は日経平均そのもの、2 行目以降は「日経平均との差」。
 * 色は向きと大きさ（赤＝日経より強い、青＝日経より弱い）。数字も必ず出す。
 */
export function HeatTable({ d, onOpen }: { d: Latest; onOpen: (name: string) => void }) {
  const n = d.market.n225.ret;
  const rows = d.sectors
    .map((s) => ({ s, rel: Object.fromEntries(HORIZONS.map((h) => [h, s.dec[h] && n[h] != null ? s.dec[h]!.r - n[h]! : null])) }))
    .sort((a, b) => (a.rel['20'] ?? 0) - (b.rel['20'] ?? 0));
  const cell = (v: number | null, key: string) => {
    const a = v == null ? 0 : Math.min(1, Math.abs(v) / 0.12);
    return (
      <td
        key={key}
        className="heat"
        data-dir={v == null ? 'flat' : v > 0 ? 'up' : 'down'}
        data-strong={a > 0.7}
        style={{ ['--a' as string]: `${Math.round(a * 85)}%` }}
      >
        {signed(v)}
      </td>
    );
  };
  return (
    <div className="table-wrap">
      <table className="heat-table">
        <thead>
          <tr>
            <th scope="col">セクター</th>
            {HORIZONS.map((h) => (
              <th scope="col" key={h}>
                {HORIZON_LABEL[h]}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          <tr className="heat-market">
            <th scope="row">日経平均</th>
            {HORIZONS.map((h) => (
              <td key={h}>
                <Pct v={n[h]} />
              </td>
            ))}
          </tr>
          {rows.map(({ s, rel }) => (
            <tr key={s.name} onClick={() => onOpen(s.name)} className="clickable">
              <th scope="row">{s.name}</th>
              {HORIZONS.map((h) => cell(rel[h], h))}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="note" style={{ marginTop: 6 }}>2 行目からは日経平均との差。20 日の弱い順。タップで開く。</p>
    </div>
  );
}

/** 決算が近い銘柄の行。保有と買い候補は「またぐと危ない」ので 1 行使って目立たせ、未発表の目安でも出す */
export function EarningsLine({ s, held = false }: { s: Stock; held?: boolean }) {
  const e = earningsAhead(s, held);
  if (!e) return null;
  return (
    <span className="earn-line num">
      <span aria-hidden>⏰</span> {earningsText(e)}
    </span>
  );
}

/** それ以外の銘柄は、日付が決まっていて 7 日以内のときだけ名前の横に小さく */
function EarningsSoon({ s, held }: { s: Stock; held: boolean }) {
  const e = nextEarnings(s);
  if (!e || e.est || e.days > 7 || earningsAhead(s, held)) return null;
  return <span className="earn-tag">決算 {Number(e.date.slice(5, 7))}/{Number(e.date.slice(8, 10))}</span>;
}
