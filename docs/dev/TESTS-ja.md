# テストの流し方

この文書は、テストを全部流す手順、前からある既知の違い、次に全部流す人への申し送りをまとめる。テストを流した記録は [docs/dev/TESTS-RECORD-ja.md](TESTS-RECORD-ja.md) にある（2026-11-22 に、ここから移した）。コミットメッセージには、その変更を何で確かめたかを短く書く。「全部流す」のすべてを流したときは、誰が流しても、その結果を記録（docs/dev/TESTS-RECORD-ja.md）に 1 行足して、ふつうのコミットにする（結果を書くためだけの空のコミットは作らない）。一部だけを流したとき（変更に関わるテストだけ、ある VM を除いたもの）は、コミットメッセージに書くだけにし、ここには記録しない。

## 流し方

どのテストも、違いがなければ、各テストの `== 名前` の行だけを出す。`-j N` は N 個ずつ並べて流す。

終了ステータスは、違いがあっても 0 のことが多い（suite の決まりは、出力の行だけ。conjs/test/compare.sh だけは、違いがあれば 1 で終わる。M4 のレビュー、shima3/conma#111）。違いがあったかを終了ステータスで知りたいとき（エージェントが流すときなど）は、CI と同じように .github/ci-suite.sh で流す：`.github/ci-suite.sh "既知の違いのテストの名前" conjs/test/run_all.sh`。見出しのほかに行があれば、そのテストの名前を出して 1 で終わり、既知の違いの名前を渡したテストの違いは、失敗にしない（下の「CI（GitHub Actions）」）。たとえば、ホストのランタイムが読み込まれず、ホストの関数がすべて ConMa 版で動いたときは、step20 (host) に違いが出るだけで、conjs/test/run_all.sh は 0 で終わる（M4 のレビュー、shima3/conma#110）。

### 先に作るもの

| 作るもの | コマンド | 要るテスト |
|---|---|---|
| Rust VM | `cd vm && cargo build --release` | `CONMA_VM=rust`、ConSh のモジュール（`conma build`） |
| wasm 版の VM と web のファイル | `consh/js/build.sh`（VM だけなら `vm/wasm/build.sh`） | `CONMA_VM=wasm`、consh/js/test |
| 変換版の VM | `bench/build.sh` | `CONMA_VM=transpiled` |
| ConSh の Rust 版（なくてもよい） | `cd consh/rust && cargo build --release` | `CONSH_IMPL=rust` |

* ブランチを切り替えたり pull したりすると、ソースの時刻が変わる。VM がソースより古いと `consh/bin/consh` が警告を出すので、作り直してから流す。
* wasm 版は、`vm/src` か `vm/wasm` を変えたら `consh/js/build.sh` で作り直す。古いまま流すと、VM の出すメッセージが古く、ログと違う（2026-11-15 に、名前を変える前の wasm 版で test/fast1 が違った）。
* 変換版の VM は、前に作ったときから、モジュールと VM に関わるファイルが変わっていなければ、作り直さずに使ってよい（2026-11-18。作り直しに、Apple M1 で約 18 分かかる。m1/transpiled-build で、変換したコードを Rust のモジュールに分けて LLVM が並べて最適化できるようにするまでは、M4 で約 28 分、M1 で約 40 分かかっていた）。前に作ったときのコミットを覚えておき（記録の行に「変換版の VM は 1a2b3c4 で作ったもの」と書く）、次が何も出さないことで見る：`git diff --stat 1a2b3c4 HEAD -- vm include bin consh/include bench test/transpiled`（VM と変換器、標準ライブラリ、フロントエンド、ConSh の最適化版、bench/ と test/transpiled のモジュール）。そのうえで、ConSh のモジュールに変換したコードが使われることを、`CONMA_VM=transpiled CONMA_TRANSPILED_REPORT=1 consh/bin/consh` で（`transpiled code: used`）確かめる。rustc を新しくしたときと、`CONMA_BENCH_REFERENCE=1` で参照版も入れて流すときは、作り直す。テストのためだけに作り直すときは、`CONMA2RUST_COMPACT=1 bench/build.sh` で作ってよい（M1 で約 15 分。変換したコードが短く、ConSh が最大 2% ほど遅い。vm/README.md）。そうして作った VM は、記録の行に「`CONMA2RUST_COMPACT=1` で作ったもの」と書き、ベンチマークには使わない。
* 変換版の VM には、`bench/build.sh` を動かしたときにキャッシュのディレクトリ（`bin/cache-dir`）にある ConSh のモジュールが組み込まれる。ConSh のテストを変換版の VM で流すときは、先に Rust VM で consh/test を流してモジュールを作っておき、それから `bench/build.sh` を動かす。ほかの suite と並べて流すときも、`bench/build.sh` は、consh/test などで ConSh のモジュールを作り直し終えてから始める（ConSh のソースが変わった後に、前のモジュールのまま作ると、consh/test が「the transpiled code of this program was made from another version of its module」の警告を出して、変換したコードを使わない。2026-11-19 の 442e41d の記録）。作った後は、`CONSH_IMPL=conma CONMA_TRANSPILED_REPORT=1 CONMA_VM=transpiled consh/bin/consh <スクリプト>` が `transpiled code: used` を出すことを確かめる。

### 全部流す

```
test/run_all.sh -j 6                                   # Python VM（基準）
CONMA_VM=rust test/run_all.sh -j 6
CONMA_VM=wasm test/run_all.sh -j 3
CONMA_VM=transpiled test/run_all.sh -j 6
CONMA_VM=rust consh/test/run_all.sh -j 6               # ConSh の最適化版
CONMA_VM=rust CONSH_IMPL=reference consh/test/run_all.sh -j 6   # ConSh の参照版
CONMA_VM=wasm consh/test/run_all.sh -j 3
CONMA_VM=transpiled consh/test/run_all.sh -j 6
consh/js/test/run_all.sh
sjs/test/run_all.sh
conjs/test/run_all.sh                                  # ConJS（wasm 版の VM だけ。段階 P10、2026-11-25 から）
CONMA_LANG_SH=1 conjs/test/run_all.sh                  # bin/lang の bash の道（ふだんは bin/lang.cjs を通る。CI は流さない）
```

* ConJS のブラウザのページは、CI にブラウザがないので、手で確かめる（docs/dev/CONJS-HOST-PLAN.md の 32 節、段階 H7）：`conjs/web/build.sh` の後、`python3 -m http.server -d conjs/web -b 127.0.0.1 8768` で出し、bench.html の「すべて測る」で、出力の列がすべて「同じ」になること、stars.html?hostreport で遊ぶと、ブラウザのコンソールに `conjs: host: ` の行が出ること。conjs/test/run_all.sh は、step20 を、Node.js で new Function を止めて（`--disallow-code-generation-from-strings`）もう一度流す（== step20 (no eval)。eval を止めたページの代わり）。
* 標準ライブラリの参照版で test/ を流すときは、`CONMA_REFERENCE=1` を付ける（reference/README-ja.md）。下の既知の違いがある。
* consh/test は、`CONSH_IMPL` がなければ ConMa 版の最適化版を試す（consh/test/common.sh）。`CONMA_VM` がなければ、ConSh は Rust 版の VM を使う（作っていなければエラー。Python 版の VM で流すときは `CONMA_VM=python`）。

### CI（GitHub Actions）

PR ごとと alpha への push ごとに、GitHub Actions が、速い suite を Linux と macOS で流す（.github/workflows/ci.yml、2026-11-22 から。docs/dev/CONTRIBUTING.md の Tests）。流すのは、Rust 版と wasm 版の VM の test/、Rust 版と wasm 版の VM の consh/test、consh/js/test、sjs/test、wasm 版の VM の conjs/test、vm の `cargo test --release`、test/host-api.sh。それぞれを .github/ci-suite.sh で流し、下の既知の違いのほかに違いがあれば失敗にする（既知の違いが出なくても失敗にはしない）。既知の違いの表を変えたら、ci.yml の、その suite の行も変える。Python 版と transpiled VM、ConSh の参照版と Rust 版、`CONMA_REFERENCE=1` は流さないので、CI が通っても Full Test の代わりにはならず、記録（docs/dev/TESTS-RECORD-ja.md）にも書かない。Windows では、下の「Windows（I7）で流す」のとおりに用意して、vm の `cargo test --release --lib` と、Rust 版の VM の test/、consh/test、sjs/test、wasm 版の VM の conjs/test を流す（段階 P10 から、conjs/test は wasm 版。既知の違いは、下の表の I7 の行。段階 P6c から。docs/dev/PLATFORM-PLAN-ja.md の 4.11 節）。

### Windows（I7）で流す

2026-11-22 から（段階 P6c。docs/dev/PLATFORM-PLAN-ja.md の 4.11 節と 8.13 節）。Git Bash で流す。ここの suite を、ここに書いたどの VM でもすべて流すことを、**Windows Test** と呼ぶ（2026-11-23。docs/dev/CONTRIBUTING.md の Tests）。I7 が i7/test で流し、記録（docs/dev/TESTS-RECORD-ja.md）に行を足す。Full Test とは違い、申し送りは消さず、main にもマージしない。

* clone は `git clone -c core.autocrlf=false -c core.symlinks=true` で作る（CRLF の台本は bash で動かず、CRLF のログは VM の出力と合わない。シンボリックリンクには Windows の開発者モードが要る）。今ある clone なら、`git config core.autocrlf false`、`git config core.symlinks true` の後に `git rm -q --cached -r . && git reset -q --hard` で取り出し直す。
* 本当の Python 3 が要る（Python 版の VM を使わなくても、bin/includer などの道具が Python で動く）。python.org の版を入れ、その python.exe を同じディレクトリに python3.exe として写し、そのディレクトリを PATH の先頭に置く（PATH の `python3` は、ふつうは Microsoft Store を開くアプリ実行エイリアス）。
* PATH に cargo（`$HOME/.cargo/bin`）と Node.js も置く。`MSYS=winsymlinks:nativestrict` を付ける（test/step16 と step23 の `ln -s` が、本当のシンボリックリンクを作るように）。
* `CONMA_VM` を必ず付ける（bin/vm の既定は Python 版の VM で、Windows では動かない。パイプを `select` で待つため）。Python 版の VM の列は流さない。
* 台本は、`cygpath` があれば（Git Bash）、`pwd` と一時ディレクトリを VM が書く形（`C:/Users/...`）にする（test/common.sh、consh/test/common.sh）。
* wasm 版の VM のホスト（vm/wasm/vm-node.js）は、Windows では、パスを VM が書く形にして渡し、Node.js の errno を Unix の番号にし、コマンドを PATH（`;` で区切る）から `.exe` を付けて探し、引数をネイティブの VM と同じく引用する（2026-11-23 から）。

```
export PATH="$LOCALAPPDATA/Programs/Python/Python315:$HOME/.cargo/bin:$PATH" MSYS=winsymlinks:nativestrict
(cd vm && cargo build --release && cargo test --release --lib)
CONMA_VM=rust test/run_all.sh -j 8
CONMA_VM=rust consh/test/run_all.sh -j 6
sjs/test/run_all.sh
vm/wasm/build.sh                                       # wasm 版の VM（2026-11-23 から）
CONMA_VM=wasm test/run_all.sh -j 4                     # CI の windows ジョブは流さない
CONMA_VM=wasm consh/test/run_all.sh -j 4               # CI の windows ジョブは流さない
conjs/test/run_all.sh                                  # ConJS（wasm 版の VM。段階 P10 から。CI の windows ジョブも流す）
CONMA_LANG_SH=1 conjs/test/run_all.sh                  # bin/lang の bash の道（CI の windows ジョブは流さない）
```

## 既知の違い

これらは前からある違いで、変更の誤りではない。これ以外の違いが出たら、誤りを疑う。

| VM や版 | テスト | 理由 |
|---|---|---|
| wasm 版 | test/step40 | ログはネイティブの VM のもので、JavaScript のある wasm 版では case1 の呼び出しが Stream を受け取る（docs/dev/ROADMAP.md の Step 40） |
| wasm 版 | consh/test の step17 | JavaScript のない版の `js` のテストで、wasm 版には JavaScript があるので、メッセージと `$?` が違う（`JavaScript is disabled`、2） |
| wasm 版 | consh/test の step8 | VProc を切り替える時の細かい所による（docs/dev/FAST-PLAN-ja.md の 3.3） |
| wasm 版（ときどき） | consh/test の step12 の case8 | 疑似端末で Ctrl-C を押すテストで、Ctrl-C の後にプロンプトが 2 回出て、その後の出力が 1 つずつずれる（GitHub Actions の Ubuntu で 2 回、macOS で 1 回。2026-11-22）。ConSh の対話モードの競り合いで、前景の sleep が終わった後に VM が SIGINT に気づくと、見張りの VProc（consh/include/consh_repl.se の Repl_watch）は、実行中のコマンドがないので、プロンプトで押した Ctrl-C として、改行と新しいプロンプトを出し、読みかけの入力を捨てる。wasm 版（Node.js）では、SIGINT と子の終わりが別のイベントで来るので、順序が入れ替わることがある。遅れた SIGINT と、新しいプロンプトで押した Ctrl-C を見分ける方法を決めるまで、既知の違いにする |
| どの VM でも、機械が混んでいるとき | test/step31 | SIGINT を 2 回送るテストで、混んでいると 2 回が 1 回にまとまることがある。単独で流せば通る（`-j 8` の wasm 版で見られた） |
| 標準ライブラリの参照版（`CONMA_REFERENCE=1`） | test/step18 の case12、step20 の case15、step21 の case6、fast3、fast9 | util.se そのものに依るログ：エラーの位置が reference/util.se の行になる、数える時点のステップがずれる、印を付けた Body の数や大域の番号が違う（reference/README-ja.md） |
| ConSh の Rust 版（`CONSH_IMPL=rust`） | consh/test の examples | Rust 版は `(( ))` を読めず、consh/examples/nbody.sh が `expected a command, but found '('` で止まる（nbody.sh を足した 2026-11-15 から） |
| Windows（I7）のネイティブの VM と wasm 版 | test/ の step11、13、14、15、16、23、consh/test の examples と step16 | Unix の絶対パス（`/bin/sh`、`/bin/cat`、`/bin/echo`、`/usr/bin/env`、`/usr/bin/true`、`/usr/bin/grep` など）でプログラムを起動する。Windows にそのパスはない（2026-11-22 から。段階 P6c。wasm 版は 2026-11-23 から） |
| Windows（I7）のネイティブの VM と wasm 版 | test/step11 の `/etc/hosts`、test/step16 の `realpath /` | `Permission denied` でなく `No such file or directory`（Windows に /etc/hosts はない）。`/` の realpath は `C:/` |
| Windows（I7） | test/step21 の case5 と case6 | memcheck.py が Python 版の VM を使う（Windows では動かない） |
| Windows（I7） | test/step31、test/step33 の case4、consh/test/step12 の case7 と case8 | Git Bash の `kill -INT` は Windows のプログラムに届かず、Python に pty がない。流さず、その旨を 1 行出す |
| Windows（I7）の wasm 版 | test/fast7 の case7 と case14 | Git Bash の `kill -INT` は Windows のプログラムに届かず、wasm 版は終わらない関数を呼び続ける。流さず、その旨を 1 行ずつ出す（ネイティブの VM は WebAssembly がないので、すぐ終わり、ログのとおり） |
| Windows（I7） | test/step32 | Git Bash の `ps` に `-o` がない。`another group` でなく `same group` |
| Windows（I7） | consh/test の step2 | `words` はシバンで始まる台本で、Windows はそれを直接起動できない。MSYS の `sh` がシグナルで終わると、終了コードは 143 でなく 3840 |
| Windows（I7） | consh/test の step3、step4、step11 | 外部のコマンドの `pwd`（Git Bash）が `/c/...` の形を書き、`cd /` の後は `/c`。step11 は、その形のパスの glob が一致しない |
| Windows（I7） | consh/test の step6 | `/dev/nul?` の glob が一致しない（Windows に /dev はない） |
| Windows（I7） | consh/test の step13 と step14 | lsof がない（台本がその旨を出す） |
| Windows（I7） | （テストにはない） | MSYS（Git Bash）のプログラムは、引用符の中の `\\` を 1 つの `\` に読むので、ConMa が渡す引数の 2 つ続く `\` は 1 つで届く（Windows の C ランタイムと MSYS の両方に合う書き方がない。vm/src/sys/windows.rs の `add_args`） |

## 申し送り

次に全部流す人への申し送り。作業した人が、作業のブランチの見出し（`### m4/chan` など）の下に書いて alpha にマージし、テストの担当者は、その見出しを含む alpha を自分のブランチ（`m2/test` など。機械と `test`）で全部流して確かめたら、その見出しの行を消して記録（docs/dev/TESTS-RECORD-ja.md）の行を足す（docs/dev/CONTRIBUTING.md の「Branches and Git settings」）。見出しを書かないのは、変えたファイルがすべて文書（docs/dev/CONTRIBUTING.md の Branches の 5 の、`docs/` と `.github/` の下のファイルと、`*.md`）で、ベンチマークも頼まないブランチだけ（2026-11-21 から。設計の案など。変えたものは、コミットのメッセージと PR にある）。ほかのファイルを 1 つでも変えたブランチには、どの suite も読まないと思うファイル（`.gitignore`、見本のページなど）だけでも、見出しを書く（テストの担当者は、それも含めて全部流すので、何が変わったかを知る必要がある）。Full Bench（Full ConMa Bench、Full ConSh Bench、Full SJS Bench、Full ConJS Bench）も、ここで「ベンチマーク：」で始まる行で頼む。行には、4 つのどれか、測るコミット（7 桁。前後を比べるなら前のコミットも）、版（最適化版＋transpiled VM など）を書き、測る人は書かない。Full Bench は、ディレクトリのすべてのベンチマークを、書いた版だけで測る（すべての版で流す Full Test とは違う。版を書かなければ、表が比べるすべての版）。誰がいつ測るかはユーザーが決め、測る人は、その行を見ただけでは始めない。Full Bench でない測り直しは、変更した開発者が、ユーザーの指示を待たずに自分で測る（2026-11-18 から。それまでは、どの測り直しもここで頼んでいた）。その行は、測った人が、測ったブランチ（`m2/bench-1a2b3c4` など。機械と、測ったコミットの 7 桁）で消すまで残し（テストが済んでも消さない）、見出しは、その下の行がすべてなくなったときに消す（同じ文書の「Benchmarks」）。全部流している間に alpha に入ったブランチの見出しは、次に流すまで残す（記録には流したコミットだけを書く）。2026-11-16 までは、作業のブランチを作らずに alpha に書いていたので、見出しは alpha にした。見出しの下には「種類：」の行を書き、機能（機能を足した）、直し（直しただけ）、両方、なし（テスト、ベンチマーク、ワークフローだけ）のどれかを書く。テストの担当者は、Full Test で消す見出しのこの行を見て VERSION を上げる（2026-11-24 から。docs/dev/CONTRIBUTING.md の Versions）。

### m1/host-new-error（shima3/conma#108）

* 種類：両方（段階 H10b。ホストの関数の中の `new Error(...)` などの組み込みのエラーを、VM で作らずにホストで作る。直しでもある：これまでは、1 回の呼び出しの中で `throw new Error(...)` を繰り返すと、回数の 2 乗の時間がかかった。docs/dev/CONJS-HOST-PLAN.md の 40 節）。
* sjs/include/sjs_host.se：組み込みのエラーの `new` を `$newE(P_$Error, [...])` にする。`$errP` が、プロトタイプにクラスの名前 `"$Error"` などを置く。conjs/include/conjs_class.se：`Conjs_error_class` が、記録をホストの表に `"$Error"` などの名前で置く（`Conjs_hostfn_class`）。
* conjs/test/step20/case13.host.txt から `check` の行を消し、case13.con.js の冒頭のコメントを直した（行の数は同じ）。
* M1 が流したもの：conjs/test、conjs/test/compare.sh、sjs/test、consh/js/test。試しのプログラム（q104〜q108）を `CONMA_NO_HOSTJS=1` と比べた（40 節の Checked）。`new Error` のループ、conjs/bench/exceptions、起動を alpha d6d089d と交互に 3 回（40 節の Measured）。
* M4 が流したもの（75d63f8、指摘なし）：同じ 4 つと、前の試しのプログラム（H9、H10、H9b）と、新しい g1〜g8（5 つの組み込みのエラーと、いろいろな `message`、ConMa の呼び返しが投げたエラー、`Bad` とまぜて 30,000 回、`new Error` を書いていない関数がエラーを返す形）を ConMa 版と比べ、違うのは 37 節の n11 だけだった。`new Error` のループ（9,000 回）は、alpha bcafeb1 の 5.6〜5.7 秒に対して 0.17 秒。
* 流していないもの：test/ と consh/test（vm/ と include/ は変えていない）、Python 版と transpiled VM（ホストの関数がない）、Windows、ページ。

### m1/session-a（shima3/conma#110）

* 種類：直し（docs/dev/CONJS-SESSION-PLAN.md の段 A。ホストの関数が VM に渡るたびに、`$refresh` が受け取った写しのすべてを読み直していたのを、VM が変えた節の写しだけを読み直すようにした。渡る回数の 2 乗の時間のうち、3 つの分の 1 つが減る）。
* vm/wasm/conma.js：セッションが、VM のメッセージが変えた節（`msg.w`）を一度ずつ覚え、`rt.changed()` が渡す。sjs/include/sjs_host.se：写しの元の節（配列の items と length、オブジェクトの props と keys も）に、symbol `$CPY` で写しを置き（`$owns`）、`$refresh` は `rt.changed()` の節の写しだけを読み直す。`$outv` が作った節も `$memo` に入れ、ConMa から戻ると、元の値そのものになる（M4 のレビューの 1。前は 2 つ目の写しになっていた）。
* conjs/test/step20/case21 を足した（ホストで作った配列、オブジェクト、クラスのオブジェクトを ConMa が持って変え、ホストで読み直す）。
* M1 が流したもの：conjs/test、conjs/test/compare.sh、sjs/test、consh/js/test。試しのプログラム（q104〜q108）を `CONMA_NO_HOSTJS=1` と比べ、違うのは、前からの 2 つ（q105 の w1、q106 の n11。alpha でも同じ止まり方）だけだった。conjs/bench の 7 つと q109 を、alpha 301c4bd と交互に測った（CONJS-SESSION-PLAN.md の 4 節）。
* 流していないもの：test/ と consh/test（vm/src と include/ は変えていない）、Python 版と transpiled VM（ホストの関数がない）、Windows、ページ。

### m1/session-b（shima3/conma#112）

* 種類：直し（docs/dev/CONJS-SESSION-PLAN.md の段 B。ホストの関数が VM に渡るたびに、セッションのすべての節をホストの側で比べていたのを、ホストが書いて印を付けた節だけを見るようにした）。
* vm/wasm/conma.js：`rt.touchOnly()` と `rt.touch(o)`。印のないセッション（手で書いたホストの関数）は、これまでどおりすべてを比べる。フックの `sessionCheck`（vm-node.js が環境変数 `CONJS_HOST_CHECK` から置く）で、すべても比べて、印のない変更があれば `conma: rt.touch: ...` を出して止める。
* sjs/include/sjs_host.se：`$go` が `rt.touchOnly()` にし、`$newId`、`$fillArray`、`$fillObject` が書いた節に印を付ける。`$fillArray` と `$fillObject` は、値をすべて `$outv` してから書く（途中で VM に渡ると、その後の書き込みに印がなかった。q104 の a5）。
* conjs/test/run_all.sh：step20 (host) を `CONJS_HOST_CHECK=1` で流し、確かめるモードの行も残す（付け忘れが違いになる）。
* M1 が流したもの：conjs/test、conjs/test/compare.sh、sjs/test、consh/js/test（.github/ci-suite.sh で。どれも 0）。試しのプログラム（q104〜q108）を確かめるモードで流し、`CONMA_NO_HOSTJS=1` と比べた（違うのは前からの w1 と n11 だけ）。conjs/bench の 8 つを、小さい大きさで、確かめるモードとなしで比べた。conjs/bench の 7 つと q109 を、alpha 182eb10 と交互に測った（CONJS-SESSION-PLAN.md の 4 節）。
* 流していないもの：test/ と consh/test（vm/src と include/ は変えていない）、Python 版と transpiled VM（ホストの関数がない）、Windows、ページ（ページでは確かめるモードは使えない。フックを置かない）。

### m1/session-c（shima3/conma#113）

* 種類：直し（docs/dev/CONJS-SESSION-PLAN.md の段 C。ホストの関数が VM に渡るたびに、`$sync` が受け取った写しのすべてを比べていたのを、書いた写しだけを比べるようにした。m1/session-b（shima3/conma#112）の上にある）。
* sjs/include/sjs_host.se：`$in` の写しに印 `$B` を置き、変換器のその場の書き込み（`t.name = v`、`t[u] = v`）、`$putn`、`$put`、配列の push、pop、reverse、sort が、書いた後に `$wr` で印を付けて `$dirty` に入れる。`$outv` で VM に渡したホストの値は、書いたものとして始める。`$sync` は `$dirty` だけを比べる。`CONJS_HOST_CHECK` では、ほかの写しもすべて比べ、印のない変更があれば呼び出しを止める（`$wr: a copy changed without $wr`）。`$dirty` は、`$back` と同じく呼び出しの状態（st）に持つ。
* vm/wasm/conma.js：`rt.checkMode`（フック `sessionCheck` が真か）。
* conjs/test/run_all.sh：step20 (host) で、`$wr` の確かめの行も残す。
* M1 が流したもの（試しのブランチ m1/try-c1 の 71f7e09。このブランチは、その変更を 1 つのコミットにまとめたもの）：conjs/test（確かめるモードの step20 を含む）、conjs/test/compare.sh、sjs/test、consh/js/test（.github/ci-suite.sh で。どれも 0）。試しのプログラム（q104〜q108）を確かめるモードで流し、`CONMA_NO_HOSTJS=1` と比べた（違うのは前からの w1 と n11 だけ）。conjs/bench の 8 つを、小さい大きさで、確かめるモードとなしで比べた。conjs/bench の 7 つ、q109、q110 を、段 B と Proxy の形と交互に測った（CONJS-SESSION-PLAN.md の 4 節）。push の `$wr` を外すと、確かめるモードが止めることを確かめた。
* 流していないもの：test/ と consh/test（vm/src と include/ は変えていない）、Python 版と transpiled VM（ホストの関数がない）、Windows、ページ。
