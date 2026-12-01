// 初めの語の $名前 は環境変数（docs/dev/CONJS-SHELL-PLAN.md の 22 節。2026-12-01 まではコマンド型関数）：ない環境変数は、
// コマンドを始める前に、その行の Error（F1）。コマンド型関数は ${名前}
$ $fs.readLines access.log | cat
