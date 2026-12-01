// ${...} の中は変数と、そのメンバーの名前だけ（D12。メンバーは 2026-12-01 から、docs/dev/CONJS-SHELL-PLAN.md の 22 節）
const a = { b: 1 };
$ echo ${a["b"]}
