import { useLiveQuery } from 'dexie-react-hooks';
import { db, type Pin } from './db';

/** ピン留めした銘柄（新しく付けた順） */
export function usePins(): Pin[] | undefined {
  return useLiveQuery(() => db.pins.orderBy('at').reverse().toArray(), []);
}

/** ピン留めした銘柄コードの集合 */
export function usePinnedCodes(): Set<string> {
  const ps = usePins();
  return new Set((ps ?? []).map((p) => p.code));
}

export async function togglePin(code: string, name: string): Promise<boolean> {
  if (await db.pins.get(code)) {
    await db.pins.delete(code);
    return false;
  }
  await db.pins.put({ code, name, at: Date.now() });
  return true;
}
