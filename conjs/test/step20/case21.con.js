// Values made on a host function, handed to ConMa, changed there and read again on the host (step A of
// docs/dev/CONJS-SESSION-PLAN.md; r1 and r2 of M4's review of shima3/conma#110): an array, a plain object and an object of a
// class come back as the same value, and the host sees what ConMa wrote into them. The log is the same on every VM.
class Box {
  constructor(n) { this.n = n }
}
let saved = null
function keepArray(keep, poke) {
  const a = [1]
  const b = keep(a)
  poke()
  return `${a.length} ${b.length} ${a === b}`
}
function keepObject(keep, poke) {
  const o = { n: 1 }
  const b = keep(o)
  poke()
  return `${o.n} ${b.n} ${o === b}`
}
function keepBox(keep, poke) {
  const o = new Box(1)
  const b = keep(o)
  poke()
  return `${o.n} ${b.n} ${o === b} ${o instanceof Box}`
}
const keep = (x) => { saved = x; return x }
console.log(keepArray(keep, () => { saved.push(2) }))
console.log(keepObject(keep, () => { saved.n = 5 }))
console.log(keepBox(keep, () => { saved.n = 7 }))
