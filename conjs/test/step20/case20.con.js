// Classes that extend the built-in errors, on the host (stage H10, section 38 of docs/dev/CONJS-HOST-PLAN.md): instances
// made, thrown and caught on the host, their message (not in Object.keys), name, fields and methods, instanceof; errors made
// in ConMa read and changed on the host; an error thrown out of a host function to ConMa, caught and uncaught. The log is
// the same on every VM.

class Bad extends Error {}
class Coded extends Error {
  constructor(m, code) { super(m); this.code = code }
  describe() { return `${this.name}/${this.code}: ${this.message}` }
}
class Odd extends TypeError {
  constructor(m) { super(m); this.name = "Odd" }
}
class Deeper extends Coded {}
class Fielded extends Bad {
  level = 2
  label() { return `${this.level}:${this.message}` }
}

function probe(k) {
  let e = null
  if (k === 0) e = new Bad("bad one")
  if (k === 1) e = new Coded("coded", 7)
  if (k === 2) e = new Odd("odd")
  if (k === 3) e = new Deeper("deep", 9)
  if (k === 4) e = new Bad()
  if (k === 5) e = new Fielded(42)
  try { throw e } catch (x) {
    const keys = Object.keys(x).join(",")
    return `${k} ${x.message}|${x.name}|${x instanceof Error}|${x instanceof TypeError}|${x instanceof Bad}|${x instanceof Coded}|${x instanceof Deeper}|${keys}|${JSON.stringify(x)}`
  }
}
for (let k = 0; k < 6; k++) console.log(probe(k))

function methods() { const c = new Deeper("d", 3); const f = new Fielded("f"); return `${c.describe()} ${f.label()}` }
console.log(methods())

// Changed on the host, printed in ConMa
function change() { const b = new Bad("first"); b.message = "second"; b.extra = 1; return b }
const b = change()
console.log(b.message, Object.keys(b), b instanceof Bad, b instanceof Error, b.name)
console.log(b)

// Made in ConMa, read and changed on the host
function read(e) { return `${e.message} ${e.name} ${e instanceof Bad} ${e instanceof Error} ${Object.keys(e).length}` }
function edit(e) { e.message = `${e.message}!`; e.n = 1; return 0 }
const m = new Bad("made in ConMa")
console.log(read(m))
edit(m)
console.log(m.message, m.n, Object.keys(m))

// Thrown out of a host function, as in conjs/bench/exceptions
function check(i) {
  if (i % 3 === 0) throw new Bad(`bad ${i}`)
  return i
}
let sum = 0
let caught = 0
let last = ""
for (let i = 0; i < 30; i++) {
  try {
    sum = sum + check(i)
  } catch (e) {
    if (e instanceof Bad) {
      caught = caught + 1
      last = e.message
    }
  } finally {
    sum = sum + 1
  }
}
console.log(sum, caught, last)
const each = (n) => { let c = 0; for (let i = 0; i < n; i++) { try { check(i) } catch (e) { c = c + 1 } } return c }
console.log(each(10))
function fail(msg) { throw new Coded(msg, 5) }
try { fail("caught in ConMa") } catch (x) { console.log(x.message, x.code, x instanceof Coded, x instanceof Error) }
fail("uncaught")
