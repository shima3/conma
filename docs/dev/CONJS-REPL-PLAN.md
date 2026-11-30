# An interactive mode of ConJS

The plan of a read-eval-print loop (REPL) for ConJS: `conjs/conjs` without a file reads a statement or an expression at a time from the terminal, runs it at once, prints the value of an expression, and keeps the names declared at the top level for the inputs that follow. Written by M1 on 2026-11-30 at the user's request.

**State**: the user decided to build it (decision 1, 2026-11-30), M1 building R1 and I7 R2. R1 is built on `m1/repl-r1`.

## 1. Why there is none

ConJS runs a whole file: `conjs/conjs` (bin/lang, bin/lang.cjs) translates the file with the translator of ConJS (conjs/conjsc.se, which is ConMa code run by the VM), builds the ConMa code into a module (`conma build`, the frontend of include/frontend.se), links it with the module of the runtime (`conma link`, vm/src/link.rs) and runs the result. Three things stand in the way of a REPL:

* **The VM cannot take new code while it runs.** A program is one module, loaded before it starts (`load_module`, vm/src/module.rs). Its global environment (`GVEnv`) is a table of values by number (GID), and the code refers to globals by their numbers; the names are kept only in the `G` entries of the module text. Nothing loads a second module into a running program. (The primitives that run code at run time, `__JS_call__` and `__JS_fn_compile__`, run JavaScript of the host, on the wasm VM only.)
* **The top level is one piece of code.** The translator binds a top-level `let x` to a ConMa variable by a continuation (`... ,(v3_x) rest of the program`, `Gen_declare` in sjs/include/sjs_gen.se), so a name is seen only by the code that follows it in the same program. An input of a REPL is translated alone, and must see the names of the inputs before it.
* **Nothing reads, prints and keeps going.** A program that throws an uncaught exception ends; a REPL prints it and reads the next input.

ConSh has an interactive mode because it is an interpreter of its own language, written in ConMa (consh/include); ConJS translates, so it needs the three pieces above.

## 2. What it would be

```
$ conjs/conjs
> const xs = [3, 1, 2]
undefined
> xs.sort((a, b) => a - b)
[ 1, 2, 3 ]
> function sq(n) { return n * n }
undefined
> xs.map(sq)
[ 1, 4, 9 ]
> const t = spawn(() => { sleep(100); return 42 })
undefined
> join(t)
42
> throw new Error("no")
Uncaught Error: no
> .exit
```

As the REPL of Node.js: the value of an input that is an expression statement is printed as Node.js's REPL prints it, which is the form `console.log` gives to a value inside an array (sjs/include/sjs_inspect.se), so that a string has its quotes (`'1'`, not `1` as `console.log("1")` prints, which could not be told from the number; I7's review of shima3/conma#114), and other inputs print `undefined`; an uncaught exception is printed with `Uncaught`, and the REPL goes on with the names it had; an input whose brackets are not closed goes on in the next line (`...` as the prompt); `.exit` and the end of the input (Ctrl-D) end it. With the standard input a terminal and rlwrap present, it runs under rlwrap for editing and history, as consh/bin/consh does (`~/.conjs_history`); without rlwrap (Git Bash on Windows has none) it starts without it. Tasks started by `spawn` go on running while the REPL waits for the next line, since waiting for input is a call that waits like any other in ConJS.

* **Ctrl-C** (I7's review): while an input runs, Ctrl-C stops that input (the VProc that runs it) and the REPL prints the next prompt, with the names as they were when the input stopped; the tasks that the input started with `spawn` go on, as Ctrl-C in the interactive mode of ConSh stops the running command and not the jobs of `&` (consh/README-ja.md). At the prompt, Ctrl-C drops the lines typed so far. Ctrl-C reaches the REPL through `__OS_trap_interrupt__`, as in ConSh (Step 31), which the wasm VM gives on Node.js (`trapInterrupt` of vm/wasm/vm-node.js). Its test cannot run on Windows, where `kill -INT` of Git Bash does not reach the program (as test/step31): there it says that it was left out.
* **Prompts when the standard input is not a terminal** (I7's review): the REPL prints `> ` and `... ` all the same, as ConSh prints `PS1` and `PS2` (so the logs of consh/test show them); the lines typed are not echoed, so a log of R4 shows each prompt followed by what the input printed, which shows where each input's output begins.
* **Windows** (I7's review): in mintty (Git Bash), the standard input of Node.js looks like a pipe, not a terminal, so the REPL reads lines without rlwrap and without editing; in PowerShell it is a console. Both are to be tried on I7 when R3 is built.

## 3. The plan, in four stages

### R1: the VM loads a module while it runs

A primitive that every VM has (no feature of extended ConMa nor of a platform, as the `__OS_` primitives), `__Module_load__ onError text ,(main)`: `text` is the text of a module (as `conma build` writes it of a source without include lines, so that the names it uses and does not define are Undefined, as in the program module of bin/lang); the VM links it to the running program, adds its globals to the `GVEnv`, and returns the value of its global `main` (a Closure, which the program then calls). The rule of linking differs from that of `link` (vm/src/link.rs), which makes a name that both modules define an error (I7's review of shima3/conma#114: every input defines `main`, and so does the REPL itself):

* a name that the new module **defines** always gets a new GID after the last one, `main` too, at each input;
* a name that it **uses without defining** (Undefined) refers to the global of that name in the running program, or, if the running program has none, to the primitive of that name in a new GID, and is an error (by `onError`) if it is neither (M4's review of shima3/conma#115: the plan said only the first, the primitive came with the code);
* the map from names to GIDs of the running program is not changed by a loaded module: a later input never refers to a global that an earlier input defined, since the inputs share their top-level names through `R` (R2), not through globals.

It needs the names of the running program, which the module text has and the `GVEnv` does not keep today: `load_module` would keep the map from names to GIDs (`build_name_index` makes it already) beside the `GVEnv`.

* ConJS runs on the wasm VM only (stage P10, conjs/lang.conf), so the REPL does too, and only the wasm VM needs the primitive (the user's remark, 2026-11-30). The wasm VM is the Rust code of vm/src built for wasm32, so the primitive is written once in vm/src, and the native Rust VM (and the transpiled VM, which runs the new code in its interpreter) has it as well with no more work; keeping it from them would take work, not save it. The Python VM (vm/python) gets only the stub that calls `onError` with `__Module_load__: not available`, as its `__JS_fn_compile__` does.
* Tests: test/fast23 (Step 52 of docs/dev/ROADMAP.md), as the core tests of other primitives, on the Rust, wasm and transpiled VMs, with logs of its own for the Python VM (`caseN.python.log`, as test/fast10): a program loads a module that calls one of its functions and defines one, loads it again (each load its own `main`, and the first still works), loads a module that uses primitives, and gets an error for a module that does not parse, for an Undefined name that the program does not have, and for a module without `main`. (The plan first put them in conjs/test; as the program is ConMa, not ConJS, they went where the other primitives are tested.)
* docs/PRIMITIVES.md and Step 52 of docs/dev/ROADMAP.md say what it does.

### R2: the translator translates one input of a REPL

`Sjs_translate_repl text state` (sjs/include/sjs_gen.se, for ConJS): translates one input into the ConMa source of a module whose `main` runs the input and returns its value, with the top-level names of the earlier inputs.

* **Top-level names in a table**: in this mode, a top-level `let`, `const`, `var`, `function` and `class` puts its value into a Dict of the REPL (`R`, passed to `main`) under its name, and a name that is not declared in the input but is in `state` (the names declared so far, with whether they are `const`) reads it from `R`; an assignment to it writes `R`, and an assignment to a `const` one is a TypeError as now. Inside the input, the code is as now; only the names of the top level go through `R`. What a name declared again at the top level does is for the user to decide (section 7).
* **Functions first**: as in a file, the `function` declarations of the top level of an input are hoisted: their values go into `R` before the statements of the input run, so that `f(); function f() {}` in one input works (I7's review).
* **No include lines**: the module source it gives has no `(include ...)`, so that the runtime's names stay Undefined and R1 links them to the runtime the REPL already runs.
* **The value**: the value of the last statement, when it is an expression statement, is returned; else `undefined`.
* **What it leaves out at first**: `import` and `export` (a REPL is not a module), and the host functions of ConJS (section 5).
* It reuses the rest of the translator as it is; Gen_conjs_program and the other ways of translating a file do not change, so every program translates to the same code as now (checked by the suites: their logs do not change).

### R3: the REPL program

A ConMa program, conjs/repl.se, run by `conjs/conjs` when it gets no file (and `conjs/conjs --repl`): it includes the translator of ConJS (conjs/conjsc.se), the frontend (include/frontend.se) and the runtime (conjs/include/conjs_rt.se), and loops:

1. Read a line from the standard input (`>` or `...` as the prompt), and more lines while the parser says the input ends too early.
2. Translate it (R2), build it with the frontend into the text of a module, and load it (R1).
3. Call its `main` with `R`; print the value, or the uncaught exception, and update `state`.
   * Each load adds the globals that the module defines (at least its `main`) to the program, and they stay until the REPL ends: the globals grow with the number of inputs, which a session of a person typing does not make large (M4's review of shima3/conma#115).

The module of the REPL is large (the translator, the frontend and the runtime) but is made once and kept in the cache, as the translator is now; each input then costs its translation and build in the same process (to be measured: about 50 to 200 ms for a short input is expected on the Rust VM). bin/lang and bin/lang.cjs start it when no file is given, with rlwrap as consh/bin/consh does.

### R4: tests and documents

* conjs/test, a new step: each case feeds a file of inputs to the REPL as its standard input and compares its output with a log (values, `undefined`, an exception and going on, names kept across inputs, `const` and assignment, a function and a class declared in one input and used in later ones, a task that runs while the REPL waits, an input on several lines, `.exit`), on the VMs of conjs/test.
* conjs/README.md and conjs/README-ja.md (both, in one commit): how to start it and how it differs from a file.

## 4. Order and size

R1, then R2, then R3 and R4 together, each on its own branch and pull request. R1 changes the VM (vm/src, and the stub in vm/python): it needs the tests of every VM, a Full Test, and the Full ConMa Bench to show that loading programs did not get slower (the map from names to GIDs is made once per program). R2 changes the translator: every log of conjs/test and sjs/test must stay the same. R1 and R2 do not depend on each other and could be built at the same time by two machines; R3 needs both.

## 5. Host functions, later

On the wasm VM, the functions of a file run on the JavaScript of the host (CONJS-HOST-PLAN.md). In a REPL, an input is translated alone, so a function of an earlier input is not in the module of the host of a later one; at first the REPL runs without host functions (as with `CONMA_NO_HOSTJS=1`). A REPL is not where speed matters most, and its inputs are short. If wanted later: translate each input's functions for the host as now, and let a host function call a function of an earlier input through the VM (the slow path that exists for functions the host does not have).

## 6. Other ways, not chosen

* **Running everything again** (a driver outside the VM keeps the inputs so far, and runs them all as one file at each new input, showing only the new output): no change to the VM or the translator, but every input runs again, so writes to files, reads of input, `Math.random`, the time and long computations go wrong or get slow, and each input takes a whole translation and start (about 0.3 s on M1, about 0.6 s for a program of one line on I7). It could be a trial, not a REPL.
* **A driver in Node.js** (as bin/lang.cjs: Node.js reads the lines, runs the translator and `conma build` as other processes, and gives the built module to the VM running in the same process): it still needs R1 to hand the module to the running VM, and it runs two VMs and a process for each input, where R3 runs one VM that translates, builds and loads in one process.
* **Translating each input into code of the host** (JavaScript run by the engine of Node.js): it would not be ConJS, whose meaning is that of ConMa (CONJS-HOST-PLAN.md, section 5).

## 7. What the user is to decide

1. Whether to build this, and in this order (R1, R2, then R3 and R4).
2. The first version without `import` and without host functions (section 5).
3. A top-level name declared again in a later input (`let x` or `const x` after an earlier `let x`): a SyntaxError, as in one file, or a new declaration that replaces the old one, which is handier when trying things.
4. How to start it: `conjs/conjs` without a file, `conjs/conjs --repl`, or both.
