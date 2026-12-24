import { useLiveQuery } from 'dexie-react-hooks';
import { db } from './db';

/** 見直しラインの決まった値（取得単価からの下げ）。銘柄ごとに変えられる */
export const DEFAULT_STOP = -0.1;

/** 銘柄ごとに変えた見直しライン（コード → 割合。null は「出さない」）。変えていない銘柄は入っていない */
export type Stops = Map<string, number | null>;

export function useStops(): Stops {
  const list = useLiveQuery(() => db.stops.toArray(), []);
  return new Map((list ?? []).map((s) => [s.code, s.pct]));
}

export const stopOf = (stops: Stops, code: string): number | null => (stops.has(code) ? stops.get(code)! : DEFAULT_STOP);

export async function setStop(code: string, pct: number | null): Promise<void> {
  if (pct === DEFAULT_STOP) await db.stops.delete(code);
  else await db.stops.put({ code, pct, at: Date.now() });
}

export const stopLabel = (pct: number) => `−${Math.round(-pct * 100)}%`;
