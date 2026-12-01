#!/bin/bash
# ConJS のテストの 1 つのステップ（docs/dev/PLATFORM-PLAN-ja.md の 4.2 節）。2026-11-20 から、言語キットのテストの型
# bin/lang-test（4.3 節）を呼ぶだけにした。ステップのディレクトリの case*.con.js を変換して動かし、出力と終了ステータスを
# case*.log と比べる。VM は wasm 版（conjs/lang.conf の vm。段階 P10）
#   run_case.sh ステップのディレクトリ
# ステップに copy.txt があれば、一時ディレクトリに写してから動かす（ファイルを書くステップ。同じワークツリーで、いくつかの
# テストを同時に流しても混ざらない）。server.py もあれば、写した所で HTTP のサーバとして立て（ポートは port.txt）、
# 終わったら止める（4.4 節、段階 P5。step9 の fetch）
# 環境変数 CONJS_TEST_SET：step25 の case19 が、ConJS の $NAME で読む（docs/dev/CONJS-SHELL-PLAN.md の 22 節）。空白を含む値は、
# コマンド行で 1 つの語になる。HOME や PATH は、Windows の Git Bash が書き換えるので使わない（I7 のレビュー、shima3/conma#126）
export CONJS_TEST_SET="a b"
here="$(cd "$(dirname "$0")"; pwd)"
step="$1"
if [ ! -f "$here/$step/copy.txt" ]; then
  exec "$here/../../bin/lang-test" "$here/.." "$here/$step"
fi
tmp="$(mktemp -d "${TMPDIR:-/tmp}/conjs-test.XXXXXX")" || exit 1
work="$tmp/$step"
mkdir "$work" && cp "$here/$step"/case* "$work/" || { rm -rf "$tmp"; exit 1; }
if [ -f "$here/$step/server.py" ]; then
  # サーバは、標準入力（fd 3 の先のパイプ）が閉じたら終わる
  # ポートを書くまで、60 秒まで待つ（ふだんは 1 秒もかからない。2026-11-26 から。それまでは 0.1 秒の sleep を 100 回で、
  # Git Bash では sleep の起動に時間がかかるので約 12.8 秒だった。CI の windows で、Python がポートを書くまでに約 14 秒
  # かかったことがあった。shima3/conma#89）。回数でなく、時間（SECONDS）で数える
  exec 3> >(exec python3 "$here/$step/server.py" "$work/port.txt")
  end=$((SECONDS + 60))
  until [ -s "$work/port.txt" ] || [ $SECONDS -ge $end ]; do sleep 0.1; done
  [ -s "$work/port.txt" ] || { echo "run_case.sh: $step: the server did not start in 60 seconds" >&2; exec 3>&-; rm -rf "$tmp"; exit 1; }
fi
"$here/../../bin/lang-test" "$here/.." "$work" | sed "s|$tmp/||g"
exec 3>&- 2>/dev/null
rm -rf "$tmp"
