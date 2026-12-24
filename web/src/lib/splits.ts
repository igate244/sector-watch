import { createContext } from 'react';
import type { Trade } from './db';

/** 株式分割 {コード: [[効いた日, 倍率], …]}。5 分割なら 5（pipeline/prices.py が作る） */
export type Splits = Record<string, [string, number][]>;

/** 最新の計算結果に入っている分割。保有の計算がどの画面でも同じになるよう、アプリ全体で 1 つ */
export const SplitsContext = createContext<Splits | undefined>(undefined);

/** 分割を反映した売買の記録。元の記録（端末の中・証券会社の CSV）は約定したときのまま変えない */
export interface AdjTrade extends Trade {
  /** 分割を反映する前の値（反映したときだけ） */
  raw?: { price: number; qty: number };
}

/**
 * 分割より前の売買を、いまの株数・単価に直す（100 株 5,000 円 → 5 分割なら 500 株 1,000 円）。
 * 株価は分割後の値で届くので、直さないと保有の評価額と損益が大きくずれる。金額（単価 × 株数）は変わらない。
 */
export function applySplits(trades: Trade[], splits: Splits | undefined): AdjTrade[] {
  if (!splits) return trades;
  return trades.map((t) => {
    const k = (splits[t.code] ?? []).reduce((a, [day, r]) => (t.date < day ? a * r : a), 1);
    if (Math.abs(k - 1) < 1e-6) return t;
    return { ...t, price: t.price / k, qty: Math.round(t.qty * k * 1e6) / 1e6, raw: { price: t.price, qty: t.qty } };
  });
}
