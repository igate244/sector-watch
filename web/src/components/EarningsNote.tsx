import { earningsText, type NextEarnings } from '../lib/earnings';

/** 決算をまたぐ前の注意（保有・買い候補の詳細） */
export function EarningsNote({ e }: { e: NextEarnings }) {
  return (
    <p className="earn-note">
      <strong>⏰ {earningsText(e)}</strong>
      {e.est ? '（前回から約 3 ヶ月後の目安。日付は未発表）' : ''}。決算の翌日は大きく動くことがあります。またぐかどうかを先に決めておく。
    </p>
  );
}
