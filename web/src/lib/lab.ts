import { useLiveQuery } from 'dexie-react-hooks';
import { useEffect, useState } from 'react';
import { db, type LabPick } from './db';
import type { Lab, LabSignal } from './data';
import { isMarketClosed } from './holiday';

/** 記録を始める日（この日の夜から） */
export const LAB_START = '2027-01-04';
/** 急落がこの回数たまったら、続けるかやめるかを決める */
export const JUDGE_AT = 5;

export const labId = (date: string, code: string) => `${date}|${code}`;

export function useLab(made: string | undefined): Lab | null | 'error' {
  const [v, setV] = useState<Lab | null | 'error'>(null);
  useEffect(() => {
    let alive = true;
    if (!made) return;
    fetch(`${import.meta.env.BASE_URL}data/lab.json`, { cache: 'no-cache' })
      .then((r) => (r.ok ? (r.json() as Promise<Lab>) : Promise.reject()))
      .then((j) => alive && setV(j))
      .catch(() => alive && setV('error'));
    return () => {
      alive = false;
    };
  }, [made]);
  return v;
}

/** 自分の判断（端末の中だけ） */
export function useLabPicks(): Map<string, LabPick> {
  const list = useLiveQuery(() => db.labPicks.toArray(), []);
  return new Map((list ?? []).map((p) => [p.id, p]));
}

/** 判断を変えられるのは次の営業日の寄り付き（9:00）まで。値動きを見てからの後出しを防ぐ */
export function pickLimit(date: string): Date {
  const d = new Date(date + 'T00:00:00');
  do d.setDate(d.getDate() + 1);
  while (isMarketClosed(d));
  d.setHours(9, 0, 0, 0);
  return d;
}

export const pickOpen = (date: string) => new Date() < pickLimit(date);

export async function setPick(date: string, code: string, pick: 'yes' | 'no' | null): Promise<void> {
  if (!pickOpen(date)) return;
  const id = labId(date, code);
  if (!pick) return db.labPicks.delete(id);
  const old = await db.labPicks.get(id);
  await db.labPicks.put({ id, date, code, pick, why: old?.why ?? '', at: Date.now() });
}

export async function setWhy(date: string, code: string, why: string): Promise<void> {
  if (pickOpen(date)) await db.labPicks.update(labId(date, code), { why: why.trim().slice(0, 100) });
}

export type LabH = '10' | '20' | '60';
export interface LabScore {
  n: number;
  r: number;
  avg: number;
  topix: number;
}

const mean = (xs: number[]) => xs.reduce((a, b) => a + b, 0) / xs.length;

/** 急落ごとに平均してから、急落どうしを平均する（1 回の急落で 40 銘柄出ても 1 回ぶんと数える） */
export function score(list: LabSignal[], h: LabH): LabScore | null {
  const by = new Map<number, LabSignal[]>();
  for (const s of list) {
    if (s.r[h] == null || s.avg[h] == null || s.topix[h] == null) continue;
    by.set(s.ev, [...(by.get(s.ev) ?? []), s]);
  }
  if (!by.size) return null;
  const of = (k: 'r' | 'avg' | 'topix') => mean([...by.values()].map((g) => mean(g.map((s) => s[k][h]!))));
  return { n: by.size, r: of('r'), avg: of('avg'), topix: of('topix') };
}
