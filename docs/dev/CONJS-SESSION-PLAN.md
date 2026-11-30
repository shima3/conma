# Crossings that look only at what changed

The plan of making a crossing between a host function of ConJS and the VM cost a time that does not grow with the values the call has received so far. Written by M1 on 2026-11-30 at the user's request, after stage H10b of [CONJS-HOST-PLAN.md](CONJS-HOST-PLAN.md) (its section 40, on `alpha`) found the second program that this slowness made far slower on the host than in ConMa.

**State**: the user decided to build it in the order A, B, C (decision 1 of section 6, 2026-11-30). Steps A, B and C are in `alpha` (shima3/conma#110, #112, #113): B with the check mode run by conjs/test (decision 3), C in the way of `$wr`, which the user chose after both ways were measured (decision 2). The VM is not changed for now (decision 4, 2026-11-30; section 4, Measured: after A to C).

## 1. Why

A host function (CONJS-HOST-PLAN.md) runs in one session of the wasm VM: the values of the VM that it receives come to the host as nodes, and the host keeps a copy of each object and array (CONJS-HOST-PLAN.md 3.2, 13, 16). At each crossing (a call back, an op of the VM, a request of a waiting function), the session looks over every node and every copy received since the call began. A call that crosses many times and receives a value each time therefore takes a time in proportion to the square of its crossings.

Three programs have shown it (M1, Apple M1, the wasm VM, user + sys):

* **Tasks handed to the VM** (CONJS-HOST-PLAN.md 37, n7 of M4's review of shima3/conma#104): 4,000 tasks took 20 s against 0.54 s in ConMa (real time, M4). Avoided by keeping the tasks by number, so that they never come to the host.
* **`throw new Error(...)` in a loop** (CONJS-HOST-PLAN.md 40): 30,000 rounds took 135 s against 1.2 s in ConMa. Avoided in H10b by making the error on the host.
* **A host function that calls back a function of ConMa which returns an object** (q109 of M1's scratchpad):

  ```js
  function loop(n, f) {
    let s = 0
    for (let i = 0; i < n; i++) s = s + f(i).v
    return s
  }
  console.log(loop(N, (i) => ({ v: i + argv.length })))
  ```

  | N | on the host | `CONMA_NO_HOSTJS=1` |
  |---:|---:|---:|
  | 1,000 | 1.18 s | 0.28 s |
  | 3,000 | 7.84 s | 0.34 s |
  | 10,000 | 108.9 s | 0.53 s |

  Nothing avoids this one: any callback that returns an object or an array (a comparator of `sort` returns a number and is fine, but a `map` callback of ConMa that returns objects is not) makes it, and the cost rule (CONJS-HOST-PLAN.md 25) decides only at the end of a call.

The CPU profile of Node.js (`--cpu-prof`) at N = 3,000 (7.4 s) puts the time in three places:

| Where | Share | What it does at each crossing |
|---|---:|---|
| `JsfnSession.out` (vm/wasm/conma.js) | 37 % | compares every node the host holds with what the VM last saw (`Object.entries` of each), to send the ones the host changed |
| `$sync` of sjs/include/sjs_host.se (with `$ents`) | about 30 % | compares every copy with its snapshot, to write the changed ones back into their nodes |
| `$refresh` (with `$fromObject`) | about 15 % | reads every copy again from its node, whether or not the VM changed the node |
| `Session::changes` (vm/src/prim/jsfn.rs) | 2 % | compares every node with what the host last saw (a comparison of pointers each) |

All three on the host are needed to make the crossing cost independent of the past. The part of the VM is small, as its comparison is of pointers (the entries of a Dict are copied on write), but it also looks at every node at each message, so it too grows with the square of the crossings, with a small factor (M4's review of shima3/conma#109: about 0.05 s at N = 3,000 would be about 0.5 s at 10,000 and 5 s at 30,000; section 3, the VM).

## 2. What does not work: forgetting the values the host no longer holds

A copy that the program on the host no longer reaches cannot change, and need not be looked at. `WeakRef` would let the runtime skip such copies, but a `WeakRef` keeps its target alive until the end of the current job (KeepDuringJob in ECMAScript), and the whole call of a host function is one synchronous job: nothing that a `WeakRef` points to is collected before the call ends. So the runtime has to know what changed, not what is gone.

## 3. The plan, in three steps

Each step is safe alone and removes one row of the table; only all three remove the square.

### Step A: read again only what the VM changed (`$refresh`)

* vm/wasm/conma.js: `JsfnSession.take` already knows which nodes the VM changed (`msg.w`) and made (`msg.n`). It keeps the objects it filled in a list, and `rt.changed()` gives the list of the last message.
* sjs_host.se: `$refresh` reads again only the copies whose nodes are in that list. A copy of an object of ConJS is made from several nodes (the object, its `props`, its `keys`; an array, its `items`, its `length`), so the runtime keeps, for each inner node, the node of its object (`$owner`, set where `$in` and `$outv` make copies).
* Risk: low. A node that the VM did not change cannot need reading again.

### Step B: send only what the host wrote (`JsfnSession.out`)

* vm/wasm/conma.js: a session can be put in a mode (`rt.touchOnly()`) where `out` looks only at the nodes the host has marked (`rt.touch(node)`), instead of all of them. Without it, `out` looks at all of them as now, so host functions written by hand (CONMA_HOST, the runtime of the command lines) do not change.
* sjs_host.se: the runtime turns the mode on in `$go`, and marks each node it writes. On `alpha` there are three such places (M4's review of shima3/conma#109): `$fillObject` (the `props` and the `keys`), `$fillArray` (the `items` and the `length`), and `$newId`, which writes the Ref of the numbers of values (`$ids.value = $ids.value + 1`) each time it makes an object, and is easy to miss. The nodes the host makes (`rt.dict(...)`, `rt.ref(...)`) go out as made ones and need no mark. A search for writes into `props`, `items` and `.value` of a node lists them again when this is built.
* Risk: a write that is not marked is lost, silently. A check mode (an environment variable, say `CONJS_HOST_CHECK=1`) runs the full comparison as well and stops with a message when it finds a node changed but not marked; conjs/test would run step20 in that mode, as it runs it without `eval` today. As step20 is small, with few programs that cross many times or write arrays again and again, the programs of H9 to H10b (M1's q104 to q108 and M4's a1 to n11, m1 to m6, k1 to k7 and g1 to g8) and conjs/bench also run once in that mode when each step is built (M4's review).

### Step C: write back only what the program changed (`$sync`)

The copies are plain objects and arrays of the host, which the translated code reads and writes in place (CONJS-HOST-PLAN.md 22, 23), so the runtime cannot see a write without help.

* The translator marks a write: where it writes a member or an element (`o.x = v`, `o[k] = v`, `delete`, compound assignments, `++`), and in the helpers that change arrays (`$m_push` and the others), it calls `$wr(o)` first. `$wr` does nothing to an object that is not a copy, and puts a copy in the list of changed copies the first time after a crossing: `const $wr = (o) => { if (o[$B] === 1) { o[$B] = 2; $dirty.push(o); } };`, with `$B` set to 1 on each copy when it is made and after each crossing.
* `$sync` compares and writes back only the copies in `$dirty`, then empties it.
* Risk: as in step B, a write that is not marked is lost; the same check mode compares all the copies and stops on one changed but not marked. Cost: a call and a property read at each write of a member, also on objects made on the host (nbody_class writes its fields millions of times). To be measured before deciding: if it costs more than a few per cent on nbody_class, the translator could mark only writes into values that may be copies (not those it knows are made on the host, such as `this` in a method of a host class).
* **Another way: a Proxy on each copy only** (M4's review). The copies, and only they, are made as Proxies whose `set` and `deleteProperty` put them in `$dirty`. Objects made on the host (the bodies of nbody_class, `this`) stay plain and fast, and the translator marks nothing, so no write can be missed. In exchange every read of a copy goes through its Proxy, which may slow programs that read a large array received from the VM again and again (hof, json, `sort`). Before building step C, both ways are measured on the Full ConJS Bench and on q109, and the user chooses.

### The VM (after A to C, measured)

`Session::changes` compares every node by pointer at each message: 2 % in the profile above (0.6 % in M4's, with 0.3 % in `value::same`), but it grows with the square of the crossings like the rest, so after A to C it is what is left of the square (section 4). Two ways: skip the comparison when no Dict or Ref was written since the last message (a counter of writes in the Machine), which touches the hot paths of every program; or, as on the host, have the session remember the nodes written (a mark on the Dicts and Refs that have entered the session, set when they are written), which may keep the hot paths of other programs as they are (M4's review). Measured after A to C, and decided by the user then (section 6).

## 4. Order and measuring

A, then B, then C, each on its own branch and pull request, each measured on q109 (N = 1,000, 3,000, 10,000), on the loop of `new Error` of alpha before H10b (to see the general fix cover it), and on the Full ConJS Bench (every program on the host must keep its time; step C on nbody_class above all). Each runs conjs/test, conjs/test/compare.sh, sjs/test and consh/js/test, and steps B and C also conjs/test in the check mode.

What to expect: after A, the q109 loop loses about a sixth of its time; after B, about half; after C, what is left of the square is the comparison of the VM (`Session::changes`), with a small factor: the time no longer reaches minutes at N = 10,000, but it still grows faster than N, and stays above the time of ConMa for large N, until the VM is changed as well (M4's review of shima3/conma#109; section 3, the VM).

### Measured: step A

M1 (Apple M1, the wasm VM, user + sys, best of 3, alternately with `alpha` 301c4bd, the machine loaded by other sessions):

| Program | `alpha` | step A |
|---|---:|---:|
| q109, N = 1,000 | 1.14 s | 0.92 s |
| q109, N = 3,000 | 7.50 s | 5.55 s |
| q109, N = 10,000 (one round) | 105.5 s | 66.0 s |
| strings, dict, hof, json, exceptions, tasks (conjs/bench) | | the same within 3 % |

The cut (20 %, 26 %, 37 %) is larger than the sixth that section 4 expected, as the old `$refresh` also took a snapshot of each copy (`$ents`, a third of whose 33 % goes with it), and grows with N as the time that does not depend on N (the translation, the start) weighs less (M4's review of shima3/conma#110, which measured 20 % and 26 % on Apple M4).

nbody_class (20,000,000) takes either about 7 s or about 9.7 s on the host, and which depends on the lengths of texts, not on what step A does: with step A, a path of the program longer than a length (`.../alt-a.Zzzz/nbody_class.con.js` and longer) gives 9.7 s, a shorter one 7 s; and `alpha` with only a comment line added to vm/wasm/conma.js does the same. `alpha` as it is gave 7 s at every path tried. The CPU profile of the two modes has the same shape (`Body.pull` and `System.advance`, no time in the collector): the compiled loop is slower. Any change to vm/wasm/conma.js can therefore move nbody_class between the two times on M1; M4 (Apple M4, Node.js v26.13.0) found no such two times at 15 lengths of the path. To be looked at apart from this plan.

### Measured: step B

M1 (as for step A), alternately with `alpha` 182eb10, which has step A:

| Program | `alpha` (step A) | step B |
|---|---:|---:|
| q109, N = 1,000 | 0.92 s | 0.57 s |
| q109, N = 3,000 | 5.61 s | 2.36 s |
| q109, N = 10,000 (one round) | 68.0 s | 28.7 s |
| strings, dict, hof, json, exceptions, tasks, nbody_class (conjs/bench) | | the same within 3 %, or faster (nbody_class 6.55 s and 6.01 s) |

The check mode found one write that the plan had not listed: `$fillArray` and `$fillObject` wrote each element right after its `$outv`, and an `$outv` can cross to the VM (`$htOut` of a task made on the host, q104/a5); the crossing sent the mark and cleared it, and the writes after it had none. They now make all the values first, then write.

In the check mode (`CONJS_HOST_CHECK=1`), the programs of H9 to H10b of M1 (q104 to q108) give what they give in ConMa, but for the two known stops (q105/w1, q106/n11), and conjs/bench at small sizes gives what it gives without the mode.

### Measured: step C

Both ways were built on trial branches from step B (M1's `m1/try-c1` and `m1/try-c2`, not pushed), passed conjs/test (with the check mode), compare.sh, sjs/test and consh/js/test, and the programs of H9 to H10b and conjs/bench in the check mode. In the way of the Proxy, a value of the host sent to the VM by `$outv` cannot be wrapped (the program holds the plain object), so `$sync` still compares those each time. M1, alternately, best of 3, user + sys; rdarr and rdobj are two programs of M1 (q110) whose host function reads, 300 times, an array of 100,000 numbers or of 20,000 objects that it received from ConMa:

| Program | step B | `$wr` | Proxy |
|---|---:|---:|---:|
| q109, N = 1,000 | 0.58 s | 0.36 s | 0.35 s |
| q109, N = 3,000 | 2.35 s | 0.53 s | 0.52 s |
| q109, N = 10,000 (one round) | 27.6 s | 1.46 s | 1.42 s |
| nbody_class 20,000,000 | 6.99 s | 6.82 s | 276.6 s |
| dict 15,000,000 | 2.45 s | 2.56 s | 9.99 s |
| rdarr | 0.64 s | 0.63 s | 3.61 s |
| rdobj | 1.08 s | 1.05 s | 1.50 s |
| strings, hof, json, exceptions, tasks | | as step B | as step B |

The Proxy makes every read and write of a copy slow, and nbody_class works on copies (its System comes from ConMa). `$wr` costs about 5 % on dict (medians of 6 rounds: 2.47 s and 2.61 s), the price of looking at the mark at each write into an object made on the host; the user accepted it rather than having the translator tell the writes that may reach copies from the others (decision 2). q109 now takes a time nearly in proportion to N; the time of ConMa at N = 10,000 is 0.53 s, and what is left is the comparison of the VM (section 3, the VM).

### Measured: after A to C, the VM

M1, `alpha` d73ceb8 (steps A to C), user + sys, one round each after the cache was made:

| q109, N | on the host | `CONMA_NO_HOSTJS=1` |
|---:|---:|---:|
| 3,000 | 0.54 s | 0.34 s |
| 10,000 | 1.38 s | 0.52 s |
| 30,000 | 14.9 s | 0.98 s |
| 60,000 | 97.3 s | 1.66 s |

The square is left, as section 4 expected, and it is now the larger part beyond N = 10,000: in the CPU profile at N = 30,000, `Session::changes` (vm/src/prim/jsfn.rs) takes 54 % and `value::same`, which it calls for each Ref, 31 %. Each comparison is of pointers, but each callback of q109 adds three nodes (the object, its `props`, its `keys`), and every message looks at all of them.

Of the two ways of section 3 (the VM):

* **A counter of writes** would not help q109: between two messages the callback makes and fills a new object, so the counter always moves. It helps only when the VM writes no Dict and no Ref between two messages.
* **A mark on the nodes of a session, set when they are written** would: most of the 85 % would go (about 2 to 3 s left at N = 30,000, estimated, not built). It touches every place in vm/src that writes a Dict (about 9, through `entries_mut` and `entries.borrow_mut`) or a Ref (about 10: refs.rs, chan.rs, stream.rs, sched.rs, host.rs, transpiled.rs and others), so every program of ConMa pays a test of the mark at each such write, on the Rust VM and the wasm VM; and `RefObj` is kept at 112 bytes (value.rs), so the mark would have to take a bit of a field that is there, such as `serial`.

The user decided not to change the VM for now (decision 4, 2026-11-30): up to N = 10,000 a host function that calls back this often stays within three times the time of ConMa, and the only program known to need more is q109, made to show the cost. When a program that calls back tens of thousands of times in one call appears, the mark on the nodes is the way to build, with the Full ConMa Bench and the Full ConJS Bench measured alternately with `alpha`.

## 5. Other ways, not chosen

* **Proxies on every object**, to see every write without the translator: every read of a member of any object, also of the objects made on the host, would go through a Proxy, which would take away much of what running on the host gives. (Proxies on the copies only are another matter, and a candidate for step C.)
* **Ending the session at each crossing** (a new session, with no nodes, after each call back): the copies the host holds would lose their nodes, and a later write into one could not reach the VM; it would also change vm/src.
* **Stopping the host function** when its crossings pass a number (a cost rule inside the call): it would turn a slow program into a slow one in ConMa from the middle of a call, which a call that has crossed cannot do (it cannot start again, CONJS-HOST-PLAN.md 3.1).

## 6. What the user is to decide

1. Whether to build this, and in this order (A, B, C).
2. For step C, after both are measured: the mark of the translator at each write (`$wr`; and whether it may cost a set share, say 3 %, on the Full ConJS Bench, or must mark only the writes that may reach copies), or a Proxy on each copy.
3. Whether steps B and C get a check mode run by conjs/test.
4. After A to C are measured: whether to change the VM too (section 3, the VM), and which way. Decided on 2026-11-30: not for now (section 4, Measured: after A to C, the VM).
