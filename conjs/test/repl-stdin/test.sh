#!/bin/bash
# ConJS の対話モード（REPL。docs/dev/CONJS-REPL-PLAN.md の段 R3 と R4）：case*.in を、conjs/conjs（ファイルなし）の標準入力に
# 渡し、出力と終了ステータスを case*.log と比べる。標準入力が端末でないので、プロンプトの後に、その入力の出力が続く
# 出力は一時ディレクトリに書く（同じ worktree で conjs/test を同時に流しても、ぶつからないように。I7 のレビュー、shima3/conma#118）
cd "$(dirname "$0")" || exit 1
tmp="$(mktemp -d "${TMPDIR:-/tmp}/conjs-repl.XXXXXX")" || exit 1
trap 'rm -rf "$tmp"' EXIT
for c in case*.in
do
  ../../conjs < "$c" > "$tmp/${c%.in}.out" 2>&1
  echo "exit: $?" >> "$tmp/${c%.in}.out"
  diff "${c%.in}.log" "$tmp/${c%.in}.out"
done
