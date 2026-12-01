// > 例外を出しても、名前はそのまま次の入力に進む
let count = 1
// >
count = count + 1
throw new Error("no")
// >
count
// > const への代入は TypeError
const limit = 10
// >
limit = 11
// >
limit
// > 宣言し直すと置き換える（前の入力の関数も、新しい値を読む）
let v = "old"
function readV() { return v }
// >
let v = "new"
// >
[v, readV()]
// > const を let で宣言し直せば、代入できる
let limit = 1
limit = 2
// > 1 つの入力の中の巻き上げ：宣言より前に関数を呼べる
twice(4)
function twice(x) { return x + x }
// >
twice(5)
// > 後の入力の代入を、前の入力の関数が見る
let base = 1
const addBase = (x) => x + base
// >
base = 100
// >
addBase(1)
// > 分割代入の宣言
const [first, ...others] = [1, 2, 3]
let { a, b: bee } = { a: "A", b: "B" }
// >
[first, others, a, bee]
