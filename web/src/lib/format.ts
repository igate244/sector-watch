import type { Horizon, SignalLabel } from './data';
import { isMarketClosed } from './holiday';

export const HORIZON_LABEL: Record<Horizon, string> = { '1': '1日', '5': '5日', '20': '1ヶ月', '60': '3ヶ月' };

export const SIGNAL_LABEL: Record<SignalLabel, string> = {
  buy: '買い候補',
  caution: '要注意',
  rise: '初動候補',
  watch: '様子見',
  none: '',
};

/** 騰落率。符号と ▲▼ を必ず付ける（色だけで上下を伝えない） */
export function pct(x: number | null | undefined, digits = 1): string {
  if (x == null || Number.isNaN(x)) return '—';
  const v = x * 100;
  if (Math.abs(v) < 0.05 && digits <= 1) return '±0.0%';
  return `${v > 0 ? '▲' : '▼'}${Math.abs(v).toFixed(digits)}%`;
}

/** 符号つき（▲▼なし）。要因分解の細かい数字に使う */
export function signed(x: number | null | undefined, digits = 1): string {
  if (x == null || Number.isNaN(x)) return '—';
  const v = x * 100;
  return `${v >= 0 ? '+' : '−'}${Math.abs(v).toFixed(digits)}%`;
}

/** 上昇・下落の向き。CSS の data-dir に使う */
export function dir(x: number | null | undefined): 'up' | 'down' | 'flat' {
  if (x == null || Math.abs(x) < 0.0005) return 'flat';
  return x > 0 ? 'up' : 'down';
}

export function yen(x: number | null | undefined, digits = 0): string {
  if (x == null || Number.isNaN(x)) return '—';
  return x.toLocaleString('ja-JP', { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function signedYen(x: number): string {
  return `${x >= 0 ? '+' : '−'}${Math.abs(Math.round(x)).toLocaleString('ja-JP')}`;
}

const WD = ['日', '月', '火', '水', '木', '金', '土'];

export function dateJa(iso: string): string {
  const d = new Date(`${iso.slice(0, 10)}T00:00:00+09:00`);
  return `${d.getMonth() + 1}/${d.getDate()}(${WD[d.getDay()]})`;
}

export function timeJa(iso: string): string {
  const m = iso.match(/T(\d{2}):(\d{2})/);
  return m ? `${m[1]}:${m[2]}` : '';
}

/** 日本時間の今日（YYYY-MM-DD） */
export const jstDay = (ms = Date.now()) => new Date(ms + 9 * 3600_000).toISOString().slice(0, 10);

/** チャートの縦軸の目盛り。刻みが 1% より細かいときは小数も出す（丸めると同じ数字が並ぶため） */
export function tickPct(t: number, step: number): string {
  const s = Math.abs(step * 100);
  const nd = Math.abs(s - Math.round(s)) < 1e-6 ? 0 : Math.abs(s * 10 - Math.round(s * 10)) < 1e-6 ? 1 : 2;
  return `${(Math.abs(t) < 1e-9 ? 0 : t * 100).toFixed(nd)}%`;
}

/** 終値の日付のあと、大引けを何回過ぎたか（土日・祝日・年末年始は数えない） */
export function businessDaysSince(iso: string, now = new Date()): number {
  const d = new Date(`${iso}T15:30:00+09:00`);
  let n = 0;
  const cur = new Date(d);
  while (cur < now) {
    cur.setDate(cur.getDate() + 1);
    if (cur > now) break;
    if (!isMarketClosed(cur)) n++;
  }
  return n;
}
