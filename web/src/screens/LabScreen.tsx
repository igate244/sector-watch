import { useState } from 'react';
import type { Nav } from '../App';
import type { DataState, Lab, LabSignal, Stock } from '../lib/data';
import type { LabPick } from '../lib/db';
import { EarningsLine, Loading } from '../components/parts';
import { Card, Empty, Pct, Segmented, TopBar } from '../components/ui';
import { signed } from '../lib/format';
import { JUDGE_AT, LAB_START, labId, pickLimit, pickOpen, score, setPick, setWhy, useLab, useLabPicks, type LabH, type LabScore } from '../lib/lab';

const md = (s: string) => `${Number(s.slice(5, 7))}/${Number(s.slice(8, 10))}`;

const until = (date: string) => {
  const x = pickLimit(date);
  return `${x.getMonth() + 1}/${x.getDate()}`;
};

/** 検証: 条件を固定した「本命」を記録し、TOPIX や自分の判断と比べる */
export default function LabScreen({ state, nav }: { state: DataState; nav: Nav }) {
  const d = state.data;
  const lab = useLab(d?.generated_at);
  const picks = useLabPicks();
  const [h, setH] = useState<LabH>('20');
  const today = d ? d.stocks.filter((s) => s.signal.honmei).sort((a, b) => (a.dec['20']?.r ?? 0) - (b.dec['20']?.r ?? 0)) : [];
  // 夜のニュース確認が済んでから確定（悪材料が見つかった銘柄は外れる）
  const fixed = Boolean(d && d.session !== 'midday' && d.news_asof === d.asof);
  const signals = lab && lab !== 'error' ? lab.signals : [];

  return (
    <>
      <TopBar title="検証" onBack={nav.back} />
      <Loading state={state} />
      {d && (
        <>
          <Card title={`${md(d.asof)} の本命`} action={today.length > 0 ? <span className="muted small">{!fixed ? '夜の確認後に確定' : pickOpen(d.asof) ? `${until(d.asof)} 9:00 まで選べます` : '締め切りました'}</span> : undefined}>
            {today.length === 0 ? (
              <div className="lab-none">
                <strong>今日はなし</strong>
                <span className="muted small">市場全体が大きく下げた日に出ます</span>
              </div>
            ) : (
              today.map((s) => (
                <TodayRow
                  key={s.code}
                  s={s}
                  date={d.asof}
                  // 前の日から続いている本命は、最初に出た日の判断のまま（記録は最初の日だけ）
                  first={fixed && signals.length > 0 ? (signals.filter((x) => x.code === s.code).pop()?.date ?? d.asof) : d.asof}
                  picks={picks}
                  can={fixed && pickOpen(d.asof)}
                  nav={nav}
                />
              ))
            )}
          </Card>
          {lab === 'error' ? (
            <Card title="成績">
              <Empty>記録を読めませんでした</Empty>
            </Card>
          ) : (
            lab && <Score lab={lab} picks={picks} h={h} onH={setH} />
          )}
          {signals.length > 0 && <Log list={signals} picks={picks} h={h} nav={nav} />}
          <Rules />
        </>
      )}
    </>
  );
}

function TodayRow({ s, date, first, picks, can, nav }: { s: Stock; date: string; first: string; picks: Map<string, LabPick>; can: boolean; nav: Nav }) {
  const pick = picks.get(labId(first, s.code));
  const kept = first !== date;
  const x = s.dec['20'];
  const btn = (v: 'yes' | 'no', label: string) => (
    <button type="button" className="btn" aria-pressed={pick?.pick === v} disabled={!can} onClick={() => void setPick(date, s.code, pick?.pick === v ? null : v)}>
      {label}
    </button>
  );
  return (
    <div className="lab-row">
      <button type="button" className="lab-main" onClick={() => nav.open({ kind: 'stock', code: s.code })}>
        <span>
          <strong>{s.name}</strong>
          <span className="muted small">{s.sector}・個別の分は {signed(x?.i ?? null)}</span>
          <EarningsLine s={s} />
        </span>
        <Pct v={x?.r ?? null} />
      </button>
      {kept ? (
        <span className="muted small">{md(first)} から続いています{pick && `・${pick.pick === 'yes' ? '選んだ' : '見送った'}`}</span>
      ) : (
        <div className="lab-btns">
          {btn('yes', '選ぶ')}
          {btn('no', '見送る')}
        </div>
      )}
      {pick && !kept && (
        <input
          key={pick.pick}
          className="lab-why"
          defaultValue={pick.why}
          maxLength={100}
          disabled={!can}
          placeholder="理由をひとこと（あとで見返す用）"
          aria-label={`${s.name} の理由`}
          onBlur={(e) => void setWhy(date, s.code, e.target.value)}
        />
      )}
    </div>
  );
}

function Score({ lab, picks, h, onH }: { lab: Lab; picks: Map<string, LabPick>; h: LabH; onH: (h: LabH) => void }) {
  const mine = (v: 'yes' | 'no') => lab.signals.filter((s) => picks.get(labId(s.date, s.code))?.pick === v);
  const all = score(lab.signals, h);
  const yes = score(mine('yes'), h);
  const no = score(mine('no'), h);
  const n = lab.events.filter((e) => e.plan != null).length;
  return (
    <Card title="成績" action={<span className="muted small num">急落 {n} / {JUDGE_AT} 回</span>}>
      {!all ? (
        <Empty>{lab.signals.length ? '結果が出るのはこれからです' : `${md(LAB_START)} の夜から記録を始めます`}</Empty>
      ) : (
        <>
          <Segmented label="何営業日後で見るか" value={h} onChange={onH} options={[['10', '10 日後'], ['20', '20 日後'], ['60', '60 日後']]} />
          <div className="tr-table lab-table">
            <div className="tr-row tr-head">
              <span />
              <span>株価</span>
              <span>TOPIXとの差</span>
              <span>平均との差</span>
            </div>
            <ScoreRow name="本命ぜんぶ" s={all} />
            <ScoreRow name="自分が選んだ" s={yes} />
            <ScoreRow name="見送った" s={no} />
          </div>
          <p className="note">急落 1 回ごとに平均。「平均」は同じ日に買った監視銘柄ぜんぶ。{n < JUDGE_AT && `急落 ${JUDGE_AT} 回までは参考。`}</p>
          {n >= JUDGE_AT && <Judge lab={lab} all={score(lab.signals, '20')} yes={score(mine('yes'), '20')} />}
        </>
      )}
    </Card>
  );
}

function ScoreRow({ name, s }: { name: string; s: LabScore | null }) {
  return (
    <div className="tr-row">
      <span className="tr-nm">{name}</span>
      {s ? (
        <>
          <Pct v={s.r} />
          <Pct v={s.r - s.topix} />
          <Pct v={s.r - s.avg} />
        </>
      ) : (
        <>
          <span className="muted">—</span>
          <span className="muted">—</span>
          <span className="muted">—</span>
        </>
      )}
    </div>
  );
}

/** 先に決めておいた、やめる条件（20 日後で判断） */
function Judge({ lab, all, yes }: { lab: Lab; all: LabScore | null; yes: LabScore | null }) {
  const done = lab.events.filter((e) => e.plan != null && e.plan_topix != null);
  const plan = done.reduce((a, e) => a + e.plan! - e.plan_topix!, 0) / done.length;
  const bad: string[] = [];
  if (all && all.r < all.avg) bad.push('本命が監視銘柄の平均に負けている');
  if (plan < 0) bad.push('3 回に分けた本命が TOPIX に負けている');
  if (yes && all && yes.r - yes.avg < all.r - all.avg) bad.push('自分で選ぶと、本命ぜんぶより悪い');
  return bad.length ? (
    <p className="earn-note">
      <strong>見直すとき</strong>：{bad.join('・')}。個別に選ぶのをやめて ETF にするか考える。
    </p>
  ) : (
    <p className="note">決めておいた「やめる条件」には当てはまっていません。</p>
  );
}

function Log({ list, picks, h, nav }: { list: LabSignal[]; picks: Map<string, LabPick>; h: LabH; nav: Nav }) {
  const [all, setAll] = useState(false);
  const rev = [...list].reverse();
  return (
    <Card title="記録">
      <div className="lab-log">
        {(all ? rev : rev.slice(0, 10)).map((s) => {
          const p = picks.get(labId(s.date, s.code));
          const done = s.r[h] != null;
          return (
            <button key={labId(s.date, s.code)} type="button" onClick={() => nav.open({ kind: 'stock', code: s.code })}>
              <span className="lab-log-n">
                <span className="num muted">{md(s.date)}</span> {s.name}
                {p && <span className="lab-tag" data-yes={p.pick === 'yes'}>{p.pick === 'yes' ? '選んだ' : '見送り'}</span>}
                {p?.why && <span className="muted small lab-log-w">{p.why}</span>}
              </span>
              <span className="lab-log-r">
                <Pct v={done ? s.r[h]! : (s.r.now ?? null)} />
                <span className="muted small num">{done ? `${h}日後` : s.held < 1 ? '翌朝から' : `途中 ${s.held}日`}</span>
              </span>
            </button>
          );
        })}
      </div>
      {list.length > 10 && (
        <button type="button" className="link-btn block" onClick={() => setAll(!all)}>
          {all ? '閉じる' : `もっと見る（${list.length} 件）`}
        </button>
      )}
    </Card>
  );
}

function Rules() {
  return (
    <Card>
      <details className="lab-rules">
        <summary>決めたルール（2026/12/31 に固定）</summary>
        <dl>
          <dt>本命の条件</dt>
          <dd>20 日で −10% 以下、直近 5 日も −3% 以下。市場全体の分が −3% 以下で、その銘柄だけの下げは小さい。悪材料が見つかったら外す</dd>
          <dt>買い方</dt>
          <dd>最初に出た日の翌朝・5 営業日後・10 営業日後の 3 回に分ける。合計 3〜5 銘柄、業種は分ける</dd>
          <dt>持つ期間</dt>
          <dd>20 営業日（約 1 ヶ月）</dd>
          <dt>やめる条件</dt>
          <dd>急落 {JUDGE_AT} 回で、本命が平均か TOPIX に負けている、または自分で選ぶと本命ぜんぶより悪いなら見直す。それまで条件は変えない</dd>
          <dt>過去に試した結果</dt>
          <dd>2010〜2026 年の急落 56 回。この買い方で平均 +1.9%、同じ買い方の TOPIX は +2.0%。つまり TOPIX を買うのと変わらなかった</dd>
        </dl>
      </details>
    </Card>
  );
}
