import { useLiveQuery } from 'dexie-react-hooks';
import { useContext, useMemo } from 'react';
import { db } from './db';
import { positions, type Position } from './holdings';
import { applySplits, SplitsContext, type AdjTrade } from './splits';

/** 売買の記録（株式分割を反映したもの）。保有・成績・資産推移はすべてこれから計算する */
export function useTrades(): AdjTrade[] | undefined {
  const splits = useContext(SplitsContext);
  const raw = useLiveQuery(() => db.trades.toArray(), []);
  return useMemo(() => raw && applySplits(raw, splits), [raw, splits]);
}

export function usePositions(): Position[] | undefined {
  const trades = useTrades();
  return useMemo(() => trades && positions(trades), [trades]);
}

/** いま保有している銘柄コードの集合 */
export function useHeldCodes(): Set<string> {
  const ps = usePositions();
  return useMemo(() => new Set((ps ?? []).filter((p) => p.qty > 0 && p.code).map((p) => p.code)), [ps]);
}
