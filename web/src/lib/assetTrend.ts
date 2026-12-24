import type { Trade } from './db';
import type { Latest } from './data';

/**
 * 「自分の売買だけ」の資産の推移（端末内で計算。外には送らない）。
 *
 * 損益(日) ＝ その日までの確定損益 ＋ その日に持っていた株の含み損益
 * 総資産(日) ＝ いまの総資産（株＋預り金） −（いまの損益 − その日の損益）
 *
 * 総資産を損益から逆算するので、過去に入金・出金があっても線は動かない。動くのは売買と株価の結果だけ。
 * 手数料・税・配当は含まない。
 */

/** 預り金（証券口座に置いてある現金）。入れた時点の金額と時刻 */
export interface CashNote {
  amount: number;
  /** 入れた時刻（ミリ秒） */
  at: number;
}

const CASH_KEY = 'sw.cash';

export function loadCash(): CashNote | null {
  try {
    const v = JSON.parse(localStorage.getItem(CASH_KEY) ?? 'null') as CashNote | null;
    return v && Number.isFinite(v.amount) && Number.isFinite(v.at) ? v : null;
  } catch {
    return null;
  }
}

export function saveCash(c: CashNote | null): boolean {
  try {
    if (c) localStorage.setItem(CASH_KEY, JSON.stringify(c));
    else localStorage.removeItem(CASH_KEY);
    return true;
  } catch {
    return false;
  }
}

/** 端末の時刻（ミリ秒）→ 日本時間の YYYY-MM-DD */
const jstDate = (ms: number) => new Date(ms + 9 * 3600e3).toISOString().slice(0, 10);

/** 預り金を入れたあとに記録された売買ぶんを足し引きした、いまの預り金 */
export function cashNow(c: CashNote, trades: Trade[]): number {
  const day = jstDate(c.at);
  let v = c.amount;
  for (const t of trades) {
    if (t.date > day || (t.date === day && t.createdAt > c.at)) v += (t.side === 'sell' ? 1 : -1) * t.price * t.qty;
  }
  return v;
}

/** グラフの目印にする売買 1 件 */
export interface TradeMark {
  /** dates の何番目か（休日の記録は次の営業日、終値のまだない日は最後の日） */
  i: number;
  date: string;
  code: string;
  name: string;
  side: 'buy' | 'sell';
  price: number;
  qty: number;
  /** 売りの確定損益（買いは null） */
  pl: number | null;
}

export interface AssetTrend {
  marks: TradeMark[];
  dates: string[];
  /** 確定＋含みの損益（円） */
  pnl: number[];
  /** いま持っている株の評価額（円。株価のない銘柄は取得額） */
  value: number;
  /** 株価の履歴がなく、買値と売値の間を直線でつないだ銘柄 */
  estimated: string[];
}

/**
 * 株式分割の補正。株価の履歴は分割後にそろえてあるが、売買の記録は当時の値段のまま。
 * 約定単価 ÷ その日の終値 が大きくずれていたら、近い分割比率を返す（ずれていなければ 1）。
 */
function splitFactor(ratio: number): number {
  if (ratio > 0.7 && ratio < 1.4) return 1;
  const up = ratio >= 1 ? ratio : 1 / ratio;
  const near = [1.5, 2, 3, 4, 5, 10, 20, 25].find((k) => Math.abs(up / k - 1) < 0.15);
  if (!near) return 1;
  return ratio >= 1 ? near : 1 / near;
}

const dayNum = (s: string) => Date.parse(`${s}T00:00:00Z`) / 86400000;

export function assetTrend(trades: Trade[], d: Latest): AssetTrend | null {
  const dates = d.dates;
  const n = dates.length;
  if (!trades.length || !n) return null;
  const last = dates[n - 1];
  const by = new Map(d.stocks.map((s) => [s.code, s]));

  const groups = new Map<string, Trade[]>();
  for (const t of trades) {
    const k = t.code || `name:${t.name}`;
    groups.set(k, [...(groups.get(k) ?? []), t]);
  }

  const pnl = new Array<number>(n).fill(0);
  const estimated = new Set<string>();
  const marks: TradeMark[] = [];
  let value = 0;

  for (const raw of groups.values()) {
    const list = [...raw].sort((a, b) => a.date.localeCompare(b.date) || (a.side === 'buy' ? -1 : 1));
    const s = by.get(list[0].code);
    const idxOf = (date: string) => dates.indexOf(date);

    let factor = 1;
    if (s) {
      for (const t of list) {
        const i = idxOf(t.date);
        const c = i >= 0 ? s.series[i] : null;
        if (c) {
          factor = splitFactor(t.price / c);
          break;
        }
      }
    }

    /** その日の株価。履歴があれば終値、なければ前後の約定単価を直線でつなぐ */
    let lastClose: number | null = null;
    const priceAt = (i: number, avg: number): number => {
      if (s) {
        const c = s.series[i];
        if (c != null) lastClose = c * factor;
        if (lastClose != null) return lastClose;
      }
      const day = dates[i];
      const prev = [...list].reverse().find((t) => t.date <= day);
      const next = list.find((t) => t.date > day);
      if (!prev) return avg;
      if (!next) return s ? s.last * factor : avg;
      const a = dayNum(prev.date);
      const b = dayNum(next.date);
      return prev.price + ((next.price - prev.price) * (dayNum(day) - a)) / (b - a);
    };

    let qty = 0;
    let avg = 0;
    let realized = 0;
    let p = 0;
    for (let i = 0; i < n; i++) {
      // 最後の日には、それより後の約定（まだ終値のない日の売買）も入れて「いま」にそろえる
      while (p < list.length && (i === n - 1 || list[p].date <= dates[i])) {
        const t = list[p++];
        let pl: number | null = null;
        if (t.side === 'buy') {
          avg = (avg * qty + t.price * t.qty) / (qty + t.qty);
          qty += t.qty;
        } else {
          const q = Math.min(qty, t.qty);
          pl = q > 0 ? (t.price - avg) * q : null;
          realized += pl ?? 0;
          qty -= q;
          if (qty === 0) avg = 0;
        }
        // グラフの範囲より前の売買は目印にしない
        if (t.date >= dates[0]) marks.push({ i, date: t.date, code: t.code, name: t.name, side: t.side, price: t.price, qty: t.qty, pl });
      }
      let open = 0;
      if (qty > 0) {
        const px = priceAt(i, avg);
        open = (px - avg) * qty;
        if (!s) estimated.add(list[0].name);
        if (i === n - 1) value += px * qty;
      }
      pnl[i] += realized + open;
    }
  }

  // 記録の始まりより前は 0 が続くだけなので落とす
  const first = trades.reduce((a, t) => (t.date < a ? t.date : a), last);
  const start = Math.max(0, dates.findIndex((x) => x >= first) - 1);
  const shifted = marks.map((m) => ({ ...m, i: m.i - start })).sort((a, b) => a.i - b.i || a.date.localeCompare(b.date));
  return { marks: shifted, dates: dates.slice(start), pnl: pnl.slice(start), value, estimated: [...estimated] };
}
