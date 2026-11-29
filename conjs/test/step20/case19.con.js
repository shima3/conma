// Tasks made on the host, called back (section 37 of docs/dev/CONJS-HOST-PLAN.md): when a call back of a task run on the
// host puts a task of ConMa in the queue, the tasks not yet run go to the front of the queue of the VM, and the caller, if
// its task has ended, behind it (M4's review of shima3/conma#104, 2). Many tasks handed to the VM after a wait take a time
// in proportion to their number (the same review, 1). The log is the same on every VM.

const later = (s) => { console.log(s); spawn(() => console.log(`from cb ${s}`)) }

// After a wait: the task calls back, which spawns in ConMa; the caller goes on after that task
function afterWait(cb) {
  sleep(1)
  const t = spawn(() => { cb("in t"); return 1 })
  console.log("afterWait waits")
  return join(t)
}
console.log(`afterWait ${afterWait(later)}`)

// Before any wait, several call backs: u and v were spawned before the tasks of the call backs, and run before them
function beforeWait(cb) {
  const t = spawn(() => { console.log("t start"); cb("t1"); cb("t2"); return 1 })
  const u = spawn(() => { console.log("in u"); return 2 })
  const v = spawn(() => { cb("in v"); return 3 })
  const a = join(t)
  console.log(`after t ${a}`)
  const w = spawn(() => { cb("in w"); return 4 })
  const b = join(v)
  console.log(`after v ${b}`)
  return a + join(u) + b + join(w)
}
console.log(`beforeWait ${beforeWait(later)}`)

// Many tasks handed to the VM after a wait
function many(n) {
  sleep(1)
  const ts = []
  for (let i = 0; i < n; i++) ts.push(spawn(() => i))
  sleep(1)
  let s = 0
  for (const t of ts) s = s + join(t)
  return s
}
console.log(`many ${many(3000)}`)
