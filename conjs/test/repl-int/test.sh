#!/bin/bash
# ConJS の対話モード（REPL）の Ctrl-C（docs/dev/CONJS-REPL-PLAN.md の段 R5）：conjs/conjs（ファイルなし）に、名前付きパイプから
# 入力を 1 つずつ渡し、入力が印の行を出したら、VM（Node.js）に kill -INT を送る。走っている入力、sleep で待つ入力、ループする
# 処理や sleep する処理を join で待つ入力が止まり、次の入力に進むこと、プロンプトでの Ctrl-C で REPL が終わること（端末でない
# ので。終了ステータス 130）を、case1.log と比べる
# Git Bash（Windows）の kill -INT は、Windows のプログラム（VM）に届かない（test/step31 と同じ。docs/dev/TESTS-ja.md の既知の違い）
if command -v cygpath > /dev/null; then
  echo "repl-int: not run on Windows: kill -INT does not reach the VM"
  exit 0
fi
cd "$(dirname "$0")" || exit 1
tmp="$(mktemp -d "${TMPDIR:-/tmp}/conjs-repl-int.XXXXXX")" || exit 1
pid=""
trap '[ -n "$pid" ] && kill "$pid" 2> /dev/null; rm -rf "$tmp"' EXIT
mkfifo "$tmp/in"
out="$tmp/case1.out"
../../conjs < "$tmp/in" > "$out" 2>&1 &
pid=$!
exec 3> "$tmp/in"
# conjs/conjs の下の node の番号（conjs/conjs と bin/lang はシェルの台本）
node_pid() {
  local p=$1 c
  ps -o command= -p "$p" | grep -q node && { echo "$p"; return; }
  for c in $(pgrep -P "$p"); do node_pid "$c"; done
}
# 出力に text が n 回出るまで待つ（60 秒まで）
wait_for() {
  local i
  for i in $(seq 1 600); do
    [ "$(grep -c -- "$1" "$out")" -ge "$2" ] && return 0
    sleep 0.1
  done
  echo "repl-int: timed out waiting for $1" >&2
  return 1
}
interrupt() {
  wait_for "$1" 1 || return 1
  sleep 0.3
  kill -INT $(node_pid "$pid")
  wait_for "Interrupted" "$2"
}
send() { printf '%s\n' "$1" >&3; }
send 'console.log("loop"); let n = 0; while (true) { n++ }'
interrupt loop 1
send 'n > 0'
send 'function f(k) { return f(k + 1) }; console.log("calls"); f(0)'
interrupt calls 2
send 'console.log("sleep"); sleep(100000)'
interrupt sleep 3
send 'let t = spawn(() => { while (true) {} }); console.log("join"); join(t)'
interrupt join 4
send 'let u = spawn(() => { sleep(1000); return 5 }); console.log("wait"); join(u)'
interrupt wait 5
send 'join(u)'
send 'console.log("idle")'
wait_for idle 1
sleep 0.5
kill -INT $(node_pid "$pid")
# Node.js の process.exit は、標準入力（パイプ）を読んでいる fs.read が返るまで待つ（vm/wasm/vm-node.js の readTtyAsync の前の
# 説明）ので、パイプを閉じる。終了ステータスは、閉じる前に決まった 130
sleep 1
exec 3>&-
wait "$pid"
echo "exit: $?" >> "$out"
pid=""
diff case1.log "$out"
