// > 後の入力で宣言する名前を、前の入力の関数から使う（Node.js の REPL と同じ。shima3/conma#118）
function f() { return g() }
// >
f()
// >
function g() { return 1 }
// >
f()
// > 宣言し直すと、前の入力の関数も新しい値を使う
function g() { return 2 }
// >
f()
// >
let later = "a"
const readLater = () => later
// >
let later = "b"
// >
readLater()
// > 後で宣言する名前に、前の入力の関数から書く
function setW(v) { w = v; return w }
// >
let w = 0
// >
setW(5)
// >
w
// > const に、前の入力の関数から書くと TypeError
function setC(v) { c = v }
// >
const c = 1
// >
setC(2)
// >
c
// > const を let に宣言し直せば、前の入力の関数から書ける
let c = 3
// >
setC(4)
// >
c
// > 宣言のない名前は、R になければ、ファイルと同じく大域の名前（組み込みと ReferenceError）
function useMath() { return Math.max(1, 2) }
// >
useMath()
// >
function useNone() { return none }
// >
useNone()
// > let を const に宣言し直すと、新しい変数になる（前の入力の関数は、前の変数に書き、const には書けない。shima3/conma#119 の M1 のレビュー）
let x = 1
function setx() { x = 9; return x }
// >
const x = 2
// >
setx()
// >
x
// >
x = 3
// >
x
