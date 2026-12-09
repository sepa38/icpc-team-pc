# icpc-team-pc

**An unofficial practice environment for ICPC regionals:** three teammates share one virtual "team PC" over VSCode Live Share. Only the keyboard holder can type, and solutions are judged by a local DOMjudge-compatible judge. The language environment matches the ICPC 2026 Asia Yokohama Regional (GCC 13, PyPy 7.3.15, the DOMjudge `submit` client). Past Yokohama problem sets are downloaded from the official ICPC Japan site on demand and are not included in this repository. The documentation is in Japanese.

---

ICPC アジア地区横浜大会の過去問を、**本番と同じ計算機環境**で、チーム 3 人が **1 台の PC を共有する形**で解くための練習環境です。3 人がそれぞれ自宅にいても、VSCode の Live Share でつないで本番に近い形で練習できます。

> [!NOTE]
> ICPC や ICPC 日本の運営とは関係のない**非公式**のプロジェクトです。問題文とジャッジデータはこのリポジトリに含めていません。使うときに `./icpc fetch` で ICPC 日本の公式サイトから取得します（[収録しているコンテスト](#収録しているコンテスト)）。

- **チームの PC**（`workstation` コンテナ）: Ubuntu 24.04.5 LTS / GCC 13 (g++ 13.3) / Python 3.9.18 (PyPy 7.3.15)
  - `compilecpp` `runcpp` `compilepython3` `runpython3`: 本番と同じコンパイル・実行オプション
  - `submit`: **DOMjudge 9.0.1 の公式 submit クライアントそのもの**（接続先 URL を設定しただけ）
  - `printfile`: 「印刷」すると Web の Printouts ページに届く
- **ジャッジ**（`domjudge` コンテナ）: DOMjudge 互換 API と、自チーム用の Web ページ（提出状況・スコア・Problemset）
- **キーボード権**（VSCode 拡張 `ICPC Keyboard`）: キーボードを持っている 1 人だけがコードを編集できる
- **リハーサル**: 横浜の問題とは別の簡単な 5 問で、本番と同じ手順を練習できる（リポジトリに同梱）

```
ホスト役の PC (Docker)
├── workstation コンテナ … チームの PC。VSCode (Dev Containers) で開き、Live Share で 3 人で共有
└── domjudge コンテナ   … ジャッジ。チーム用 Web: http://localhost:8022/team
```

## 必要なもの

| 誰が | 必要なもの |
| --- | --- |
| ホスト役（環境を動かす 1 人） | Docker（Docker Desktop など）、bash、VSCode と拡張機能「Dev Containers」「Live Share」 |
| 他のメンバー | VSCode と拡張機能「Live Share」、ブラウザ |

- 全員、拡張機能 **ICPC Keyboard** も入れます（手順は後述）
- **VSCode は全員 1.144 を使ってください。** 1.145.3 以降だと、Live Share に参加してもすぐ切れます（[microsoft/vscode#347801](https://github.com/microsoft/vscode/issues/347801)）。入手先は [TEAM_GUIDE.md](TEAM_GUIDE.md#1-用意するもの) を見てください。設定 `update.mode` を `manual` にして、自動更新も止めておきます
- 動作確認は Windows（WSL2 と Docker Desktop）で行っています。Linux と macOS でも動く想定ですが、確認はしていません

## クイックスタート

```sh
git clone https://github.com/sepa38/icpc-team-pc.git && cd icpc-team-pc
./icpc up                    # 初回はイメージのビルドに数分かかります
./icpc start                 # リハーサル（60 分）を開始
```

ブラウザで http://localhost:8022/team を開くと、問題文と提出状況が見られます。チームの PC には `./icpc shell` で入れます。VSCode と Live Share で 3 人で使う手順は、下の「準備」を見てください。

横浜の問題を解くときは、次のようにします。

```sh
./icpc use yokohama2022      # 初回は公式サイトからのダウンロードを確認されます
./icpc wipe-home             # （任意）チームの PC のファイルを消す
./icpc start                 # 開始（5 時間）
```

## 収録しているコンテスト

| ID | 内容 | 問題文・ジャッジデータ |
| --- | --- | --- |
| `rehearsal` | 練習用の 5 問（英語、60 分） | リポジトリに同梱（データは `./icpc up` で生成） |
| `yokohama2022` | ICPC 2022 Asia Yokohama Regional（5 時間） | `./icpc fetch yokohama2022`（約 110 MB） |
| `yokohama2023` | ICPC 2023 Asia Yokohama Regional（5 時間） | `./icpc fetch yokohama2023`（約 330 MB、展開後 約 1 GB） |

- `./icpc fetch` は、[ICPC 日本の過去の大会のページ](https://icpc.jp/about/history/)で公開されている問題文 PDF とジャッジデータを公式の URL からダウンロードします。中身が `contest.json` に書いた sha256 と一致することを確かめてから、`contests/<ID>/` に置きます。ダウンロードしたものは `.gitignore` で除外しているので、リポジトリには入りません
- `./icpc use` で切り替えるとき、まだ取得していなければ、その場でダウンロードするか聞かれます
- **ネタバレ注意**: `contests/<ID>/contest.json` には、問題名・時間制限・判定方法（専用ジャッジや対話型か）が書いてあります。ダウンロードした `problems.pdf` と `data/` も含めて、解く前のコンテストのフォルダは開かないでください。Web の Problemset も、コンテストが始まるまでは何も表示しません

## 準備（ホスト役）

### 1. 起動

```sh
./icpc up        # 初回はイメージのビルドに数分かかります
```

### 2. VSCode でチームの PC を開く

このフォルダを VSCode で開き、コマンドパレットから **Dev Containers: Reopen in Container** を実行します。
`/home/team`（チームのホームディレクトリ）がワークスペースとして開きます。

（`./icpc up` 済みなら **Dev Containers: Attach to Running Container…** → `icpc-team-pc-workstation-1` → フォルダ `/home/team` でも構いません）

どちらの方法でも、ユーザー **team** で接続されます。VSCode のターミナルで `whoami` と打って `team` と出れば OK です。

### 3. キーボード拡張を入れる

ブラウザで **http://localhost:8022/downloads/icpc-keyboard.vsix** をダウンロードし、Dev Container のウィンドウで、拡張機能ビューの「…」→ **VSIX からのインストール…** で入れます。
（コンテナ内のターミナルで `code --install-extension /opt/icpc/icpc-keyboard.vsix` でも構いません）

初回に表示名を聞かれるので入力してください（チーム内で区別できれば何でも構いません）。

### 4. Live Share で共有する

1. Live Share のセッションを開始し、招待リンクを他のメンバーに送る
2. **ターミナルを共有**する（読み取り/書き込み）。コンパイル・実行・提出はこのターミナルで行います
3. **サーバーを共有**する: Live Share パネルの「共有サーバー」→ ポート **8022**
   （ジャッジの Web ページとキーボード権のサーバです。ゲストは自分の PC の `localhost:8022` でアクセスできるようになります）

## 準備（他のメンバー）

メンバーには [TEAM_GUIDE.md](TEAM_GUIDE.md)（メンバー向けの使い方）を共有してください。要点は次のとおりです。

1. Live Share のリンクから参加する
2. ブラウザで **http://localhost:8022/team** を開く（ホストがポート 8022 を共有している必要があります）
3. **http://localhost:8022/downloads/icpc-keyboard.vsix** をダウンロードし、VSCode の拡張機能ビュー「…」→ **VSIX からのインストール…** で入れる
4. 表示名を入力する

- 共有されたポートが 8022 以外になった場合は、VSCode の設定 `icpcKeyboard.serverUrl` にその URL を入れてください
- メンバーのターミナル入力が遅れて見えるときは、メンバー側で設定 `terminal.integrated.localEchoEnabled` を `on` にします

## コンテストの開始・終了（ホスト役のターミナルで）

```sh
./icpc start              # 今すぐ開始（横浜は 5 時間、リハーサルは 60 分）
./icpc start 13:00        # 13:00 に開始
./icpc start +10          # 10 分後に開始
./icpc start --duration 180   # 3 時間のコンテストにする
./icpc status             # 残り時間・スコア・提出一覧・キーボードの使用時間
./icpc end                # 今すぐ終了
```

開始と同時に、Web の Problemset に問題文 PDF が、チームの PC の `~/samples/` にサンプル入出力が公開されます（開始前は見えません）。横浜のコンテストでは、チームの PC のホームにも `samples-A.zip` などが置かれます（後述の「コンテスト中」参照）。

## コンテストの切り替え

ジャッジは一度に 1 つのコンテストを扱います。`./icpc use <ID>` で切り替えます。

```sh
./icpc contests           # 一覧（* = いま使っているもの）
./icpc use yokohama2023   # 切り替え（ジャッジが再起動します）
./icpc use rehearsal      # リハーサルに戻す
```

- 提出・時計・印刷・キーボードの履歴は**コンテストごとに別々に保存**されます。切り替えても消えません（`./icpc reset` は今のコンテストの分だけを消します）
- 切り替えるとジャッジが再起動します。取得した直後の初回は専用ジャッジのコンパイルで 1〜2 分かかることがあります。開いている Web ページは自動で読み込み直され、VSCode の拡張機能も自動で再接続します。キーボード権もコンテストごとなので、切り替え後は取り直してください
- コンテストの実行中は切り替えられません（先に `./icpc end`。どうしても切り替えるときは `--force`）
- チームの PC のファイル（ホームディレクトリ）はすべてのコンテストで共通です。別のコンテストを始める前に `./icpc wipe-home` で消すと、本番前に PC が初期化されるのと同じ状態になります

### リハーサル

本番の前に、同じ環境で「書いて、提出して、判定を見る」ところまで練習できます。横浜の問題とは関係のない簡単な 5 問（問題文は英語、既定 60 分）です。

| 問題 | 内容 | 試せること |
| --- | --- | --- |
| A Welcome to Yokohama | a + b | コンパイル・実行・提出の一連の流れ |
| B Family Tree | 木の世代数（最大 20 万段） | 大きな入力、深い再帰（Python は再帰回数の上限に注意） |
| C Round Trip | 折れ線の長さ | 実数の出力（誤差 10⁻⁶ まで許容） |
| D Pair Sum | 和が s になる 2 数 | 答えが複数ある問題（専用ジャッジで判定） |
| E Treasure Hunt | 宝探し（二分探索） | 対話型の問題（出力のフラッシュ） |

## コンテスト中（チームの PC のターミナル）

| コマンド | 内容 |
| --- | --- |
| `compilecpp A.cpp` | `g++ -x c++ -g -O2 -std=gnu++20 -static -o a.out A.cpp` |
| `runcpp < ~/samples/A/1.in` | `./a.out` を実行 |
| `compilepython3 A.py` | `pypy3 -m py_compile A.py`（構文チェックのみ） |
| `runpython3 A.py < ~/samples/A/1.in` | `pypy3 A.py` で実行 |
| `submit A.cpp` | 提出（問題はファイル名、言語は拡張子から自動判定。`-p B` `-l cpp` で指定も可。`submit --help` 参照） |
| `printfile A.cpp` | 印刷（Web の **Printouts** ページで誰でも読める） |
| `icpc-help` | このコマンド一覧を表示 |

- サンプル: `~/samples/<問題>/1.in`, `1.ans`, `2.in`, …（読み取り専用。対話型の問題にはサンプルファイルはなく、説明の README.txt だけがあります）
- サンプル zip（横浜のコンテストのみ）: ホーム直下の `~/samples-A.zip`, `~/samples-B.zip`, …
  - 中身は zip の直下に `1.in`, `1.ans`, `2.in`, … が並ぶだけで、Web の Problemset からダウンロードできる zip と同じものです（DOMjudge と同じ形）。対話型の問題にはありません
  - チームの PC で動く `icpc-home-sync` が、開始時に置き、コンテストのリセット・切り替えで片付けます。消された zip は置き直しますが、チームが書き換えた zip には手を付けません（書き換えた zip は、別のコンテストに切り替えても残ります）
  - リハーサルでも置きたいときは、`contests/rehearsal/contest.json` に `"sample_zips_in_home": true` を足して、ジャッジを再起動（`docker compose restart domjudge`）してください
- 提出状況: http://localhost:8022/team（判定が出ると画面右下に表示。「Enable notifications」でブラウザ通知も可）
- 問題文: Web の **Problemset** から（各問題の statement ボタンで PDF の該当ページが開きます）
- `runcpp` / `runpython3` はジャッジに合わせてスタックサイズ無制限で実行します

### キーボード権（同時コーディングの禁止）

本番では PC が 1 台なので、コードを書けるのは 1 人ずつです。これを再現するため、VSCode のステータスバー左下に **いまキーボードを持っている人** が表示され、その人以外はエディタで入力できません。

| 操作 | 方法 |
| --- | --- |
| 取る / 離す | ステータスバーのキーボード表示をクリック、または `Ctrl+Alt+K` |
| 誰かが使用中のとき | クリック →「要求する」（持ち主に通知）/「強制的に取る」（離し忘れなど） |
| 離したとき | 要求していた人がいれば、その人に自動で渡ります |
| 要求されたとき | 通知の「渡す」ボタンで渡せます |

- 持っていない人の文字入力・貼り付け・切り取り・削除・Undo・行操作などはブロックされます（設定 `icpcKeyboard.mode`）
  - `input`（既定）: 入力をブロック。Live Share の同期や保存には影響しません
  - `readonly`: エディタを読み取り専用にする（より確実ですが、Live Share のホスト側が読み取り専用の間はゲストの保存が反映されない可能性があります）
  - `off`: 表示だけ（紳士協定）
- **ターミナルへの入力はロックできません**（紳士協定でお願いします）
- キーボードの受け渡し履歴と、コンテスト中の各人の使用時間は Web の **Keyboard** ページで見られます。拡張機能を入れられない人もここで取る・離すができます
- この拡張機能は、ワークスペース直下に `.icpc-contest` がある場合（= チームの PC の `/home/team`）だけ有効になります。他のプロジェクトでは何もしません

## 判定について

ICPC 2026 横浜大会の [Judging Notes](https://fileserv.icpc.jp/regional2026/judging-notes.pdf) に合わせています。

- 時間制限は問題文の値、メモリ 2 GB、出力 8 MB、プロセス数 64、スタック無制限、コンパイル 30 秒
- 出力の比較は空白の違いと大文字・小文字の違いを無視。ジャッジデータに専用ジャッジ・インタラクタが付属している問題はそれで判定（ジャッジの起動時にコンパイルします）
- 判定はテストケースを順に実行し、最初に失敗したケースの結果になります（ケースごとの結果は Web には出ません）
- ペナルティ: 不正解（TLE / RE / WA / OLE / NO-OUTPUT）1 回につき 20 分（正解した問題のみ）。CE はペナルティなし
- 終了後の提出も採点され、「時間外」としてスコアには含まれません（解き直し用）

本番との違い:

- 実行時間は**このホスト PC で計測**します（本番のジャッジは Google Compute Engine c4-highcpu-2）。判定には CPU 時間を使います
- 本番の DOMjudge は cgroup でメモリを制限しますが、ここでは特権なしのコンテナで動かすため、実メモリ（RSS）を監視して 2 GB を超えたら RE にしています
- 失敗したテストケースを知りたいときは `./icpc show 提出番号`（ネタバレ注意）

## 終了後・後片付け

```sh
./icpc export [DIR]   # チームの PC のホームディレクトリをホストにコピー（本番の「ファイルの持ち帰り」）
./icpc reset          # 今のコンテストの提出・印刷物・キーボード履歴を消して時計を戻す（もう一度やるとき）
./icpc wipe-home      # チームの PC のファイルを全部消す
./icpc down           # 停止（ファイルと提出は残ります）
```

その他: `./icpc shell`（チームの PC のシェル）、`./icpc rejudge ID...`、`./icpc logs`（ジャッジのログ）。

## コンテストを追加する

`contests/<ID>/contest.json` を置くと、ジャッジがコンテストとして認識します（ジャッジの再起動後）。既存の `contests/yokohama2022/contest.json` が見本です。

- `problems`: 問題ごとのラベル・名前・時間制限（秒）・サンプル数（テストケースを名前順に並べた先頭いくつがサンプルか）・問題文 PDF のページ・判定方法
- `validator.type`:
  - `default`: トークン比較（`float_tolerance` で実数の誤差を許容）
  - `checker`: 専用ジャッジ（`args` の順に in / out / ans のパスを渡し、終了コード 0 が正解）
  - `domjudge`: DOMjudge の出力検証器（`in ans feedbackdir < out`、終了コード 42 が正解、43 が不正解）
  - `interactive`: DOMjudge のインタラクタ
  - いずれも `source` に、`data/` からの相対パスで C++ のソースを書きます
- `download`: 問題文 PDF（`problems.pdf`）とジャッジデータの zip（`data`）の URL、sha256、サイズ。`strip_components` は zip の中の余分なフォルダの段数です
- ジャッジデータは `data/<ラベル>/` に `*.in` と `*.ans` の組で置きます

公式に公開されている問題であっても、問題文やジャッジデータそのものをこのリポジトリに追加するのはやめてください（`download` で公式の URL を指す形にしてください）。

## ファイル構成

```
icpc                         ホスト用の管理コマンド
compose.yaml                 コンテナ構成
contests/<ID>/contest.json   コンテストの設定（ネタバレ注意: 問題名・時間制限・判定方法など）
contests/<ID>/problems.pdf   問題文（./icpc fetch で取得。リハーサルは同梱）
contests/<ID>/data/          ジャッジデータ（同上。ジャッジに読み取り専用でマウントし、チームの PC や提出からは見えません）
contests/rehearsal/tools/    リハーサルのデータ生成 gen.py（想定解を含むのでネタバレ注意）と PDF 生成 make_pdf.sh
docker/Dockerfile            base（言語環境）/ vsix / workstation（チームの PC）/ judge
docker/base/bin/             compilecpp runcpp compilepython3 runpython3
docker/workstation/          submit（DOMjudge 9.0.1 公式クライアント, GPL）, printfile, icpc-home-sync, ホームの初期ファイル
docker/judge/app/            ジャッジサーバ（Flask）: API・Web・採点・キーボード権
docker/judge/judgectl        ジャッジ管理 CLI（./icpc から呼ばれる）
docker/judge/fetch.py        問題セットの取得（./icpc fetch から呼ばれる）
.devcontainer/               VSCode Dev Containers の設定
vscode-extension/            ICPC Keyboard 拡張（Docker のビルドで .vsix にパッケージされます）
```

## 既知の制約

- キーボードを持っていない人の入力は、VSCode の入力コマンドを横取りして止めています。VSCode の版や、Vim 系などキー入力を横取りする拡張機能との組み合わせによっては効かないことがあります（その場合は `icpcKeyboard.mode` を `readonly` に）
- ブラウザ版 VSCode（vscode.dev）から Live Share に参加した人は拡張機能を入れられないため、Web の Keyboard ページで代用してください
- ジャッジと VSCode などが同じ PC で動くので、PC が重いと実行時間がぶれることがあります

## ライセンス

- このリポジトリのコードとリハーサルの問題: [MIT License](LICENSE)
- `docker/workstation/submit`（DOMjudge の submit クライアント）: GPL v2 以降。詳しくは [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)
- 横浜大会の問題文・ジャッジデータ: このリポジトリには含まれていません。著作権は作成者と大会の主催者にあります。`./icpc fetch` は、公式サイトで公開されているファイルを利用者の手元にダウンロードするだけです
