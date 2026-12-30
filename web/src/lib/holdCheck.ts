import type { Latest, PickView, Stock } from './data';
import { signed } from './format';
import { DEFAULT_STOP, stopLabel } from './stops';

/** 下げが全体のせいでも、ここまで下げたら見直す（塩漬けを防ぐ最後のライン） */
export const FINAL_STOP = -0.25;

/**
 * 保有銘柄の「このまま持ってて大丈夫か」をアプリの数字だけで判定する（AI は呼ばない）。
 * ✋ 見直し: 取得単価から、見直しライン（銘柄ごとに変えられる。ふつうは −10%）より下げた
 * ⏸ 待つ: いつものライン（−10%）は割ったが、下げの半分以上は市場全体のせい（−25% までは待つ）
 *   ラインを自分で変えた銘柄では使わない（決めたとおりに ✋ を出す）
 * ⚠ 注意: この銘柄だけの下げ・悪いニュース（要注意の判定）
 * ✓ 大丈夫: 下げは市場・業種につられたもの／上がり始め／目立った悪材料なし
 */
export type HoldLevel = 'ok' | 'wait' | 'warn' | 'review';

export interface HoldCheck {
  level: HoldLevel;
  icon: string;
  label: string;
  reason: string;
  /** 夜の「Gemini の見立て」にこの銘柄が入っていれば、その見解 */
  gemini: PickView | null;
}

/** 買った日からの下げのうち、市場（TOPIX × 連動度）で説明できる割合。買った日が 1 年より前などで分からなければ null */
function marketShare(s: Stock, r: number, firstBuy: string, d: Latest): number | null {
  const t = d.market.topix?.series;
  if (!t || !firstBuy || firstBuy < d.dates[0] || r >= 0) return null;
  let i = d.dates.length - 1;
  while (i > 0 && d.dates[i] > firstBuy) i--;
  const a = t[i];
  const b = t[t.length - 1];
  return a && b ? (s.beta * (b / a - 1)) / r : null;
}

/** stop は見直しライン（−0.1 など）。null なら ✋ は出さない */
export function holdCheck(s: Stock, avg: number, firstBuy: string, d: Latest, stop: number | null): HoldCheck {
  const r = avg ? s.last / avg - 1 : 0;
  const pick = d.picks?.items.find((x) => x.code === s.code);
  const gemini = pick?.view ?? null;
  if (stop === DEFAULT_STOP && r <= stop && r > FINAL_STOP && s.signal.label !== 'caution' && (marketShare(s, r, firstBuy, d) ?? 0) >= 0.5) {
    return {
      level: 'wait',
      icon: '⏸',
      label: '待つ',
      reason: `取得から ${signed(r)}。下げの半分以上は市場全体のせい。慌てて切らず、${stopLabel(FINAL_STOP)} で見直し`,
      gemini,
    };
  }
  if (stop != null && r <= stop) {
    return {
      level: 'review',
      icon: '✋',
      label: '見直し',
      reason: `取得から ${signed(r)}。見直しライン（${stopLabel(stop)}）を超えています`,
      gemini,
    };
  }
  if (s.signal.label === 'caution') {
    return { level: 'warn', icon: '⚠', label: '注意', reason: s.signal.reason || 'この銘柄だけの理由で下げています', gemini };
  }
  const reason =
    s.signal.label === 'buy'
      ? '下げは市場・業種につられたもの。個別の悪材料は小さい'
      : s.signal.label === 'rise'
        ? '上がり始めの形'
        : '目立った悪材料なし';
  return { level: 'ok', icon: '✓', label: '大丈夫', reason, gemini };
}
