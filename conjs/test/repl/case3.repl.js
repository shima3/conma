// > クラス、ジェネレータ、タスクを、後の入力で使う
class Point {
  constructor(x, y) { this.x = x; this.y = y }
  sum() { return this.x + this.y }
}
// >
const p = new Point(2, 3)
p.sum()
// >
class Point3 extends Point {
  constructor(x, y, z) { super(x, y); this.z = z }
  sum() { return super.sum() + this.z }
}
// >
new Point3(1, 2, 3).sum()
// >
function* upTo(n) { for (let i = 1; i <= n; i++) yield i }
// >
[...upTo(3)]
// > 入力が spawn したタスクを、後の入力で join する
const t = spawn(() => { sleep(50); return 42 })
// >
join(t)
// > 入力の値の形：オブジェクト、undefined、null、関数
({ name: "x", list: [1, "two"] })
// >
undefined
// >
null
// >
twice
// >
const twice = (n) => 2 * n
// >
twice
