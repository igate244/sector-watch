import type { Stock } from './data';

export interface NextEarnings {
  /** 今日から何日後か（0＝今日） */
  days: number;
  date: string;
  /** 前回から約 3 ヶ月後の目安（日付はまだ発表されていない） */
  est: boolean;
}

/** 保有は 7 日前から、買い候補は 10 営業日ほど持つ前提なので 14 日前から知らせる */
export const HELD_DAYS = 7;
export const BUY_DAYS = 14;

/** 次の決算（今日より前なら null） */
export function nextEarnings(s: Stock, now = new Date()): NextEarnings | null {
  const e = s.earnings;
  if (!e?.next) return null;
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const days = Math.round((new Date(e.next + 'T00:00:00').getTime() - today) / 86400000);
  return days < 0 ? null : { days, date: e.next, est: Boolean(e.next_est) };
}

/** 決算をまたぎそうなら返す（保有か買い候補で、決算が近いもの） */
export function earningsAhead(s: Stock, held: boolean): NextEarnings | null {
  const e = nextEarnings(s);
  if (!e) return null;
  const limit = s.signal.label === 'buy' ? BUY_DAYS : held ? HELD_DAYS : -1;
  return e.days <= limit ? e : null;
}

const md = (iso: string) => `${Number(iso.slice(5, 7))}/${Number(iso.slice(8, 10))}`;

/** 例: 決算 今日 ／ 決算まで3日 ／ 決算 1/8ごろ */
export function earningsText(e: NextEarnings): string {
  if (e.est) return `決算 ${md(e.date)}ごろ`;
  return e.days === 0 ? '決算 今日' : e.days === 1 ? '決算 明日' : `決算まで${e.days}日`;
}
