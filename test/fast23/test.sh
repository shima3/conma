#!/bin/bash
# __Module_load__（docs/PRIMITIVES.md。docs/dev/CONJS-REPL-PLAN.md の R1）：動いているプログラムに、モジュールを読み込む。
# m1.se、m2.se、m3.se を resolve したモジュールを、それぞれ 1 行にして（モジュールの文字列に改行はない）、標準入力で case1 に渡す。ログは、Rust 版、wasm 版、transpiled VM が
# caseN.log、Python 版の VM が caseN.python.log（onError に行く）
. "$(dirname "$0")/../common.sh"
resolve test.se m1.se m2.se m3.se
vm="${CONMA_VM:-python}"
[ "$vm" = transpiled ] && vm=rust
[ "$vm" = wasm ] && vm=rust
for c in case1 case2
do
  log=$c.$vm.log
  [ -f $log ] || log=$c.log
  { tr '\n' ' ' < $tmp/m1.module.se; echo; tr '\n' ' ' < $tmp/m2.module.se; echo; tr '\n' ' ' < $tmp/m3.module.se; echo; } | PYTHONUNBUFFERED=1 ../../bin/vm $tmp/test.module.se $c > $tmp/$c.log 2>&1
  echo "exit: $?" >> $tmp/$c.log
  diff $log $tmp/$c.log
done
