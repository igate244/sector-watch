import { useLiveQuery } from 'dexie-react-hooks';
import { useEffect, useState } from 'react';
import { loadCash, saveCash } from './assetTrend';
import { db, exportAll, importAll, type Backup } from './db';
import * as drive from './drive';
import { jstDay } from './format';

/**
 * 売買の記録をスマホの外に残す。
 * - 設定なしで使える: 共有メニュー（ドライブ・メールなど）にファイルを渡す。共有できない端末ではダウンロード
 * - Google ドライブに接続している間は、記録が変わるたびに自動で保存する
 * 「まだ外に残していない記録があるか」は、最後に保存したときの中身と今の中身を比べて決める。
 */

const KEY = 'sw.backup';
const EVENT = 'sw-backup';

interface Saved {
  at: number;
  sig: string;
}

function loadSaved(): Saved | null {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) ?? 'null') as Saved | null;
    return v && typeof v.sig === 'string' ? v : null;
  } catch {
    return null;
  }
}

/** 失うと困るもの（売買の記録・見直しライン・検証の判断）の中身の印 */
function signature(b: Pick<Backup, 'trades' | 'stops' | 'labPicks'>): string {
  const text = [
    ...b.trades.map((t) => [t.id, t.date, t.code, t.name, t.side, t.price, t.qty, t.account, t.memo].join('|')).sort(),
    ...(b.stops ?? []).map((s) => `${s.code}=${s.pct}`).sort(),
    ...(b.labPicks ?? []).map((p) => `${p.id}=${p.pick}|${p.why}`).sort(),
  ].join('\n');
  let h = 5381;
  for (let i = 0; i < text.length; i++) h = ((h * 33) ^ text.charCodeAt(i)) >>> 0;
  return `${b.trades.length}-${h.toString(36)}`;
}

function markSaved(b: Backup): void {
  try {
    localStorage.setItem(KEY, JSON.stringify({ at: Date.now(), sig: signature(b) }));
  } catch {
    /* 覚えられなければ、次も「未保存」と出るだけ */
  }
  window.dispatchEvent(new Event(EVENT));
}

export async function collect(): Promise<Backup> {
  return { ...(await exportAll()), cash: loadCash() };
}

export async function restoreAll(data: unknown, mode: 'merge' | 'replace'): Promise<number> {
  const n = await importAll(data, mode);
  const cash = (data as Partial<Backup>).cash;
  if (cash && Number.isFinite(cash.amount) && Number.isFinite(cash.at) && (mode === 'replace' || !loadCash())) saveCash(cash);
  return n;
}

export type SaveResult = 'shared' | 'downloaded' | 'cancelled';

/** ファイルにしてスマホの外へ。共有メニューが使えればそれを開く */
export async function saveOutside(): Promise<SaveResult> {
  const b = await collect();
  const text = JSON.stringify(b, null, 1);
  // 共有メニューは .json を受け付けないので .txt にする（中身は同じ。読み込みはどちらでもできる）
  const file = new File([text], `sector-watch_${jstDay()}.txt`, { type: 'text/plain' });
  if (navigator.canShare?.({ files: [file] })) {
    try {
      await navigator.share({ files: [file], title: 'セクター観測のバックアップ' });
      markSaved(b);
      return 'shared';
    } catch (e) {
      if (e instanceof DOMException && e.name === 'AbortError') return 'cancelled';
      // 共有できなければダウンロードにまわす
    }
  }
  const url = URL.createObjectURL(new Blob([text], { type: 'application/json' }));
  const a = document.createElement('a');
  a.href = url;
  a.download = `sector-watch_${jstDay()}.json`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
  markSaved(b);
  return 'downloaded';
}

export async function saveToDrive(interactive: boolean): Promise<boolean> {
  const token = await drive.getToken(interactive);
  if (!token) return false;
  const b = await collect();
  await drive.upload(token, b);
  markSaved(b);
  return true;
}

/** 外に残していない記録があるか。at は最後に保存した時刻 */
export function useBackupState(): { dirty: boolean; at: number | null; sig: string } | undefined {
  const now = useLiveQuery(async () => {
    const [trades, stops, labPicks] = await Promise.all([db.trades.toArray(), db.stops.toArray(), db.labPicks.toArray()]);
    return { n: trades.length + labPicks.length, sig: signature({ trades, stops, labPicks }) };
  }, []);
  const [saved, setSaved] = useState(loadSaved);
  useEffect(() => {
    const f = () => setSaved(loadSaved());
    window.addEventListener(EVENT, f);
    return () => window.removeEventListener(EVENT, f);
  }, []);
  return now && { dirty: now.n > 0 && saved?.sig !== now.sig, at: saved?.at ?? null, sig: now.sig };
}

/** ドライブに接続している間、記録が変わったら少し待って自動で保存する */
export function useAutoBackup(): void {
  const st = useBackupState();
  const dirty = st?.dirty ?? false;
  const sig = st?.sig;
  useEffect(() => {
    if (!dirty || !drive.isConnected()) return;
    const t = setTimeout(() => {
      saveToDrive(false).catch((e) => console.warn('[drive] 自動バックアップに失敗', e));
    }, 3000);
    return () => clearTimeout(t);
  }, [dirty, sig]);
  useEffect(() => {
    // 空き容量が減ったときに、ブラウザが記録を勝手に消さないよう頼む（確認画面は出ない）
    if (sig) void navigator.storage?.persist?.().catch(() => false);
  }, [sig]);
}
