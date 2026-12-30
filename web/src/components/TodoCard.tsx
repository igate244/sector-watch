import { useState } from 'react';
import type { Nav } from '../App';
import type { Latest, MarketPhase, Stock } from '../lib/data';
import { saveOutside, useBackupState } from '../lib/backup';
import { earningsAhead, earningsText } from '../lib/earnings';
import { toast } from '../lib/askGemini';
import { holdCheck } from '../lib/holdCheck';
import { stopOf, useStops } from '../lib/stops';
import { usePositions } from '../lib/useHoldings';
import { signed } from '../lib/format';
import { Card } from './ui';

/** 長い社名は詰める（1 行に収めるため） */
const short = (n: string) => (n.length > 9 ? n.slice(0, 8) + '…' : n);
const names = (xs: Stock[], max = 2) => xs.slice(0, max).map((s) => short(s.name)).join('、') + (xs.length > max ? ` ほか${xs.length - max}` : '');

/** 相場の段階ごとの一言。平時と戻り途中は、することがないので行ごと出さない */
const PHASE: Partial<Record<MarketPhase['key'], [string, string]>> = {
  watch: ['警戒', 'まだ待つ'],
  shock: ['ショック', '分けて買う目安'],
  deep: ['深い下げ', '買い足しは止める'],
};

/** 今日やること。買い候補・保有の見直し・近い決算を 1 行ずつ。押すとその画面へ */
export function TodoCard({ d, nav }: { d: Latest; nav: Nav }) {
  const pos = usePositions();
  const stops = useStops();
  const backup = useBackupState();
  const [busy, setBusy] = useState(false);
  const [more, setMore] = useState(false);
  if (!pos) return null;

  const phase = d.market.phase;
  const say = phase && PHASE[phase.key];
  const by = new Map(d.stocks.map((s) => [s.code, s]));
  const held = pos.flatMap((p) => {
    const s = p.qty > 0 ? by.get(p.code) : undefined;
    return s ? [{ s, c: holdCheck(s, p.avg, p.firstBuy, d, stopOf(stops, s.code)) }] : [];
  });
  const heldCodes = new Set(held.map((x) => x.s.code));

  // 新しい買い候補。Gemini のお勧め順 → 珍しい下げの順
  const top = d.picks?.asof === d.asof ? d.picks.top3.map((t) => t.code) : [];
  const rank = (s: Stock) => (top.includes(s.code) ? top.indexOf(s.code) : 9);
  const buys = d.stocks.filter((s) => s.signal.label === 'buy');
  const honmei = d.stocks.filter((s) => s.signal.honmei);
  const fresh = buys.filter((s) => s.signal.days === 1).sort((a, b) => rank(a) - rank(b) || (a.z20 ?? 0) - (b.z20 ?? 0));
  const review = held.filter((x) => x.c.level === 'review').map((x) => x.s);
  const wait = held.filter((x) => x.c.level === 'wait').length;
  const warn = held.filter((x) => x.c.level === 'warn').map((x) => x.s);
  const earn = d.stocks
    .flatMap((s) => {
      const e = earningsAhead(s, heldCodes.has(s.code));
      return e ? [{ s, e }] : [];
    })
    .sort((a, b) => Number(heldCodes.has(b.s.code)) - Number(heldCodes.has(a.s.code)) || a.e.days - b.e.days);

  const openOne = (xs: Stock[], many: () => void) => () => (xs.length === 1 ? nav.open({ kind: 'stock', code: xs[0].code }) : many());

  const save = async () => {
    setBusy(true);
    try {
      const r = await saveOutside();
      if (r !== 'cancelled') toast(r === 'shared' ? '売買の記録を外に渡しました' : 'ダウンロードに保存しました。ドライブなどにも置くと安心です');
    } catch {
      toast('保存できませんでした。設定の「バックアップ」から試してください');
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card title="今日やること">
      <div className="todo">
        {phase && say && (
          <Row
            k="相場"
            on
            text={
              <>
                <b>{say[0]}</b>　日経 高値から{signed(phase.dd)}・{say[1]}
              </>
            }
          />
        )}
        {honmei.length > 0 && (
          <Row k="検証" on onClick={() => nav.open({ kind: 'lab' })} text={<><b>本命 {honmei.length}</b>　{names(honmei, 1)}</>} />
        )}
        <Row
          k="買い"
          on={fresh.length > 0}
          onClick={openOne(fresh, () => nav.signals('buy'))}
          text={fresh.length ? <><b>新しい候補 {fresh.length}</b>　{names(fresh)}</> : `新しい候補なし（続いている候補 ${buys.length}）`}
        />
        {held.length > 0 && (
          <Row
            k="保有"
            on={review.length + warn.length > 0}
            onClick={openOne([...review, ...warn], () => nav.holdings())}
            text={
              review.length ? (
                <><b>✋ 見直し {review.length}</b>　{names(review)}{warn.length > 0 && `／⚠ 注意 ${warn.length}`}</>
              ) : warn.length ? (
                <><b>⚠ 注意 {warn.length}</b>　{names(warn)}</>
              ) : (
                wait ? `⏸ 待つ ${wait}（市場全体の下げ）` : `${held.length} 銘柄とも気になる点なし`
              )
            }
          />
        )}
        <Row
          k="決算"
          on={earn.length > 0}
          onClick={openOne(earn.map((x) => x.s), () => setMore(!more))}
          open={earn.length > 1 ? more : undefined}
          text={
            earn.length ? (
              <>
                <b>{short(earn[0].s.name)}</b>　{earningsText(earn[0].e)}
                {heldCodes.has(earn[0].s.code) ? '（保有）' : '（買い候補）'}
                {earn.length > 1 && ` ほか${earn.length - 1}`}
              </>
            ) : (
              '保有・買い候補に近い決算なし'
            )
          }
        />
        {more && earn.length > 1 && (
          <div className="todo-more">
            {earn.map(({ s, e }) => (
              <button key={s.code} type="button" onClick={() => nav.open({ kind: 'stock', code: s.code })}>
                <span>{s.name}</span>
                <span className="muted num">
                  {earningsText(e)}・{heldCodes.has(s.code) ? '保有' : '買い候補'}
                </span>
              </button>
            ))}
          </div>
        )}
        {backup?.dirty && (
          <div className="todo-save">
            <span>{backup.at ? '前回の保存から、売買の記録が変わっています' : '売買の記録がこのスマホの中にしかありません'}</span>
            <button type="button" className="btn" disabled={busy} onClick={() => void save()}>
              外に保存
            </button>
          </div>
        )}
      </div>
    </Card>
  );
}

/** open を渡すと、押したときに下へ開く行になる */
function Row({ k, on, text, onClick, open }: { k: string; on: boolean; text: React.ReactNode; onClick?: () => void; open?: boolean }) {
  if (!on || !onClick)
    return (
      <div className="todo-row" data-on={on}>
        <span className="todo-k">{k}</span>
        <span className="todo-t">{text}</span>
      </div>
    );
  return (
    <button type="button" className="todo-row" data-on onClick={onClick} aria-expanded={open}>
      <span className="todo-k">{k}</span>
      <span className="todo-t">{text}</span>
      <span className="todo-go" aria-hidden>{open == null ? '›' : open ? '▴' : '▾'}</span>
    </button>
  );
}
