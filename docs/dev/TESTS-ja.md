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
conjs/test/run_all.sh                                  # ConJS（wasm 版の VM。段階 P10 から。CI の windows ジョブも流す。repl-int は流さず、その旨を 1 行出す：既知の違い）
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
| Windows（I7） | test/step31、test/step33 の case4、consh/test/step12 の case7 と case8、conjs/test の repl-int | Git Bash の `kill -INT` は Windows のプログラムに届かず、Python に pty がない。流さず、その旨を 1 行出す |
| Windows（I7）の wasm 版 | test/fast7 の case7 と case14 | Git Bash の `kill -INT` は Windows のプログラムに届かず、wasm 版は終わらない関数を呼び続ける。流さず、その旨を 1 行ずつ出す（ネイティブの VM は WebAssembly がないので、すぐ終わり、ログのとおり） |
| Windows（I7） | test/step32 | Git Bash の `ps` に `-o` がない。`another group` でなく `same group` |
| Windows（I7） | consh/test の step2 | `words` はシバンで始まる台本で、Windows はそれを直接起動できない。MSYS の `sh` がシグナルで終わると、終了コードは 143 でなく 3840 |
| Windows（I7） | consh/test の step3、step4、step11 | 外部のコマンドの `pwd`（Git Bash）が `/c/...` の形を書き、`cd /` の後は `/c`。step11 は、その形のパスの glob が一致しない |
| Windows（I7） | consh/test の step6 | `/dev/nul?` の glob が一致しない（Windows に /dev はない） |
| Windows（I7） | consh/test の step13 と step14 | lsof がない（台本がその旨を出す） |
| Windows（I7） | （テストにはない） | MSYS（Git Bash）のプログラムは、引用符の中の `\\` を 1 つの `\` に読むので、ConMa が渡す引数の 2 つ続く `\` は 1 つで届く（Windows の C ランタイムと MSYS の両方に合う書き方がない。vm/src/sys/windows.rs の `add_args`） |

## 申し送り

次に全部流す人への申し送り。作業した人が、作業のブランチの見出し（`### m4/chan` など）の下に書いて alpha にマージし、テストの担当者は、その見出しを含む alpha を自分のブランチ（`m2/test` など。機械と `test`）で全部流して確かめたら、その見出しの行を消して記録（docs/dev/TESTS-RECORD-ja.md）の行を足す（docs/dev/CONTRIBUTING.md の「Branches and Git settings」）。見出しを書かないのは、変えたファイルがすべて文書（docs/dev/CONTRIBUTING.md の Branches の 5 の、`docs/` と `.github/` の下のファイルと、`*.md`）で、ベンチマークも頼まないブランチだけ（2026-11-21 から。設計の案など。変えたものは、コミットのメッセージと PR にある）。ほかのファイルを 1 つでも変えたブランチには、どの suite も読まないと思うファイル（`.gitignore`、見本のページなど）だけでも、見出しを書く（テストの担当者は、それも含めて全部流すので、何が変わったかを知る必要がある）。Full Bench（Full ConMa Bench、Full ConSh Bench、Full SJS Bench、Full ConJS Bench）も、ここで「ベンチマーク：」で始まる行で頼む。行には、4 つのどれか、測るコミット（7 桁。前後を比べるなら前のコミットも）、版（最適化版＋transpiled VM など）を書き、測る人は書かない。Full Bench は、ディレクトリのすべてのベンチマークを、書いた版だけで測る（すべての版で流す Full Test とは違う。版を書かなければ、表が比べるすべての版）。誰がいつ測るかはユーザーが決め、測る人は、その行を見ただけでは始めない。Full Bench でない測り直しは、変更した開発者が、ユーザーの指示を待たずに自分で測る（2026-11-18 から。それまでは、どの測り直しもここで頼んでいた）。その行は、測った人が、測ったブランチ（`m2/bench-1a2b3c4` など。機械と、測ったコミットの 7 桁）で消すまで残し（テストが済んでも消さない）、見出しは、その下の行がすべてなくなったときに消す（同じ文書の「Benchmarks」）。全部流している間に alpha に入ったブランチの見出しは、次に流すまで残す（記録には流したコミットだけを書く）。2026-11-16 までは、作業のブランチを作らずに alpha に書いていたので、見出しは alpha にした。見出しの下には「種類：」の行を書き、機能（機能を足した）、直し（直しただけ）、両方、なし（テスト、ベンチマーク、ワークフローだけ）のどれかを書く。テストの担当者は、Full Test で消す見出しのこの行を見て VERSION を上げる（2026-11-24 から。docs/dev/CONTRIBUTING.md の Versions）。

### i7/repl-r2（shima3/conma#116）

* 種類：機能（ConJS の REPL の段 R2。docs/dev/CONJS-REPL-PLAN.md の 3 節。REPL はまだ動かない）。
* conjs/include/conjs_repl.se（新しい）：`Sjs_translate_repl text state` が、REPL の 1 つの入力を、`main ,(G R)` を定めるモジュールのソースにする。一番外の名前は、ファイルと同じく Ref にして、REPL の Dict `R` に置き、後の入力は `R` から Ref を取り出して使う。後の入力で宣言し直すと置き換える（ユーザーの決定、計画の 7 節の 3）。値は、宣言のほかで最後の文が式の文なら、その値（Node.js の REPL と同じ）。
* ファイルの変換は変わらない：sjs/include/sjs_gen.se と conjs/conjsc.se は変えていない（conjsc.se は conjs_repl.se を include しない）。
* conjs/test/repl（新しい）と conjs/test/run_all.sh の `== repl`：段 R1 ができるまでの試し。replc.se が、`// >` で区切った入力をそれぞれ変換して 1 つのプログラムにつなぎ、入力ごとに値か `Uncaught 例外` を出す。case1〜case4：値と文字列の引用符、名前を後の入力で使う、例外の後も続く、const への代入、宣言し直し、巻き上げ、後の代入を見る関数、分割代入、クラスと extends、ジェネレータ、入力をまたぐ spawn と join、宣言の後の値、コマンド行、import。
* I7 が流したもの（Windows、Git Bash）：`.github/ci-suite.sh "" conjs/test/run_all.sh` を、Node.js の道と `CONMA_LANG_SH=1` の両方で（0。`== repl` を含む）。
* M1 のレビュー（df0e2a0、直す所なし）：macOS で conjs/test（`== repl` を含む）を 2 つの道で、compare.sh、sjs/test が 0。手元で m1/repl-r1（shima3/conma#115）とつなぎ、入力を 1 つずつ `__Module_load__` で読み込んで、case1〜case4 が wasm 版の VM で case*.log と同じ（Rust 版の VM では、JavaScript のない case4 のコマンド行のほか同じ）。計画の R3 に、新しい `state` を受け取る時を足した（08d99ac）。
* 流していないもの：test/、consh/test（vm/src、include/、sjs/include は変えていない）。Linux は CI が流す。

### m1/repl-r1（shima3/conma#115）

* 種類：機能（docs/dev/CONJS-REPL-PLAN.md の R1。プリミティブ `__Module_load__ onError text ,(main)`：動いているプログラムに、モジュールを読み込み、その `main` を渡す。docs/dev/ROADMAP.md の Step 52）。
* vm/src/module.rs：`GVEnv` に名前から GID への表（`names`）を持たせ（`load_module` が作る）、`load_into` が、読み込むモジュールをそれにつなぐ（定める名前は新しい GID、定めずに使う名前はプログラムの大域か、プリミティブ）。vm/src/link.rs の読み方と番号の付け替えを使う。vm/src/prim/load.rs：プリミティブ。vm/python/vproc_step.py：`onError` に行くだけの形。
* test/fast23 を足した（Rust 版、wasm 版、transpiled VM は caseN.log、Python 版の VM は caseN.python.log）。transpiled VM は、このプリミティブを持つように作り直す必要がある（前に作ったものでは、`__Module_load__` が Undefined になる）。
* M1 が流したもの（70b019b）：Full Test の suite のすべて（Rust 版、wasm 版、transpiled VM（このブランチで `CONMA2RUST_COMPACT=1 bench/build.sh` で作り直したもの）、Python 版の VM の test/、`CONMA_REFERENCE=1` の test/、consh/test、`CONSH_IMPL=rust`、`cargo test --release`、test/host-api.sh、conjs/test、`CONMA_LANG_SH=1` の conjs/test、compare.sh、sjs/test、consh/js/test）。既知の違いだけ。プログラムの読み込みに名前の表を作る分は、alpha bd7e3d9 と交互に 6 回ずつ測って、見えなかった（ConSh の ConMa 版を Rust 版の VM で始める時間は、どちらも 0.021〜0.022 s。ConJS の 1 行のプログラムは、wasm 版の VM で alpha 0.181〜0.183 s、このブランチ 0.173〜0.179 s）。
* 流していないもの：ConJS のページ、Windows、ベンチマーク。
* ベンチマーク：Full ConMa Bench、e3d98e6（前は bd7e3d9）。プログラムを読み込むときに名前の表を作る分（docs/dev/CONJS-REPL-PLAN.md の 4 節。M4 のレビュー、shima3/conma#115）。
* M4 のレビュー（4853d58）を取り入れた（e3d98e6）：計画の R1 の決まり（プリミティブ）、R3 の大域が減らないこと、test/fast23 の m3（プログラムと同じ名前を定める）、メッセージの `link:` を外す。

### i7/repl-names（shima3/conma#119）

* 種類：機能（ConJS の REPL の段 R2 の続き。docs/dev/CONJS-REPL-PLAN.md の R2 の「A name declared again」と「Names not declared yet」）。shima3/conma#118 で M1 が見つけた、Node.js の REPL との 2 つの違いを、ユーザーの決定で直した。
* conjs/include/conjs_repl.se：変換したときにどの入力にもない名前は、動くときに REPL の Dict `R` を引く（`Repl_global`、`Repl_set_global`）。前の入力の関数から、後の入力で宣言する名前を呼べる。宣言し直した名前は、`R` にある Ref に新しい値を入れる（前の入力の関数も新しい値を読む）。`R` に `"const:名前"` を置き、前の入力の関数から const に書くと TypeError。const に宣言し直すときは、新しい Ref を作る（前の入力の関数が、let として変換した名前の Ref に、const を確かめずに書かないように。M1 のレビュー）。
* sjs/include/sjs_gen.se：`Gen_read` と `Gen_write` が、宣言のない名前を読み書きする関数の名前を、変換の状態 g の `"globalGet"` と `"globalSet"`（REPL だけが置く）から取る。なければ今までどおり `Sjs_global`、`Sjs_set_global` なので、ファイルの変換は変わらない（2 か所に、コメントと行が増えた）。
* conjs/test/repl：case5（新しい）、case2 のログ（宣言し直した後の前の関数の値が `'old'` から `'new'`）、replc.se が作るプログラムに conjs_repl.se を include する。
* conjs/test/repl-stdin：case4（新しい。本当の REPL で、後で宣言する関数を前の関数から呼ぶ、宣言し直し、前の関数から後の名前に書く）。alpha（shima3/conma#118 の R3 と R4）を取り込んだ後に足した。
* conjs/README.md と README-ja.md（同じコミット）：対話モードの段落の、2 つの違いを消し、前の入力の関数も新しい名前を見ることを書いた。CONJS-REPL-PLAN.md の状態と、R3 の「Found while trying it」。
* I7 が流したもの（Windows、Git Bash）：1b24343 で、`.github/ci-suite.sh` の conjs/test を Node.js の道と `CONMA_LANG_SH=1` の両方で、sjs/test、consh/js/test、conjs/test/compare.sh（どれも 0）、`CONMA_VM=rust` の consh/test（Windows の既知の違いだけ）。alpha を取り込んだ後に、conjs/test を 2 つの道で（`== repl-stdin` を含む）。
* M1 のレビュー（2782f06）：macOS で conjs/test（2 つの道）、compare.sh、sjs/test、`CONMA_VM=rust` の consh/test が 0。直してほしい所 1 つ（let を const に宣言し直した後、前の入力の関数が書ける）を、const に宣言し直すときは新しい Ref を作る形で直した（case5 に足した）。直した後に、I7 で conjs/test を 2 つの道で（0）。
* 流していないもの：Linux（CI が流す）、test/（vm/src と include/ は変えていない）。

### m1/repl-r3（shima3/conma#118）

* 種類：機能（ConJS の対話モード。docs/dev/CONJS-REPL-PLAN.md の段 R3 と R4。`conjs/conjs` をファイルなしで起動すると REPL になる）。
* conjs/repl.se（新しい）：入力を読み（標準入力。プロンプト `> `、続きは `... `）、R2 の `Sjs_translate_repl` で変換し、フロントエンド（include/includer.se と resolver.se の部品）でモジュールにし、R1 の `__Module_load__` で読み込んで `main G R` を呼び、値か `Uncaught 例外` を出す。conjs/lang.conf に `repl=repl.se`。bin/lang：言語のディレクトリだけを渡すと、lang.conf の repl をキャッシュ（`conjs-repl.module.se`）に作って動かす。conjs/conjs：引数がなければ bin/lang に渡す。
* conjs/test/repl-stdin（新しい）と conjs/test/run_all.sh の `== repl-stdin`：case*.in を conjs/conjs の標準入力に渡す。
* 文書：conjs/README.md と README-ja.md（対話モードと、今の Node.js の REPL との違い）、CONJS-REPL-PLAN.md の状態と R3 の Built。
* まだないもの：Node.js の readline で行を読むこと（行の編集と履歴）と、入力を動かしている間の Ctrl-C（今は REPL ごと終わる）。

### m1/fast23-stdin（shima3/conma#122）

* 種類：なし（テストだけ）。test/fast23（`__Module_load__`、shima3/conma#115）が、読み込むモジュールを、パイプでなくファイル（`$tmp/in.txt`）から標準入力に渡すようにした。パイプでは、読み終える前に終わる case（case2）で書く側が EPIPE になり、Git Bash の `echo` が `write error: Permission denied` を出して、CI の windows のジョブが時々落ちた（I7、#120）。
* M1 が流したもの：test/fast23 を、Rust 版、wasm 版、Python 版、transpiled VM で。

### m1/repl-readline（shima3/conma#120）

* 種類：機能（ConJS の REPL の、端末での行の編集と履歴。docs/dev/CONJS-REPL-PLAN.md の R3 の「Reading the lines on Node.js」）。
* vm/wasm/vm-node.js：ホストの関数 `repl.readLine prompt`（Node.js の readline で 1 行読む。履歴は `~/.conjs_history`。端末でなければ偽、Ctrl-C で真、Ctrl-D で null、VM がほかの処理のために端末を読んでいれば 0）。Windows でも、VM がコンソールを `fs.read(0)` でなく、同じ Stream（`readTtyAsync`）から読むようにした（I7 のレビュー、shima3/conma#120）。端末の Stream の読み手を 1 つにした（`replOwns`）。端末の読み手が、初めの VM でなく、最後に読んだ VM に渡すようにした（`ttyVm`）。conjs/repl.se：端末なら `repl.readLine` で読み、そうでなければ標準入力から読む。
* 端末での動きは、テストにない（手で、擬似端末で試した）。テストの repl-stdin（パイプ）は変わらない。
* 入力を動かしている間の Ctrl-C は、今までどおり REPL ごと終わる（その入力だけを止める方法がない。計画の 2 節の Ctrl-C）。

### m1/repl-ctrlc

* 種類：機能（ConJS の REPL で、入力を動かしている間の Ctrl-C が、その入力だけを止める。docs/dev/CONJS-REPL-PLAN.md の段 R5、プリミティブなしの形。ユーザーの決定、2026-12-01）。VM は変えていない。
* include/lang/sched.se（言語キットのスケジューラ。ConJS のほか、これを使うものすべて）：
  * `Kit_sched_post`：ほかの VProc から、スケジューラの VProc に thunk を動かさせる（チャネルに、処理が null の項目を入れる）。
  * `Kit_sched_cancel`：`Kit_sched_wait`、`Kit_sched_wait_work`、`Kit_sched_join` で待っている処理の待ちをやめさせ、待つ所の代わりに渡した thunk を動かす。待つための VProc は止め、後から届いた結果は、待ちの番号（処理の `"seq"`）が違うので捨てる。
  * 処理に `"waiter"`、`"joining"`、`"seq"` を足した。待つたびに Dict への書き込みが 2〜4 つ増える。M1（Apple M1）で、sched.se だけを alpha のものと交互に入れ替えて conjs/bench の tasks を 3 回ずつ測った（user + sys、3 回の最良）：ふだんの形（ホストの関数あり、M = 60,000）は 0.385〜0.391 s で同じ、`CONMA_NO_HOSTJS=1`（N = 1,600,000、M = 60,000）は alpha の 33.9〜34.2 s に対して 34.9〜35.3 s で、約 3 % 遅い。
* sjs/include/sjs_gen.se：`g` の `"check"` があれば、ループの各回の条件の前と、関数の本体の始めに置く。ファイルの変換には `"check"` がなく、変換したコードは変わらない（conjs/test と sjs/test のログはそのまま）。
* conjs/include/conjs_repl.se：REPL の入力にだけ `"check"`（`Repl_check replInt`）を置き、`main` の始めで R の `"%int"` の Ref を `replInt` に結ぶ。conjs/test/repl/replc.se も、R にその Ref を置く。
* conjs/repl.se：SIGINT を捕まえ（`__OS_trap_interrupt__`）、見張りの VProc（`Repl_watch`）が、入力を動かしている間なら Ref を真にし、`Kit_sched_post` で REPL の処理の待ちをやめさせる。プロンプトで端末でなければ、REPL を終える（終了ステータス 130）。Ref が真のまま、もう一度 Ctrl-C が来れば、REPL を終える。
* conjs/test/repl-int（新しい）と conjs/test/run_all.sh の `== repl-int`：名前付きパイプから入力を渡し、`kill -INT` を送る（ループ、関数の呼び出し、sleep、ループする処理の join、sleep する処理の join、プロンプト）。Windows では流さない（test/step31 と同じ。`repl-int: not run on Windows` と出す）。
* 端末では、擬似端末で手で試した（ループと sleep の間の Ctrl-C、プロンプトでの Ctrl-C、Ctrl-D）。
* 止まらないもの：ランタイムの中だけで長くかかるもの（大きな配列の sort など）。nextEvent（conjs_term.se）で待つ入力（待つための VProc がないので、`Kit_sched_cancel` が偽を返し、キーが来るまで待つ）。プロンプトの間に、入力の spawn した処理が待たずに回り続けるとき（REPL が次の入力を動かせず、Ctrl-C も Ctrl-D も効かない。alpha でも同じ。I7 のレビュー、#124）。取り消した fetch は、curl のプロセスとパイプを残す。
* Windows：CI の windows ジョブと I7 の手順では、repl-int は既知の違い（`kill -INT` が届かないので流さず、その旨を 1 行出す。I7 のレビュー、#124）。I7 が winpty で手で試した（ループ、関数、sleep、join、`fs.stdin.readLine()`、プロンプト、2 度目の Ctrl-C）。
* 見つけたこと（前から。この PR では直していない）：wasm 版の VM で、深い再帰（CONMA_NO_HOSTJS=1 で 100,000 段）から例外が抜けると、深い継続の鎖を捨てるところで Node.js のスタックがあふれて落ちる（`RangeError: Maximum call stack size exceeded`。Ctrl-C なしのファイルでも同じ）。REPL で深い再帰を Ctrl-C で止めたときも、同じく落ちる。
* 端末でないとき、プロンプトでの Ctrl-C で REPL が終わるのは、パイプの次の読み取りが返った後（Node.js の process.exit は、fs.read が返るのを待つ。vm/wasm/vm-node.js の readTtyAsync の前の説明）。端末から `cat | conjs/conjs` のように動かしたときは、Ctrl-C で cat も終わるので、すぐ終わる。
