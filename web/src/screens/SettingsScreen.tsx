import { useRef, useState } from 'react';
import type { DataState } from '../lib/data';
import * as backup from '../lib/backup';
import * as drive from '../lib/drive';
import { Card, TopBar } from '../components/ui';
import type { Nav } from '../App';
import { CHANGELOG, VERSION } from '../lib/changelog';

export default function SettingsScreen({ state, nav }: { state: DataState; nav: Nav }) {
  const d = state.data;
  return (
    <>
      <TopBar title="設定" onBack={nav.back} />

      <Card title="銘柄リスト">
        <p className="small">
          置き場所: <strong>GitHub の config/watchlist.csv</strong>
          <br />
          <span className="muted">
            {d ? `${d.sectors.length} セクター・${d.stocks.length} 銘柄` : ''}。変えたいときは Claude に「◯◯を足して／外して」と頼めば直して反映する。
            自分で直すなら GitHub アプリでこのファイルを編集して commit（すぐ再計算される）。
          </span>
        </p>
        {d?.watchlist.edit_url && (
          <a className="btn" href={d.watchlist.edit_url} target="_blank" rel="noreferrer">
            GitHub で開く
          </a>
        )}
        {!!d?.watchlist.notes.length && (
          <ul className="warn-text small">
            {d.watchlist.notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        )}
      </Card>

      <Card title="計算">
        {d && (
          <p className="small">
            最終計算 {d.generated_at.replace('T', ' ').slice(0, 16)}（{d.run.elapsed_sec} 秒）
            <br />
            Gemini の呼び出し {d.run.gemini_calls} 回
            {d.picks?.usage && d.picks.asof === d.asof && (
              <>
                <br />
                Gemini の見立て（{d.picks.model}） {d.picks.usage.calls} 回
                {d.picks.usage.yen != null && `・目安 約 ${Math.round(d.picks.usage.yen)} 円`}
              </>
            )}
            {!!d.run.gemini_errors.length && <span className="warn-text"><br />Gemini のエラー: {d.run.gemini_errors[0]}</span>}
          </p>
        )}
        {d?.run.workflow_url && (
          <a className="btn" href={d.run.workflow_url} target="_blank" rel="noreferrer">
            今すぐ再計算（GitHub で Run workflow）
          </a>
        )}
      </Card>

      <Backup />

      <Card title="見かた">
        <div className="help small">
          <p>
            <strong>内訳</strong>: 騰落率を「TOPIX の分（地合い）」「セクターの分」「個別の分」に分けたもの。3 つを足すと騰落率になる。
          </p>
          <p>
            TOPIX の分 ＝ β × TOPIX の騰落率。β はその銘柄が TOPIX にどれだけ連動するか（直近 1 年）。TOPIX は 1306（連動 ETF）の値。
            日経平均は半導体の比重が大きく、半導体の下げが「地合い」に数えられてしまうので、物差しは TOPIX にしている。
            <br />
            セクターの分 ＝ 同じセクターの他の銘柄（中央値）の動きから、TOPIX の分を引いたもの。
            <br />
            個別の分 ＝ 残り。決算や材料など、その会社だけの理由。
          </p>
          <p>
            <strong>◎ 買い候補</strong>: 20 日で −6% 以上下げ、その大半が地合い（TOPIX）とセクターにつられたもの（個別の分が −4% より小さい）。
            Gemini が個別の悪材料を見つけた銘柄は外す。
            一度買い候補になったら、20 日の下げが −5% より戻るまでは続ける（毎日出たり消えたりしないように）。
          </p>
          <p>
            <strong>厳選</strong>: 買い候補のうち、20 日で −10% 以上下げて、直近 5 日もまだ −3% 以上下げているもの。1〜2 週間で手放す前提の 10 日向け。「業種安」と付くものは、市場は下げておらず業種だけの下げ。過去の成績は良くなかった。
            約 4 年のやり直しで 10 日後に TOPIX より平均 +1.2%（買い候補全体は +0.2%）。そのかわり出るのは 4 日に 1 日くらい。
          </p>
          <p>
            <strong>⚠ 要注意</strong>: 個別の分が −5% 以下で、下げの主因になっているもの。一度出たら個別の分が −4.5% より戻るまで続ける。
          </p>
          <p>
            <strong>↗ 初動候補</strong>: 上がり始めの形。50 日線・200 日線より上の上昇トレンドで、
            もみ合いで値幅が縮んだあと（ボリンジャーバンド幅が過去 120 日の下位 25%）、直近 3 日で 60 日高値を抜けたもの。
            50 日線から 15% 以上離れた「走った後」は外す。出来高（50 日平均の 1.5 倍以上）・TOPIX より強い・セクターも強い、は参考として表示。
            Gemini が上昇のきっかけになる好材料を調べる。だましも多いので、抜けた高値を割ったら撤退が前提。
          </p>
          <p className="muted">判断材料であって投資助言ではない。株価は東証の終値（夜間取引は含まない）。</p>
        </div>
      </Card>

      <Changelog />
    </>
  );
}

function Backup() {
  const [msg, setMsg] = useState('');
  const [busy, setBusy] = useState(false);
  const [files, setFiles] = useState<drive.DriveFile[] | null>(null);
  const [connected, setConnected] = useState(drive.isConnected());
  const input = useRef<HTMLInputElement>(null);

  const run = async (fn: () => Promise<string | void>) => {
    setBusy(true);
    setMsg('');
    try {
      const m = await fn();
      if (m) setMsg(m);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
    } finally {
      setConnected(drive.isConnected());
      setBusy(false);
    }
  };

  const save = () =>
    run(async () => {
      const r = await backup.saveOutside();
      return r === 'shared' ? '共有先に渡しました' : r === 'downloaded' ? 'ダウンロードに保存しました' : undefined;
    });

  const restore = (data: unknown) =>
    run(async () => {
      const replace = window.confirm('今の記録を消して置き換えますか？\n「キャンセル」なら、足りない記録だけ足します。');
      const n = await backup.restoreAll(data, replace ? 'replace' : 'merge');
      return `${n} 件を復元しました`;
    });

  const last = drive.lastBackupAt();
  const st = backup.useBackupState();

  return (
    <Card title="バックアップ">
      <p className="small">
        {st?.dirty ? (
          <strong className="warn-text">⚠ まだ外に保存していない記録があります</strong>
        ) : st?.at ? (
          <strong className="hold-ok">✓ 今の記録は保存済み</strong>
        ) : (
          <strong>まだ保存していません</strong>
        )}
        {st?.at && <span className="muted">（前回 {new Date(st.at).toLocaleString('ja-JP')}）</span>}
      </p>
      <p className="muted small">
        売買の記録・ピン留め・見直しライン・預り金は、この端末の中にだけある。「外に保存」で共有メニューが開くので、ドライブを選べば残せる。
      </p>
      {drive.driveAvailable ? (
        <>
          <p className="small">
            Google ドライブ: {connected ? '接続中' : '未接続'}
            {last && <span className="muted">・前回 {new Date(last).toLocaleString('ja-JP')}</span>}
          </p>
          <div className="btn-row">
            <button
              type="button"
              className="btn primary"
              disabled={busy}
              onClick={() =>
                void run(async () => {
                  if (!(await backup.saveToDrive(true))) return;
                  return 'ドライブの「セクター観測」フォルダに保存しました';
                })
              }
            >
              {connected ? '今すぐバックアップ' : '接続してバックアップ'}
            </button>
            <button
              type="button"
              className="btn"
              disabled={busy}
              onClick={() =>
                void run(async () => {
                  const t = await drive.getToken(true);
                  if (t) setFiles(await drive.listBackups(t));
                })
              }
            >
              ドライブから復元
            </button>
          </div>
          {files && (
            <ul className="preview-list small">
              {!files.length && <li>バックアップはまだありません</li>}
              {files.map((f) => (
                <li key={f.id}>
                  <button
                    type="button"
                    className="link-btn"
                    onClick={() =>
                      void run(async () => {
                        const t = await drive.getToken(true);
                        if (t) await restore(await drive.download(t, f.id));
                      })
                    }
                  >
                    {new Date(f.createdTime).toLocaleString('ja-JP')}
                  </button>
                </li>
              ))}
            </ul>
          )}
          <p className="muted small">接続中（1 時間）は、記録を変えるたびに自動で保存する。切れたあとは「今日」の画面でお知らせする。</p>
        </>
      ) : (
        <p className="muted small">記録を変えると「今日」の画面でお知らせする。Google ドライブへの自動保存は、連携の設定をすると使える。</p>
      )}
      <div className="btn-row">
        <button type="button" className="btn" disabled={busy} onClick={() => void save()}>
          外に保存
        </button>
        <button type="button" className="btn" disabled={busy} onClick={() => input.current?.click()}>
          ファイルから戻す
        </button>
      </div>
      <input
        ref={input}
        type="file"
        accept=".json,.txt,application/json,text/plain"
        hidden
        onChange={async (e) => {
          const f = e.target.files?.[0];
          e.target.value = '';
          if (!f) return;
          let data: unknown;
          try {
            data = JSON.parse(await f.text());
          } catch {
            setMsg('ファイルを読めませんでした（バックアップではないか、途中で切れています）');
            return;
          }
          await restore(data);
        }}
      />
      {msg && <p className="small">{msg}</p>}
    </Card>
  );
}

/** バージョンと改定履歴。新しい順に 5 つ、「すべて見る」で全部 */
function Changelog() {
  const [all, setAll] = useState(false);
  const list = all ? CHANGELOG : CHANGELOG.slice(0, 5);
  const md = (d: string) => `${Number(d.slice(5, 7))}/${Number(d.slice(8, 10))}`;
  return (
    <Card title="バージョンと改定履歴" action={<span className="num ver">v{VERSION}</span>}>
      <ol className="changelog">
        {list.map((r) => (
          <li key={r.v}>
            <span className="cl-v num">{r.v}</span>
            <span className="cl-d num">{md(r.date)}</span>
            <span className="cl-items">
              {r.items.map((t) => (
                <span key={t}>{t}</span>
              ))}
            </span>
          </li>
        ))}
      </ol>
      {CHANGELOG.length > 5 && (
        <button type="button" className="link-btn block" onClick={() => setAll(!all)}>
          {all ? '閉じる' : `すべて見る（${CHANGELOG.length} 件）`}
        </button>
      )}
    </Card>
  );
}
