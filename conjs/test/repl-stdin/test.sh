#!/bin/bash
# ConJS の対話モード（REPL。docs/dev/CONJS-REPL-PLAN.md の段 R3 と R4）：case*.in を、conjs/conjs（ファイルなし）の標準入力に
# 渡し、出力と終了ステータスを case*.log と比べる。標準入力が端末でないので、プロンプトの後に、その入力の出力が続く
cd "$(dirname "$0")" || exit 1
for c in case*.in
do
  ../../conjs < "$c" > "${c%.in}.out" 2>&1
  echo "exit: $?" >> "${c%.in}.out"
  diff "${c%.in}.log" "${c%.in}.out"
  rm -f "${c%.in}.out"
done
