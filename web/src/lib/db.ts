import Dexie, { type Table } from 'dexie';

/**
 * 端末内のデータ（保有株の記録）。外には送らない。
 * スキーマを変えるときは version(n) を書き換えず、新しい version を追記する。
 */

export type Side = 'buy' | 'sell';

export interface Trade {
  id: string;
  /** 約定日 YYYY-MM-DD */
  date: string;
  code: string;
  name: string;
  side: Side;
  /** 1 株あたりの約定単価（円） */
  price: number;
  qty: number;
  /** NISA成長投資枠 / 特定 / 一般 など。記録用で計算には使わない */
  account: string;
  memo: string;
  /** 'manual' | 'rakuten-csv' */
  source: string;
  /** 取り込みの重複判定用。日付・名前・売買・単価・株数 */
  key: string;
  createdAt: number;
}

/** ピン留めした銘柄（気になる銘柄の印）。端末内だけ */
export interface Pin {
  code: string;
  name: string;
  /** ピン留めした時刻（ミリ秒） */
  at: number;
}

/** 銘柄ごとに変えた見直しライン（取得単価からの割合）。null は「出さない」。変えていない銘柄は入れない */
export interface StopRule {
  code: string;
  pct: number | null;
  at: number;
}

/** 検証ページの本命を、自分が選んだか見送ったか。端末内だけ */
export interface LabPick {
  /** 日付|コード */
  id: string;
  date: string;
  code: string;
  pick: 'yes' | 'no';
  why: string;
  at: number;
}

class SectorWatchDB extends Dexie {
  trades!: Table<Trade, string>;
  pins!: Table<Pin, string>;
  stops!: Table<StopRule, string>;
  labPicks!: Table<LabPick, string>;

  constructor() {
    super('sector-watch');
    this.version(1).stores({
      trades: 'id, date, code, &key',
    });
    this.version(2).stores({
      trades: 'id, date, code, &key',
      pins: 'code, at',
    });
    this.version(3).stores({
      trades: 'id, date, code, &key',
      pins: 'code, at',
      stops: 'code',
    });
    this.version(4).stores({
      trades: 'id, date, code, &key',
      pins: 'code, at',
      stops: 'code',
      labPicks: 'id, date',
    });
  }
}

export const db = new SectorWatchDB();

export function tradeKey(t: Pick<Trade, 'date' | 'name' | 'side' | 'price' | 'qty'>): string {
  return [t.date, t.name.replace(/\s/g, ''), t.side, t.price, t.qty].join('|');
}

export function newId(): string {
  return crypto.randomUUID();
}

/* ------------------------------------------------------------------ 書き出し・読み込み */

export interface Backup {
  app: 'sector-watch';
  version: 1;
  exportedAt: string;
  trades: Trade[];
  /** ピン留め（v0.27 から。古いバックアップにはない） */
  pins?: Pin[];
  /** 見直しラインと預り金（v0.32 から） */
  stops?: StopRule[];
  cash?: { amount: number; at: number } | null;
  /** 検証ページの自分の判断（v0.34 から） */
  labPicks?: LabPick[];
}

export async function exportAll(): Promise<Backup> {
  return { app: 'sector-watch', version: 1, exportedAt: new Date().toISOString(), trades: await db.trades.toArray(), pins: await db.pins.toArray(), stops: await db.stops.toArray(), labPicks: await db.labPicks.toArray() };
}

/** 復元。mode='merge' は足りないものだけ足す。'replace' は全部入れ替える */
export async function importAll(data: unknown, mode: 'merge' | 'replace'): Promise<number> {
  const b = data as Partial<Backup>;
  if (b?.app !== 'sector-watch' || !Array.isArray(b.trades)) throw new Error('このアプリのバックアップではありません');
  const trades = b.trades;
  const pins = Array.isArray(b.pins) ? b.pins : null;
  const stops = Array.isArray(b.stops) ? b.stops : null;
  return db.transaction('rw', db.trades, db.pins, db.stops, db.labPicks, async () => {
    // ピンは同じ銘柄なら上書き（入れ替えのときも、ピンのないバックアップなら今のピンは残す）
    if (pins) {
      if (mode === 'replace') await db.pins.clear();
      await db.pins.bulkPut(pins);
    }
    if (stops) {
      if (mode === 'replace') await db.stops.clear();
      await db.stops.bulkPut(stops);
    }
    if (Array.isArray(b.labPicks)) {
      if (mode === 'replace') await db.labPicks.clear();
      await db.labPicks.bulkPut(b.labPicks);
    }
    if (mode === 'replace') {
      await db.trades.clear();
      await db.trades.bulkAdd(trades);
      return trades.length;
    }
    const have = new Set((await db.trades.toArray()).map((t) => t.key));
    const add = trades.filter((t) => !have.has(t.key));
    await db.trades.bulkAdd(add);
    return add.length;
  });
}
