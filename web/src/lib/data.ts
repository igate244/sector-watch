import { useCallback, useEffect, useState } from 'react';
import type { Splits } from './splits';

/* ------------------------------------------------------------------ 型（pipeline/run.py の出力と対応） */

export type Horizon = '1' | '5' | '20' | '60';
export const HORIZONS: Horizon[] = ['1', '5', '20', '60'];

export interface Dec {
  r: number;
  m: number;
  s: number;
  i?: number;
}

export type SignalLabel = 'buy' | 'caution' | 'rise' | 'watch' | 'none';

export interface Source {
  title: string;
  url: string;
  date?: string;
}

export interface News {
  by: 'gemini' | 'rss';
  asof?: string;
  bad_news: boolean | null;
  summary: string;
  factors: string[];
  sources: Source[];
  /** Gemini が実際に Google 検索したか（古い結果には無い） */
  searched?: boolean;
  /** drop＝下げの悪材料を確認、rise＝上昇の好材料を確認（古い結果には無い＝drop） */
  kind?: 'drop' | 'rise';
  /** 初動候補の確認で「好材料あり」なら true */
  good_news?: boolean | null;
}

/** 初動候補の条件（pipeline/analysis.py の rise_check） */
export interface Rise {
  score: number;
  hits: string[];
  near_high: number | null;
  ext50: number | null;
  vol_ratio: number | null;
}

export interface Stock {
  code: string;
  name: string;
  sector: string;
  memo: string;
  last: number;
  asof: string;
  dec: Record<Horizon, Dec | null>;
  beta: number;
  dd60: number | null;
  pos1y: number | null;
  z20: number | null;
  signal: {
    label: SignalLabel;
    reason: string;
    /** 買い候補のうち厳選（10 日向け: 20 日 −10% 以下かつ直近 5 日 −3% 以下） */
    strict?: boolean;
    /** 検証ページの本命 */
    honmei?: boolean;
    /** 今の判定が始まった日（YYYY-MM-DD）と何日目か。capped はさかのぼれる限界（約半年）より前から */
    since?: string;
    days?: number;
    capped?: boolean;
  };
  rise?: Rise | null;
  /** 決算。next_est が true なら「前回＋約 3 ヶ月」の目安 */
  earnings?: { last?: string; next?: string; next_est?: boolean; kind?: string } | null;
  news?: News | null;
  series: (number | null)[];
}

export interface Sector {
  name: string;
  beta: number;
  dec: Record<Horizon, Dec | null>;
  codes: string[];
  series: (number | null)[];
}

export interface MarketBlock {
  name: string;
  last: number | null;
  ret: Record<Horizon, number | null>;
  series: (number | null)[];
}

/** 市場カードの分足。期間 '1' '5' '20' → 5 分足・15 分足・60 分足。先頭は前の日の最後の値 */
export interface Intraday {
  interval: string;
  t: string[];
  n225: (number | null)[] | null;
  topix: (number | null)[] | null;
}

/** 相場の予定（config/events.csv・SQ・決算発表予定日） */
export interface MarketEvent {
  date: string;
  time: string;
  region: string;
  /** 大 / 中 / 決算 */
  level: string;
  title: string;
  memo: string;
  kind: 'macro' | 'sq' | 'earnings';
  code?: string;
}

/** 相場の段階（日経平均の 1 年高値からの下げ）。dd は今、low はこの回のいちばん深いところ */
export interface MarketPhase {
  key: 'calm' | 'watch' | 'shock' | 'deep' | 'back';
  dd: number;
  low: number;
}

export interface Latest {
  generated_at: string;
  /** Gemini でニュースを確認した日 */
  news_asof?: string | null;
  asof: string;
  dates: string[];
  /** bench＝要因分解・判定の物差し（topix。TOPIX が取れなかった日だけ n225） */
  market: { n225: MarketBlock; topix: MarketBlock | null; intraday?: Partial<Record<Horizon, Intraday>>; bench?: 'topix' | 'n225'; phase?: MarketPhase | null };
  events?: MarketEvent[];
  /** 株式分割（分割前の売買の記録を直すのに使う） */
  splits?: Splits;
  /** history.json の版。変わったときだけ読み直す */
  history_v?: string | null;
  sectors: Sector[];
  stocks: Stock[];
  market_comment: { asof: string; session?: 'midday' | 'close'; text: string; sources: Source[] } | null;
  /** Gemini の見立て（夜の回。買い候補の上位 10 を 1 つずつ＋上位 3） */
  picks?: Picks | null;
  /** midday＝昼の回（前場の途中経過）、close＝終値。古いデータには無い（＝終値） */
  session?: 'midday' | 'close';
  watchlist: { source: 'repo' | 'sheet' | 'fallback'; edit_url: string | null; notes: string[] };
  run: {
    workflow_url: string | null;
    gemini_calls: number;
    gemini_tokens?: [number, number];
    gemini_errors: string[];
    elapsed_sec: number;
  };
}

/* ------------------------------------------------------------------ 読み込み */

const url = (name: string) => `${import.meta.env.BASE_URL}data/${name}`;

export interface DataState {
  data: Latest | null;
  error: string | null;
  loading: boolean;
  /** ネットに繋がらず、前回キャッシュした結果を出している */
  offline: boolean;
  reload: () => void;
}

export function useLatest(): DataState {
  const [data, setData] = useState<Latest | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [offline, setOffline] = useState(!navigator.onLine);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch(url('latest.json'), { cache: 'no-cache' });
      if (!res.ok) throw new Error(`計算結果を読めませんでした（${res.status}）`);
      setData((await res.json()) as Latest);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setOffline(!navigator.onLine);
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
    // 画面に戻ってきたとき、前回の取得から 10 分以上たっていれば取り直す
    let last = Date.now();
    const onVis = () => {
      if (document.visibilityState === 'visible' && Date.now() - last > 10 * 60_000) {
        last = Date.now();
        void load();
      }
    };
    const onNet = () => setOffline(!navigator.onLine);
    document.addEventListener('visibilitychange', onVis);
    window.addEventListener('online', onNet);
    window.addEventListener('offline', onNet);
    return () => {
      document.removeEventListener('visibilitychange', onVis);
      window.removeEventListener('online', onNet);
      window.removeEventListener('offline', onNet);
    };
  }, [load]);

  return { data, error, loading, offline, reload: () => void load() };
}

let codesCache: Promise<[string, string][]> | null = null;

/** 銘柄コードと名前の対応（JPX の上場銘柄一覧）。CSV 取り込みと手入力の補完に使う */
export function loadCodes(): Promise<[string, string][]> {
  codesCache ??= fetch(url('codes.json'))
    .then((r) => (r.ok ? (r.json() as Promise<[string, string][]>) : []))
    .catch(() => []);
  return codesCache;
}

/* ------------------------------------------------------------------ 補助 */

export function stockByCode(d: Latest): Map<string, Stock> {
  return new Map(d.stocks.map((s) => [s.code, s]));
}

/* ------------------------------------------------------------------ 銘柄ごとの分足（詳細を開いたときだけ読む） */

export interface StockIntradayBlock {
  interval: string;
  t: string[];
  stock: (number | null)[];
  /** セクター平均（前の日の終値＝100） */
  sector: (number | null)[] | null;
  n225: (number | null)[] | null;
}
export interface StockIntraday {
  asof: string;
  h: Partial<Record<Horizon, StockIntradayBlock>>;
}

/** made（計算した時刻）が変わったら読み直す。昼の途中経過を開いたままでも、夕方に終値へ替わる */
export function useStockIntraday(code: string, asof: string, made: string): StockIntraday | null {
  const [v, setV] = useState<StockIntraday | null>(null);
  useEffect(() => {
    let alive = true;
    setV(null);
    fetch(url(`intraday/${code}.json`), { cache: 'no-cache' })
      .then((r) => (r.ok ? (r.json() as Promise<StockIntraday>) : null))
      // 圏外で前の日の控えが返ることがある。日付が違えば使わない（日足で描く）
      .then((j) => alive && setV(j?.asof === asof ? j : null))
      .catch(() => alive && setV(null));
    return () => {
      alive = false;
    };
  }, [code, asof, made]);
  return v;
}

/** 2024 年からの長い日足（保有タブの資産推移だけが読む）。配当の調整をしない実際の値段 */
export interface History {
  asof: string;
  dates: string[];
  close: Record<string, (number | null)[]>;
}

/** undefined は読み込み中、null は取れなかった */
export function useHistory(ver: string): History | null | undefined {
  const [v, setV] = useState<History | null | undefined>(undefined);
  useEffect(() => {
    let alive = true;
    fetch(url(`history.json?v=${ver}`))
      .then((r) => (r.ok ? (r.json() as Promise<History>) : null))
      .then((j) => alive && setV(j))
      .catch(() => alive && setV(null));
    return () => {
      alive = false;
    };
  }, [ver]);
  return v;
}

/* ------------------------------------------------------------------ 判定の成績表（成績タブを開いたときだけ読む） */

export interface TrackStat {
  n: number;
  mean: number;
  median: number;
  win: number;
}
export interface LiveTrack {
  from: string;
  to: string;
  days: number;
  base: Record<string, TrackStat | null>;
  signals: Record<string, Record<string, TrackStat | null>>;
  /** 新しく出した回数（結果待ちを含む） */
  issued: Record<string, number>;
}
export interface Track {
  asof: string;
  from: string | null;
  days: number;
  horizons: number[];
  base: Record<string, TrackStat | null>;
  /** strict は買い候補のうちの厳選（v0.26〜） */
  signals: Record<'buy' | 'rise' | 'caution' | 'watch', Record<string, TrackStat | null>> & { strict?: Record<string, TrackStat | null> };
  pending?: number;
  /** 本物の記録（毎晩、実際に出した判定）の成績 */
  live?: LiveTrack | null;
  recent: {
    date: string;
    code: string;
    name: string;
    sector: string;
    label: SignalLabel;
    strict?: boolean;
    fwd5: number | null;
    fwd10?: number | null;
    fwd20: number | null;
  }[];
}

export function useTrack(made: string | undefined): Track | null | 'error' {
  const [v, setV] = useState<Track | null | 'error'>(null);
  useEffect(() => {
    let alive = true;
    if (!made) return;
    fetch(url('track.json'), { cache: 'no-cache' })
      .then((r) => (r.ok ? (r.json() as Promise<Track>) : Promise.reject()))
      .then((j) => alive && setV(j))
      .catch(() => alive && setV('error'));
    return () => {
      alive = false;
    };
  }, [made]);
  return v;
}

/** 検証ページの本命（条件は固定）。r＝株価、avg＝同じ日に買った監視銘柄の平均、topix＝TOPIX。now は今のところ */
export interface LabSignal {
  date: string;
  code: string;
  name: string;
  sector: string;
  /** 何回目の急落か */
  ev: number;
  held: number;
  r: Partial<Record<'10' | '20' | '60' | 'now', number>>;
  avg: Partial<Record<'10' | '20' | '60' | 'now', number>>;
  topix: Partial<Record<'10' | '20' | '60' | 'now', number>>;
}
export interface Lab {
  rule: string;
  signals: LabSignal[];
  /** plan＝3 回に分けて買った場合（20 営業日ずつ） */
  events: { from: string; to: string; n: number; plan?: number | null; plan_topix?: number | null }[];
}

export type PickView = '買い' | '様子見' | '見送り';
export interface PickItem {
  code: string;
  name: string;
  sector: string;
  view: PickView | null;
  conf: number | null;
  summary: string;
  reasons: string[];
  risks: string[];
  sources: Source[];
  searched: boolean;
}
export interface Picks {
  asof: string;
  model: string;
  generated_at?: string;
  items: PickItem[];
  top3: { code: string; reason: string }[];
  overall: string;
  usage: { calls: number; in: number; out: number; yen: number | null } | null;
}
