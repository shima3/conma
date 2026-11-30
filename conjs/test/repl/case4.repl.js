// > 値の後に宣言が続く入力の値は、その値（Node.js の REPL と同じ）
twice(4)
function twice(x) { return x + x }
// >
1; let later = 2
// >
later
// > if の値は取らない（undefined）
if (later > 1) { later }
// > 空の入力の値は undefined
;
// > コマンド行
$ echo hi
// >
let out
$ echo there >$ [out]
out.trim()
// > import は、REPL では使えない
import { readFile } from "./x.con.js"
// >
later
