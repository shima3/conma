// Tasks made on the host (section 37 of docs/dev/CONJS-HOST-PLAN.md): spawn and join in a host function run the tasks on
// the host, in the order of the scheduler; after a call back or a wait, the tasks go to the VM (To do 1). The log is the
// same on every VM: where the host cannot keep the order, the ConMa version runs.

// spawn and join with nothing else to run: the tasks run on the host
function sumTasks(n) {
  const ts = []
  for (let i = 0; i < n; i++) ts.push(spawn(() => i * i))
  let s = 0
  for (const t of ts) s = s + join(t)
  return s
}
console.log(`sum ${sumTasks(5)}`)

// a function that spawns is a waiting host function, which a task (a function expression) cannot call on the host: leaves
// escapes and waitsAfter runs in ConMa, where the task left behind the caller of join runs after "between"
function behind() { console.log("behind"); return 0 }
function leaves() { spawn(behind); return 1 }
function waitsAfter() {
  sleep(1)
  const t1 = spawn(() => 1)
  const t2 = spawn(() => leaves())
  console.log(`joined ${join(t1)}`)
  console.log("between")
  sleep(1)
  return join(t2)
}
console.log(`waitsAfter ${waitsAfter()}`)

// a call back spawned a task of the VM first: the host task goes behind it
function vmTask() { console.log("vm task") }
function afterCallBack(cb) {
  cb()
  const t = spawn(() => { console.log("host task"); return 2 })
  return join(t)
}
console.log(`afterCallBack ${afterCallBack(() => { spawn(vmTask) })}`)

// a task returned without join runs after the function has returned
function makes(n) {
  sleep(1)
  const t = spawn(() => { console.log(`task ${n}`); return n * 2 })
  console.log(`made ${n}`)
  return t
}
const made = makes(3)
console.log("after makes")
console.log(`joined ${join(made)}`)

// a task that throws, caught by join
function throws() {
  sleep(1)
  const t = spawn(() => { throw new Error("boom") })
  sleep(1)
  try { join(t) } catch (e) { console.log(`caught ${e.message}`) }
  return 1
}
console.log(`throws ${throws()}`)

// tasks given to the VM see the changes of the array made before and after them, also through a call back
const box = [1, 2]
function shares(a, cb) {
  sleep(1)
  const t1 = spawn(() => { a.push(3); return a.length })
  const t2 = spawn(() => { cb(a); return a.length })
  a.push(10)
  sleep(1)
  console.log(`${join(t1)} ${join(t2)} ${a.join(",")}`)
  return a.length
}
console.log(`shares ${shares(box, (x) => { x.push(99) })} ${box.join(",")}`)
