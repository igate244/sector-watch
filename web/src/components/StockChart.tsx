import { useStockIntraday, type Latest, type Stock } from '../lib/data';
import { chartDays, type Period } from '../lib/period';
import LineChart from './LineChart';

const STEP: Record<string, string> = { '5m': '5分足', '15m': '15分足', '60m': '60分足' };

/**
 * 銘柄・セクター平均・日経平均の比較チャート（銘柄の詳細・ピン留め・保有で共通）。
 * 1日・5日・1ヶ月は分足（5分・15分・60分）があればそれで描く。日足だと 5日は点が 6 つしかなく
 * カクカクに見えるため。分足が無い銘柄や 3ヶ月より長い期間は日足。
 */
export default function StockChart({
  d,
  s,
  per,
  label,
  height,
  refLine,
  note = false,
}: {
  d: Latest;
  s: Stock;
  per: Period;
  label: string;
  height?: number;
  refLine?: { price: number; label: string };
  /** 分足のとき、下に「15分足・前の日の終値を 0%」を出す */
  note?: boolean;
}) {
  const intra = useStockIntraday(s.code, d.asof, d.generated_at);
  const sector = d.sectors.find((x) => x.name === s.sector);
  const b = per === '1' || per === '5' || per === '20' ? intra?.h[per] : undefined;

  if (b && b.t.length > 1) {
    const lastDay = b.t[b.t.length - 1].slice(0, 10);
    const md = (x: string) => `${Number(x.slice(5, 7))}/${Number(x.slice(8, 10))}`;
    const hm = (x: string) => (x.slice(0, 10) === lastDay ? x.slice(11, 16) : '前日');
    return (
      <>
        <LineChart
          unit="¥"
          dates={b.t}
          days={b.t.length - 1}
          height={height}
          refLine={refLine}
          fmtX={per === '1' ? hm : md}
          fmtRead={(x) => `${md(x)} ${x.slice(11, 16)}`}
          series={[
            { label, values: b.stock, kind: 'main' },
            ...(b.sector ? [{ label: `${s.sector}平均`, values: b.sector, kind: 'sector' as const }] : []),
            ...(b.n225 ? [{ label: '日経平均', values: b.n225, kind: 'market' as const }] : []),
          ]}
        />
        {note && (
          <p className="note" style={{ margin: '2px 0 0' }}>
            {STEP[b.interval] ?? b.interval}・前の日の終値を 0%
          </p>
        )}
      </>
    );
  }
  return (
    <LineChart
      unit="¥"
      dates={d.dates}
      days={chartDays(per)}
      height={height}
      refLine={refLine}
      series={[
        { label, values: s.series, kind: 'main' },
        ...(sector ? [{ label: `${s.sector}平均`, values: sector.series, kind: 'sector' as const }] : []),
        { label: '日経平均', values: d.market.n225.series, kind: 'market' },
      ]}
    />
  );
}
