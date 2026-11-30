# ConMa Built-in Primitives Reference

This document defines the standard built-in primitives available in the ConMa environment. All primitives follow the Continuation Passing Style (CPS) and are named with a `__` prefix.

## 1. OS Interaction Primitives

These primitives manage external processes and stream-based I/O.

### `__OS_get_envDict__ ,(envDict)`
* **Description**: Retrieves the environment variables of the current interpreter process.
* **Returns**: A new Dict (String → String) copied from the current environment variables. Changing the Dict does not change the interpreter's environment.
* **Usage**: Typically used to capture the parent environment before modifying it to pass into `__OS_spawn__`.

### `__OS_spawn__ onError commandMSeq inputStream outputStream errorStream envDict ,(OSProc)`
* **Description**: Launches an external operating system process with a specified environment.
* **Arguments**:
    * `commandMSeq`: An `MSeq` of Strings where the first element is the executable and subsequent elements are arguments. If the executable contains `/`, it is used as a path; otherwise it is searched for in the `PATH` of `envDict`, as `execvpe` does.
    * `inputStream`: An input Stream (the read end of a pipe) for the process's standard input, or null to inherit the interpreter's standard input.
    * `outputStream`: An output Stream (the write end of a pipe) for the process's standard output, or null to inherit the interpreter's standard output.
    * `errorStream`: An output Stream for the process's standard error, or null to inherit the interpreter's standard error.
    * `envDict`: A Dict (String → String) defining environment variables for the spawned process. The environment of the new process is exactly envDict.
* **Behavior**:
    * The process runs in the current directory of the current VProc (see `__OS_chdir__`).
    * Before the process starts, the interpreter writes out its own buffered standard output and standard error, so that they come before the process's output.
    * The Streams are not closed. The program closes the Streams it no longer needs with `__OS_close__`; for example, a reader of the process's output sees EOF only after every copy of the write end, including the program's own, has been closed.
    * When the interpreter exits, processes that are still running are left running; they are neither waited for nor killed.
* **Returns**: An `OSProc` object representing the spawned process.
* **Error**: It invokes the continuation specified by `onError` with an error message string if `commandMSeq` is not a non-empty MSeq of Strings, a Stream is of the wrong direction or closed, `envDict` is not a Dict of Strings, or the process cannot be started (for example, the executable is not found or not executable).


### `__OS_spawn_detached__ onError commandMSeq inputStream outputStream errorStream envDict ,(OSProc)`
* **Description**: Like `__OS_spawn__`, but the process starts in a new session (`setsid`).
* **Behavior**: The process is not in the process group of the terminal, so a Ctrl-C (SIGINT) or Ctrl-Z typed at the terminal does not reach it, and it has no controlling terminal: reading the terminal does not stop it with SIGTTIN, and closing the terminal does not send it SIGHUP. Waiting, polling and signals work as for `__OS_spawn__`.
* **Usage**: The interactive mode of ConSh starts the external commands of `&` jobs with it, so that Ctrl-C stops only the foreground command.
### **`__OS_poll__ onError OSProc ,(status)`**
* **Description**: Checks whether the process has terminated (non-blocking).
* **Returns**: If the process has terminated, returns its exit code Number; otherwise, returns `null`. If a signal terminated the process, the exit code is the negative signal number (for example, `-9`). Once the process has terminated, every later call returns the same exit code.
* **Usage**: To wait for a process without using the CPU, use `__OS_wait__`. Calling `__OS_poll__` repeatedly also works (other VProcs run between the calls), but it keeps the interpreter busy.
* **Error**: If an error occurs, it invokes the continuation specified by `onError` with an error message string.

### **`__OS_wait__ onError OSProc ,(status)`**
* **Description**: Waits until the process has terminated and returns its exit code Number, in the same form as `__OS_poll__`.
* **Behavior**: If the process has already terminated, it returns at once. Otherwise the current VProc waits, and other VProcs keep running. When no VProc is ready, the interpreter sleeps until a process exits, without using the CPU.
* **Error**: If `OSProc` is not an OSProc, invokes `onError` with an error message string.

### **`__OS_wait_readable__ onError inputStream ,()`**
* **Description**: Waits until `inputStream` has data or is at EOF, so that the next `__OS_read__` does not return `""`.
* **Behavior**: If the Stream is already readable, it returns at once. Otherwise the current VProc waits, as with `__OS_wait__`. It also wakes up if another VProc closes the Stream; the next `__OS_read__` then goes to `onError`.
* **Error**: If `inputStream` is not an input Stream or is closed, invokes `onError` with an error message string.


### **`__OS_wait_writable__ onError outputStream ,()`**
* **Description**: Waits until `outputStream` can take at least `PIPE_BUF` bytes (512 or more) without blocking, so that the next `__OS_write__` of that many bytes or fewer does not block the interpreter.
* **Behavior**: If the Stream is already writable, it returns at once. Otherwise the current VProc waits, as with `__OS_wait__`, and other VProcs keep running. It also returns when the reader of a pipe has closed it (the next `__OS_write__` then goes to `onError`), and when another VProc closes the Stream.
* **Usage**: `__OS_write__` blocks the whole interpreter while the OS cannot take the data. A VProc that writes to a pipe read by a process whose output another VProc reads should write in pieces of at most 512 bytes, each after `__OS_wait_writable__`.
* **Error**: If `outputStream` is not an output Stream or is closed, invokes `onError` with an error message string.
### `__OS_kill__ onError OSProc signal ,()`
* **Description**: Sends the signal `signal` (a Number from 1 to 64, such as 15 for SIGTERM) to the process.
* **Behavior**: Nothing happens if the process has already been waited for with `__OS_wait__` or `__OS_poll__`.
* **Error**: Invokes `onError` with an error message string if `OSProc` is not an OSProc, `signal` is not an integer from 1 to 64 (also for an infinite number or NaN), or the OS cannot send the signal.


### `__OS_dup__ onError Stream ,(Stream)`
* **Description**: Passes a new Stream on a duplicate of the file descriptor of `Stream` (`dup`), with the same mode, to the LCont.
* **Behavior**: Closing either Stream does not close the other; the open file stays open until both are closed. A program can give each user of an open file its own Stream to close, as the OS does for child processes.
* **Error**: Invokes `onError` with an error message string if `Stream` is not a Stream, is closed, or the OS cannot duplicate it.
### `__OS_getpid__ ,(Number)`
* **Description**: Passes the process ID of the interpreter to the LCont. Every VProc gets the same number.

### `__OS_listdir__ onError path ,(names)`
* **Description**: Passes the names in the directory `path` to the LCont, as an `LList` of Strings in code point order. `"."` and `".."` are not included; names that start with `.` are.
* **Behavior**: A relative `path` is relative to the current directory of the current VProc. The names have no directory part.
* **Error**: Invokes `onError` with an error message string if `path` is not a String, does not exist, or is not a directory.

### `__OS_trap_interrupt__ Ref ,()`
* **Description**: From now on, SIGINT (Ctrl-C) does not stop the interpreter. Instead, each SIGINT sets the value of `Ref` to a new Number, the number of SIGINTs received since this call.
* **Behavior**: The VProcs waiting for `Ref` with `__Ref_wait_change__` wake up, also while the interpreter sleeps in `select` waiting for the OS. Processes started with `__OS_spawn__` keep the default action of SIGINT, so a Ctrl-C at a terminal stops the external commands in its foreground process group as usual.
* **Usage**: The interactive mode of ConSh stops only the running command on Ctrl-C.

### `__OS_sysconf__ onError name ,(Number)`
* **Description**: Passes the value of the system configuration variable `name` to the LCont. `name` is a String with one of the names of `sysconf(3)`, such as `"SC_ARG_MAX"` (the maximum bytes of the arguments and environment of a new process) or `"SC_OPEN_MAX"`.
* **Error**: Invokes `onError` with an error message string if `name` is not a String, is not a known name, or the OS has no value for it.

### `__OS_exit_normal__ ,()`
Behavior:
Terminates the current OS Process (that is, the interpreter) with an exit code of 0.

### `__OS_exit_error__ ,()`
Behavior:
Terminates the current OS Process (that is, the interpreter) with an exit code of 1.

### **`__OS_exit__ onError Number ,()`**
* **Description**: Terminates the current OS Process (that is, the interpreter) with the exit code `Number`, even if other VProcs are still running.
* **Behavior**: As with `__OS_exit_normal__` and `__OS_exit_error__`, the output already written is flushed. A shell uses it to exit with the status of its last command.
* **Error**: If `Number` is not an integer from 0 to 255, invokes `onError` with an error message string. A non-Number argument stops the VProc with an error.

### `__OS_get_String__ ,(String)`
Behavior:
Gets a `String` from standard input and passes it to the LCont.
It reads through its own buffer, so a program should not mix it with reading the Stream from `__OS_get_stdin__`.

### `__OS_get_stdin__ ,(inputStream)` / `__OS_get_stdout__ ,(outputStream)` / `__OS_get_stderr__ ,(outputStream)`
* **Description**: Passes the interpreter's own standard input (an input Stream), standard output or standard error (output Streams) to the LCont.
* **Returns**: The same Stream each time it is called, so closing it is seen by every later call.
* **Behavior**: These Streams can be used with `__OS_read__`, `__OS_write__`, `__OS_close__` and `__OS_spawn__` like a pipe end. Writing to standard output or standard error keeps the order with `__OS_print__` and `__OS_print_error__`. Closing one marks the Stream as closed, but the interpreter keeps the OS file descriptor open for its own output.

### `__OS_print__ String ,()`
Behavior:
Writes the `String` to standard output.
No newline is appended.
After execution, it resumes the **LCont** with an empty OList — no values are passed to the continuation.

### `__OS_print_error__ String ,()`
Behavior:
Writes the `String` to standard error.
No newline is appended.
After execution, it resumes the **LCont** with an empty OList — no values are passed to the continuation.

### `__OS_pipe__ ,(inputStream outputStream)`
* **Description**: Creates a new unidirectional pipe.
* **Returns**: An OList containing two elements: the `inputStream` (read end) and the `outputStream` (write end).

### `__OS_read__ onError inputStream ,(data)`
* **Description**: Reads available data from the `inputStream`.
* **Returns**: The `data` read, which can be one of the following:
    * **`"..."` (Non-empty string)**: The actual data retrieved from the stream.
    * **`""` (Empty string)**: No data is currently available, but the stream remains open (the writer has not closed the pipe).
    * **`null`**: End of File (EOF). The stream has been closed by the writer.
* **Error**: If a system-level read error occurs, it invokes the continuation specified by `onError` with an error message string.

### `__OS_write__ onError outputStream data ,()`
* **Description**: Writes `data` to the `outputStream`.
* **Behavior**: Upon completion, resumes the continuation with an empty OList.
* **Error**: If the write fails, invokes `onError` with an error message string.

### **`__OS_close__ onError stream ,()`**
* **Description**: Closes the specified `stream` (input or output).
* **Behavior**: Upon completion, resumes the continuation with an empty OList.
* **Error**: If the stream cannot be closed (e.g., already closed or invalid handle), invokes `onError` with an error message string.

### **`__OS_open__ onError path mode ,(Stream)`**
* **Description**: Opens the file `path`, relative to the current directory of the current VProc.
* **Behavior**: `mode` is one of the following Strings:
    * **`"r"`**: Opens the file for reading and returns an input Stream.
    * **`"w"`**: Creates the file, or empties it if it exists, and returns an output Stream.
    * **`"a"`**: Creates the file if it does not exist and returns an output Stream that writes at the end of the file.
* **Returns**: The Stream. It is used with `__OS_read__`, `__OS_write__`, `__OS_close__` and `__OS_spawn__` like a pipe end.
* **Error**: If `path` or `mode` is not a String, `mode` is not one of the above, `path` is a directory, or the OS cannot open the file (for example, it does not exist or permission is denied), invokes `onError` with an error message string.

### **`__OS_open_tracked__ onError path mode Ref ,(Stream)`**
* **Description**: Opens the file `path` as `__OS_open__` does and, in the same step, records the Stream in `Ref`.
* **Behavior**: On success, the value of `Ref` (an LList or null) becomes the LList with the Stream in front of it, as `__LList_cons__` would make it, before the Stream is returned. A VProc is killed only between two steps, so a program that records the files it opens (to close them if the VProc is killed) never has a file open but not recorded. VProcs waiting for the Ref to change (`__Ref_wait_change__`) are woken as by `__Ref_set__`.
* **Returns**: The Stream.
* **Error**: As `__OS_open__`, and if `Ref` is not a Ref whose value is an LList or null, invokes `onError` with an error message string; then no file is opened and the Ref is unchanged.

### **`__OS_chdir__ onError path ,()`**
* **Description**: Changes the current directory of the current VProc to `path`.
* **Behavior**: Each VProc has its own current directory, an absolute path. The first VProc starts in the directory where the interpreter was started, and a VProc made by `__VProc_spawn__` starts in the current directory of the VProc that made it; after that, `__OS_chdir__` changes only the current VProc's. A relative `path` is relative to the current directory of the current VProc, and the new current directory is its real path (symbolic links resolved), as `__OS_getcwd__` of the OS gives. The current directory is used for relative paths in `__OS_open__`, `__OS_chdir__`, `__OS_realpath__` and the `sourceFileName` of `__VProc_spawn__`, and as the working directory of processes started by `__OS_spawn__`. The interpreter's own current directory does not change.
* **Error**: If `path` is not a String, or the OS cannot change to it (for example, it does not exist or is not a directory), invokes `onError` with an error message string.

### **`__OS_getcwd__ ,(String)`**
* **Description**: Passes the absolute path of the current directory of the current VProc to the LCont.

### **`__OS_realpath__ onError path ,(String)`**
* **Description**: Returns the absolute path of `path`, with `.`, `..` and symbolic links resolved.
* **Behavior**: A relative `path` is relative to the current directory of the current VProc (see `__OS_chdir__`). Two paths name the same file if their real paths are equal, so this can be used to find a file that is given twice under different names.
* **Error**: If `path` is not a String, or does not exist (including the empty String and a path that goes through a missing directory, such as `none/..`), invokes `onError` with an error message string.

### **`__JS_call__ onError code args ,(inputStream outputStream)`**
* **Description**: Has the host of the VM evaluate the JavaScript `code` (a String) with `args` (an LList whose elements are Strings and LLists of the same kind). Returns an input Stream from which the result is read, and an output Stream whose writes go to the code as its standard input.
* **Behavior**: Only the VM for wasm32 (`vm/wasm`) has JavaScript. It makes a pipe, gives its write end to the host and returns its read end; what is written to `outputStream` goes to the host, and closing it ends the standard input of the code. The host evaluates `code` as an expression in its global scope, where `stdin` names the standard input; if the value is a function, it calls it with `args` (Strings, and arrays for LLists); it waits for a Promise. It writes lines of S-expressions that `__Sexp_read__` reads, and then closes the pipe. The last line is the result: `(r s "text")` for a string (a number, a boolean, a BigInt or another object is made into one with `String()` or `JSON.stringify`), `(r l (...))` for an array (an element that is an array is a list; `null` and `undefined` are `""`), `(r n)` for `undefined` and `null`, or `(e "message")` for an exception (`"Name: message"` for an Error). Lines before it are `(o "text")` and `(x "text")`, what the code wrote with `console.log` and `console.error`, and `(i)`, a request for the next element of standard input, which the program answers by writing that element to `outputStream` as a line, a String in double quotes, or the line `end` at its end. A result `(r t)` is an iterator (any iterable object but an array or a string): for each line `n` that the program writes to `outputStream`, the host writes the next element as `(t "text")` or `(t (...))`, or `(d)` at the end, or `(e "message")`. Closing `outputStream` tells the host that the program no longer reads: the host stops the call (an iterator with its `return()`), and forgets the JavaScript values that the call gave (`__JS_value__`). The VM closes `outputStream` also when the last reference to it is dropped, so that a program can keep it with the values it holds. The VProc reads the Stream as any other, so it waits for the result while the other VProcs run. (Design, for the developers: 2.1 and 2.2 of docs/consh/dev/JS-PLAN-ja.md, in Japanese.)
* **Usage**: The builtin `js` of ConSh.
* **Error**: If `code` is not a String, or `args` is not an LList of Strings and LLists, invokes `onError` with an error message string. The native VMs (`vm/python/vproc_step.py` and `vm/`) have no JavaScript: with correct arguments, they invoke `onError` with `"__JS_call__: JavaScript is not available"`.

### **`__JS_value__ onError id ,(String)`**
* **Description**: Returns the JavaScript value numbered `id` (a String) in the host of the VM, as the S-expression of a value of ConSh that `__Sexp_read__` reads: `(s "text")` for a string (a number, a boolean, a BigInt or another object is made into one with `String()` or `JSON.stringify`, or `String()` when that fails), `(l (...))` for an array (as in a result of `__JS_call__`), `(n)` for `undefined` and `null`, and `(f)` for a function.
* **Behavior**: Only the VM for wasm32 (`vm/wasm`) has JavaScript. It asks the host at once and does not wait (wasm imports are synchronous), so the value is made from the object as it is now. The numbers are those that the host gives in the results of `js name= code` and of SJS, `(( ))` and `$(( ))`. (How ConSh uses them, for the developers: 2.5 and 3.23 of docs/consh/dev/JS-PLAN-ja.md, and docs/consh/dev/SAFEJS-PLAN-ja.md, in Japanese.)
* **Usage**: A shell variable of ConSh that holds a JavaScript value, when it is read with `$`.
* **Error**: If `id` is not a String, or the host has no value of that number, invokes `onError` with an error message string. The native VMs (`vm/python/vproc_step.py` and `vm/`) have no JavaScript: with a String, they invoke `onError` with `"__JS_value__: JavaScript is not available"`.


### **`__JS_fn_compile__ onError text ,(module)`**
* **Description**: Makes the JavaScript `text` into a module of functions of the host, and returns its number (a Number). The host evaluates `text` as the body of a function of one argument, `rt` (the runtime of the host, `vm/wasm/conma.js`), which returns an object whose properties are the functions (`return { f(a, b) { ... } }`). Stage H2 of docs/dev/CONJS-HOST-PLAN.md (in English).
* **Error**: If `text` is not a String, or the host cannot evaluate it, invokes `onError` with an error message string. The native VMs (`vm/python/vproc_step.py` and `vm/`) have no JavaScript: with a String, they invoke `onError` with `"__JS_fn_compile__: JavaScript is not available"`.

### **`__JS_fn_call__ onError module name args ,(status value)`**
* **Description**: Calls the function `name` (a String) of the module of `__JS_fn_compile__` with the values of the LList `args`, copied to the host, and writes back into the VM what the function changed. A Number, a String, a Boolean and null become a number, a string, a boolean and `undefined`; an LList an array; a Dict with String keys a plain object without a prototype, with the same keys in the same order; a Ref an object `rt.VmRef` with the property `value`; any other value (a Closure, a Stream, ...) an object `rt.VmHandle`, which `rt.callVm(handle, ...args)` calls back in the VM while the function runs, in a nested run that must not wait (an `rt.Escape` is thrown if it does). The arguments of a call back, and what it returns, are copied as those of the call: an object the host was given is the same Dict again, what the host changed before is written into the VM first, and what the call back changed is seen by the host after it. The same Dict or Ref reached twice is the same object, so aliases and cycles are kept. When the function ends, the objects of the Dicts and Refs it changed are written back into them, and the plain objects and `VmRef`s it made become new Dicts and Refs. `status` is `"ok"` with the value returned, `"throw"` with what the function threw (`"Name: message"` for an Error), `"escape"` with a message, when the function threw `rt.Escape` (it came to something it cannot do; nothing is written back), or `"yield"` with the LList `(generator request)`, when the function is a generator (`*name(...) { ... }`) that yielded `request`: what it changed so far is written back, and it waits for `__JS_fn_resume__`. Two kinds of values cross by reference instead (stage S0 of docs/dev/CONJS-SHELL-PLAN.md): an object of the host marked with `rt.byRef(o)` (or whose prototype is marked) comes to the VM as a value of type `"HostObject"`, which the VM holds, passes and compares as any value, and which goes back to the host as the same object; when the VM drops its last reference to it, the host forgets it. And `rt.keep(v)` keeps a value of the VM that the function has (an object copied from the VM, or a `VmHandle`) across calls, as an `rt.VmKept`: when it goes back to the VM, in this call or a later one, it is the same value of the VM, not a copy; the VM keeps the value until the host drops the `VmKept`. The JSON that crosses, and how the two sides keep their copies the same, are described in `vm/src/prim/jsfn.rs`.
* **Error**: If `module` is not a Number, `name` is not a String, `args` is not an LList, the module has no such function, or the function returns a value that cannot go to the VM (a function, a Date, ...), invokes `onError` with an error message string. The native VMs have no JavaScript: with correct arguments, they invoke `onError` with `"__JS_fn_call__: JavaScript is not available"`.

### **`__JS_fn_resume__ onError generator how value ,(status value)`**
* **Description**: Goes on with the `generator` (a Number) that a `"yield"` of `__JS_fn_call__` or of this primitive gave. `how` is `"next"`, and the `yield` gives `value`, or `"throw"`, and the `yield` throws `value`. Before it goes on, the Dicts and Refs of the call that the VM changed meanwhile are copied to the host again, so that the generator sees them; the objects it holds stay the same objects. The answer is that of `__JS_fn_call__`: another `"yield"`, or the end of the generator.
* **Error**: If `generator` is not a Number, `how` is neither `"next"` nor `"throw"`, or no generator of that number waits (it has ended, or it was resumed already), invokes `onError` with an error message string. The native VMs have no JavaScript: with correct arguments, they invoke `onError` with `"__JS_fn_resume__: JavaScript is not available"`.

### **`__Module_load__ onError text ,(main)`**
* **Description**: Loads the module `text` (a String, a module as `conma build` writes it of a source without include lines) into the running program, and passes the value of its global `main` (a Closure). The interactive mode of ConJS translates each input into such a module (R1 of docs/dev/CONJS-REPL-PLAN.md).
* **Behavior**: The module is linked to the program of the VProc that applies the primitive: a global that the module defines gets a new global of the program (so `main`, and any other name the module defines, is the module's own, even if the program or a module loaded before defines the same name); a global that it uses without defining (`Undefined`) is the global of that name in the program, or the primitive of that name. The names of the program do not change: a module loaded later does not see the globals an earlier one defined. The functions of the module run in the interpreter (the transpiled VM has no transpiled code for them).
* **Error**: Invokes `onError` with an error message string if `text` is not a String (`"__Module_load__: expected String text, got null"`), is not a module (`"__Module_load__: link: not a module"`), uses a name that is neither a global of the program nor a primitive (`"__Module_load__: no global "Nope" in the program"`), or defines no `main`. The Python VM does not load modules: after checking `text`, it invokes `onError` with `"__Module_load__: not available in this VM"`.

### **`__Feature_available__ name ,(Boolean)`**
* **Description**: True if the feature named `name` (a String) can be used on this VM and its host, false otherwise.
* **Behavior**: True for the features of extended ConMa that work on every VM (`"array"`, `"bitwise32"`, `"boolean"`, `"chan"` and `"control"`: on the Python VM through the replacement definitions of section 16); for `"wasm"` only where `__Wasm_call__` runs WebAssembly (the VM for wasm32, without `--trace`, `CONMA_PROFILE` and `CONMA_NO_WASM`); for the platform feature `"js"` only where the host has JavaScript (the VM for wasm32); for `"test"`, the functions of `__Host_call__` that every VM has, on every VM; for `"time"` (`time.now` and `time.sleep`, below), on every VM but the VM for wasm32 run with a host that does not give it (vm/wasm/conma.js gives it to every host); for `"fetch"` (`http.fetch`, below) only where the host of the VM for wasm32 has `fetch` (Node.js 18 and later, and browsers); for `"server"` (`server.listen` and the others, below) only where the VM for wasm32 runs in Node.js (vm/wasm/vm-node.js); for the platform features that the host of the VM for wasm32 names (`hostFeatures` of vm/wasm/conma.js), such as `"canvas"` and `"input"` (below), and those that a program embedding the native or transpiled VM adds (`Host::feature`; docs/HOST-ja.md); false for any other name. A program asks it before it uses what a platform has, and takes another way where it is not there (docs/dev/PLATFORM-PLAN-ja.md, in Japanese).
* **Error**: If `name` is not a String, the VProc stops with an error, as for the String primitives.

### **`__Host_call__ onError name args ,(result)`**
* **Description**: Calls the function of the host named `name` (a String, such as `"canvas.line_to"`) with the values of `args` (an LList), and returns what it returns.
* **Behavior**: The values that go to the host and come back are Numbers, Strings, Booleans, Dicts whose keys are Strings, and LLists of them; null is the empty LList (Booleans and Dicts since stage P7, docs/dev/PLATFORM-PLAN-ja.md 4.9). A Dict goes with its keys in the order they were put in, and one that comes back is a new Dict. How to add functions of the host on each platform is in docs/HOST-ja.md (in Japanese). The function is called once and returns at once; a call that waits uses `__Host_start__` (below). Every VM has the functions of the platform feature `"test"`, for the tests: `"test.add"` returns the sum of its arguments, Numbers, from the left (0 for none), `"test.echo"` returns its arguments as an LList, and `"test.fail"` always fails with `"test.fail: failed"`. Every VM has `"time.now"` of the platform feature `"time"` (docs/dev/PLATFORM-PLAN-ja.md 4.4, stage P5), the time in milliseconds since 1970-01-01 00:00 UTC (not always an integer). The native and transpiled VMs also call the functions that a program embedding the VM adds (`Host::function` and `Host::waiting` of the library of vm/; vm/examples/host_demo.rs). The VM for wasm32 also calls the functions its host gives (`hostFunctions` of vm/wasm/conma.js; in Node.js, the file named by `CONMA_HOST`, vm/wasm/vm-node.js): they get the values as JavaScript numbers, strings, booleans, plain objects (a Dict) and arrays, and return such a value (`null` and `undefined` are null).
* **Error**: Invokes `onError` with an error message string if `name` is not a String (`"__Host_call__: expected String name, got Number"`), if `args` is not an LList of the values above (`"__Host_call__: expected an LList of Numbers, Strings, Booleans, Dicts and LLists, got Closure"`, or `got Dict with a Number key`, or `got a Dict that contains itself`; a Dict that is in two places but does not contain itself goes as two values), if the host has no function of that name (`"__Host_call__: no host function \"name\""`), if the function waits (`"__Host_call__: demo.delay waits: call it with __Host_start__"` for a function of `Host::waiting`), or if the function fails: with its message (what a function of JavaScript throws), and an error for a result that cannot be passed back (a Date or another object that is not a plain object, a function, a Promise).

### **`__Host_start__ onError name args ,(inputStream)`**
* **Description**: Starts the function of the host named `name` with the values of `args`, as `__Host_call__` does, for a call that waits (docs/dev/PLATFORM-PLAN-ja.md 3.4): returns at once the read end of a pipe, which is at its end (readable, see `__OS_wait_readable__`) when the call has finished. Then `__Host_result__` gives the result.
* **Behavior**: The values are those of `__Host_call__`. The functions of `"test"` finish at once, and so does a function of the host of the VM for wasm32 that returns a value; one that returns a Promise finishes when the Promise settles. A function of `Host::waiting` (native and transpiled VMs) finishes when its `Done` is finished, maybe from another thread: the scheduler finishes the call between two steps. The native, transpiled and Python VMs keep the result in the VM and only close the pipe, so a result may be of any size (before stage P7 it was written to the pipe, at most 8192 bytes); the host of the VM for wasm32 writes it to the pipe, which has no limit there. While a VProc waits for the Stream, the other VProcs run. `"test.later"` (only for `__Host_start__`) waits: its first argument is a count (a Number, 0 or more), and it returns its arguments as an LList. It finishes by a virtual clock that is the same on every VM: the call gets the deadline "clock + count" and, each time no VProc is ready, the call with the earliest deadline (then the first called) finishes and the clock moves to its deadline. So the order in which such calls finish is the same on every VM. `"time.sleep"` ms (only for `__Host_start__`, the platform feature `"time"`) waits ms milliseconds by the real clock, then returns null; the native and Python VMs finish it in the scheduler between two steps (so that the result is written and the pipe closed at once) and sleep in the OS no longer than until then, and the VM for wasm32 asks its host (`setTimeout`). `"http.fetch"` url method headers body (only for `__Host_start__`, the platform feature `"fetch"`, only on the VM for wasm32 whose host has `fetch`) makes an HTTP request: headers is a list of (name value), body a String (`""` for none); it returns a list of the status and the text of the body, and fails if no response comes. Usually a program calls `Host_wait onError name args ,(result)` of include/platform/host.se, which starts the call, waits and takes the result.
* **Error**: Invokes `onError` as `__Host_call__` does for `name` and `args` (`"__Host_start__: ..."`), if the host has no function of that name, or if the count of `"test.later"` or the milliseconds of `"time.sleep"` are not a Number of 0 or more. The failure of the function itself goes to `onError` of `__Host_result__`.

### **`__Host_start_tracked__ onError name args Ref ,(inputStream)`**
* **Description**: `__Host_start__`, and in the same step, puts the Stream in front of the LList in `Ref`, as `__OS_open_tracked__` does, so that a VProc killed while it waits never leaves the pipe open but not recorded: the owner of `Ref` closes it. The result of a call whose Stream was closed is dropped.
* **Error**: As `__Host_start__`, and `"__Host_start_tracked__: expected a Ref of an LList, got Number"` if `Ref` is not a Ref of null or an LList.

### **`__Host_result__ onError inputStream ,(result)`**
* **Description**: The result of the call of `__Host_start__` that gave `inputStream`, which is then closed.
* **Error**: Invokes `onError` with an error message string if `inputStream` is not an open input Stream, if the call has not finished (`"__Host_result__: the call has not finished"`: wait with `__OS_wait_readable__` first), or if the function failed (the message, as for `__Host_call__`).

**The platform feature "canvas".** A page that runs the VM for wasm32 gives the functions of vm/wasm/host/canvas.js to `hostFunctions` (and `"canvas"` to `hostFeatures`); they draw on a canvas of the browser. The functions that return at once (call them with `__Host_call__`; each returns null unless said): `canvas.size` (a list of the width and the height), `canvas.clear` (the whole canvas), `canvas.fill_style` css, `canvas.stroke_style` css, `canvas.line_width` width, `canvas.font` css, `canvas.fill_rect` x y w h, `canvas.stroke_rect` x y w h, `canvas.begin_path`, `canvas.move_to` x y, `canvas.line_to` x y, `canvas.arc` x y r start end, `canvas.close_path`, `canvas.fill`, `canvas.stroke`, `canvas.fill_text` text x y, and `canvas.draw` commands, which draws a list of commands at once (each a list of a name above without `canvas.` and its arguments, such as `("fill_rect" 0 0 10 10)`). The function that waits (call it with `__Host_start__`): `canvas.frame`, the next frame of an animation (`requestAnimationFrame`), whose time in milliseconds it returns. include/platform/canvas.se wraps them as ConMa functions (`Canvas_fill_rect onError x y w h ,()` and so on) with `Canvas_available ,(Boolean)`.

**The platform feature "input".** A page that runs the VM for wasm32 gives the functions of vm/wasm/host/input.js to `hostFunctions` (and `"input"` to `hostFeatures`, docs/dev/PLATFORM-PLAN-ja.md 4.6, stage P5c); they let a program wait for the keys and the clicks of the page. The host keeps the keydown events and the clicks (pointerdown on the canvas) in a queue, in the order they come, also when nobody waits. An event is a list: `("key" name)`, name being `KeyboardEvent.key` (`"ArrowUp"`, `"a"`, `"Escape"`), or `("click" x y)` in the coordinates of the canvas. `"input.next"` ms (only for `__Host_start__`) returns the first event of the queue, waiting for one if it is empty; when ms is 0 or more and no event comes in ms milliseconds, it returns null (a negative ms does not limit the time). Waits are served in the order they began, and one that timed out takes no later event. `"input.poll"` (for `__Host_call__`) returns the first event of the queue, or null when it is empty. ConJS calls them through `nextEvent(ms)` and `pollEvent()` (conjs/README.md).

**The platform feature "server".** vm/wasm/vm-node.js gives every program the functions of vm/wasm/host/server.js (and `"server"` to `hostFeatures`, docs/dev/PLATFORM-PLAN-ja.md 4.10, stage P6b): an HTTP server of Node.js. `"server.listen"` port host (only for `__Host_start__`) starts a server on host (`"127.0.0.1"` when it is empty or not given) and port (an integer from 0 to 65535; 0 lets the OS choose), and returns a Dict `{id, port}` with the port it listens on; a port that cannot be used fails (`"server.listen: EADDRINUSE: address already in use"`). `"server.accept"` id (only for `__Host_start__`) returns the next request as a Dict `{id, method, url, headers, body}`, waiting for one if none has come; requests that come while nobody accepts wait in a queue. headers is the Dict of `req.headers` of Node.js (lowercase names, repeated headers joined, `set-cookie` a list), body the whole body as a String (UTF-8); a body over 1 MB is answered with 413 and never accepted. After the server is closed it returns null. `"server.respond"` requestId status headers body (for `__Host_call__`) answers the request of that id with the status (an integer from 100 to 999), the headers (a Dict) and the body (a String); a request can be answered once (`"server.respond: the request has been answered"`). A header value that is not a String, a Number or a list of them, or that Node.js refuses (a newline in it), fails, and the request stays to be answered again. `"server.close"` id (for `__Host_call__`) stops taking requests, as `server.close()` of Node.js does: requests already accepted can still be answered, requests in the queue are answered with 503, waiting calls of `"server.accept"` return null, and idle keep-alive connections are closed. A server that is not closed keeps Node.js running, so a program that waits only in `"server.accept"` waits until it is closed or gets SIGINT, as a server should; it is not reported as a deadlock. ConJS calls them through `http.listen` (conjs/README.md).

**Platform features.** `__JS_call__`, `__JS_value__`, `__JS_fn_compile__`, `__JS_fn_call__` and `__JS_fn_resume__` make up the platform feature `"js"`, and `__Host_call__`, `__Host_start__`, `__Host_start_tracked__` and `__Host_result__` the platform feature `"host"`: what a platform has, not part of the language, so that it is another axis than core and extended ConMa (section 16). Every VM has their primitives, which go to `onError` where the platform does not have the feature, and the Python VM runs them as they are (`bin/to-core` does not replace them). A module that uses one of them as a global without a definition gets `(Platform "js")` or `(Platform "host")` from the frontend, after its `(Uses ...)` or, without one, after its `(F ...)` (docs/RESOLVER.md). The functions of the host give platform features of their own, such as `"canvas"` above; more are planned in docs/dev/PLATFORM-PLAN-ja.md.
---

## 2. Number Primitives

Primitives for floating-point arithmetic and numeric utilities.

### **`__Number_fromString__ onError String ,(Number)`**
* **Description**: Converts a `String` to a `Number`.
* **Returns**: The resulting `Number` object.
* **Error**: If the `String` is not a valid numeric representation, the interpreter invokes `onError` as the next operator with a single error message string as its argument.

### **`__Number_toString__ Number ,(String)`**
* **Description**: Converts a `Number` to its string representation, as the Python VM writes it: an integer value below 1e21 in magnitude as all its digits, without a decimal point (Python's `str(int(x))`: `85715430223118336` for the Number written `85715430223118340`, which is not JavaScript's shortest `85715430223118340`); any other finite value as Python's `repr` writes it (the shortest digits that read back the same, and of those the nearest, the even one when two are as near; fixed notation for exponents from -4 to 15, otherwise `d.ddde+XX`); and `inf`, `-inf`, `nan`. `-0` is `0` (`__Number_is_negative_zero__` tells it). Until 2026-11-14 the Rust and wasm VMs took the other of two digits halfway apart (`-126.48391723632813` for `-126.48391723632812`, test/step5 case7). SJS writes Numbers as JavaScript does on top of it (sjs/include/sjs_rt.se, `Sjs_num_str`).

### **`__Number_is_zero__ Number ,(Boolean)`** / **`__Number_is_positive__`** / **`__Number_is_negative__`**
* **Description**: Evaluates the sign property of the given `Number` and returns a boolean value. `-0` is zero and neither positive nor negative.

### **`__Number_is_negative_zero__ Number ,(Boolean)`**
* **Description**: Returns true if `Number` is `-0`, and false for any other `Number` (`+0`, NaN, whatever its sign bit, and every nonzero Number). A `Number` is an IEEE 754 double, which can be `-0` (`__Number_fromString__` of `"-0"`, `-1` times `0`, `__Number_sqrt__` of `-0`), but the other primitives treat `-0` as `0` (`__Number_toString__` writes it as `"0"`, `__Number_is_negative__` is false for it, and dividing by it is an error like dividing by `0`); this is the only primitive that tells them apart. It is for languages translated to ConMa that need the sign of zero, such as JavaScript (`1 / -0` is `-Infinity`).
* **Error**: If the operand is not a `Number`, stops the VProc with an error, as `__Number_is_zero__` does.

### **`__Number_add__ aNumber bNumber ,(sumNumber)`** / **`__Number_subtract__ aNumber bNumber ,(differenceNumber)`** / **`__Number_multiply__ aNumber bNumber ,(productNumber)`**
* **Description**: Performs the corresponding arithmetic operation on two `Number` values and returns the resulting `Number`.

### **`__Number_divide__ onError aNumber bNumber ,(quotientNumber)`**
* **Description**: Divides `aNumber` by `bNumber`.
* **Returns**: The resulting `Number`.
* **Error**: If `bNumber` is zero, the interpreter invokes `onError` as the next operator with a single error message string as its argument.

### **`__Number_remainder__ onError aNumber bNumber ,(remainderNumber)`**
* **Description**: The remainder of `aNumber` divided by `bNumber`: `a - b * n` for the integer `n` of `a / b` rounded toward zero, computed exactly (`fmod` of C, `%` of JavaScript; since 2026-11-14, Step 44). The sign of the result is that of `aNumber` (a zero keeps the sign of `aNumber`); an infinite `aNumber` or a NaN gives NaN, and a finite `aNumber` with an infinite `bNumber` gives `aNumber`.
* **Returns**: The resulting `Number`.
* **Error**: If `bNumber` is zero (or `-0`), the interpreter invokes `onError` as the next operator with a single error message string as its argument, as `__Number_divide__` does.
* It belongs to core ConMa: a replacement definition could not be written in ConMa with `a - b * trunc(a / b)`, which is not exact (`5.5 % 1.1`, `1e17 % 3`).

### **`__Number_sqrt__ onError Number ,(rootNumber)`**
* **Description**: Returns the square root of `Number` (the root of `-0` is `-0`, of infinity infinity, of NaN NaN).
* **Error**: If `Number` is negative, the interpreter invokes `onError` as the next operator with a single error message string as its argument.

### **`__Number_floor__ Number ,(intNumber)`**
* **Description**: Returns the greatest integer less than or equal to the given `Number` as an integer-valued `Number`.

---

## 3. LList (Linked List) Primitives

Low-level operations for the fundamental linked list structure.

### **`__LList_cons__ head tail ,(newList)`**
* **Description**: Creates a new list node whose head is `head` and whose tail is `tail`, and returns it as `newList`.
* **Note**: This is the fundamental `cons` operation for constructing a linked list.

### **`__LList_uncons__ onError list ,(head tail)`**
* **Description**: Decomposes `list` into its head element and its tail (the remainder of the list).
* **Returns**: If `list` is not null and is a LList, returns two values: the `head` element and the `tail` (the remaining LList).
* **Error**: If `list` is null or not a `LList`, the interpreter sets the Operator to `onError` with an error message String.

### **`__LList_append__ a b ,(list)`**
* **Description**: Returns a new list of the elements of `a` followed by `b`. The cells of `a` are copied; `b` is not (the result ends with `b` itself). If `a` is null, returns `b`.
* **Usage**: One step instead of one function call for each element of `a` (Step 36). The ConMa version is in `include/data.se`.
* **Error**: If `a` is not a list that ends with null, the VProc stops with an error. `b` may be any value.

### **`__LList_length__ list ,(Number)`**
* **Description**: Returns the number of elements of `list` (0 for null).
* **Error**: If `list` is not a list that ends with null, the VProc stops with an error.

---

## 4. Continuation Chain (CChain) Primitives

Advanced primitives for manipulating the virtual process's control stack.

### `__CChain_get__ ,(CChain)`
Behavior:
Passes the current CChain to the LCont.

### `__CChain_set__ CChain ,()`
Behavior:
Sets the CChain as the current CChain.
It replaces the Virtual Process's existing `CChain` with the `CChain` passed as an argument.

**Operational Note:**
Unlike standard function applications, `__CChain_set__` does not push a new `CFrame` onto the chain.
The provided `LCont` is executed as the immediate successor to the primitive call, effectively resuming execution within the context of the newly set `CChain`.

**Virtual Process State and `__CChain_set__` Behavior**

A **Virtual Process (VProc)** independently maintains two primary control-flow structures: a **Continuation Chain (CChain)**, which represents the persistent sequence of pending computation frames, and a **Local Continuation (LCont)**, which represents the immediate next operation to be executed within the current context.

When the primitive `__CChain_set__ cc ,() ...` is executed, the interpreter performs the following atomic operations:

1. **CChain Replacement**: The current `CChain` of the VProc is entirely replaced by the provided `cc`.
2. **LCont Invocation**: The interpreter then immediately invokes the `LCont` defined at the call site (the closure `,() ...`).

**Operational Distinction:**
Unlike standard function applications, `__CChain_set__` does **not** push the current `LCont` onto the newly set `CChain`. The `LCont` is executed as the direct successor to the primitive call, effectively resuming execution from the "front" of the new execution context defined by `cc`.

### `__CChain_push_CFrame__ CFrame ,()`
Behavior:
Sets the `next CFrame` field of the given `CFrame` to the current top of the CChain, then sets the given `CFrame` as the new top of the CChain.
Invokes the current LCont with no argument

### `__CChain_pop_CFrame__ ,(CFrame)`
Behavior:
Pops a CFrame from the CChain and passes it to the LCont.
If the CChain is empty, passes null to the LCont instead.

### `__CChain_pop_LCont__ ,(LCont)`
Behavior:
pops a parent LCont and passes it to the current LCont.
It is defined as follow:
```
(define __CChain_pop_LCont__ ,()
  __CChain_pop_CFrame__ ,(cf)
  __CChain_pop_CFrame__ ,(cf2)
  __CFrame_get_Closure__ cf ,(lc)
  __CFrame_get_Closure__ cf2 ,(lc2)
  lc lc2)
```

When the expression
```
__CChain_pop_LCont__ ,(lc) ...
```
is executed, the VProc's state is:

- **Operator**: the closure of the function defined as `__CChain_pop_LCont__`
- **OList**: empty
- **LCont**: the closure of `,(lc) ...`

Because `__CChain_pop_LCont__` takes no parameters, the runtime pushes the `LCont` closure `,(lc) ...` onto the CChain as a new CFrame, then begins executing the body of `__CChain_pop_LCont__`. At this point the CChain contains, from top to bottom:

1. the CFrame for `,(lc) ...` — just pushed by this call
2. the CFrame of the caller of `__CChain_pop_LCont__` — already present before the call

The first `__CChain_pop_CFrame__` therefore pops the CFrame for `,(lc) ...`, binding it to `cf`.
The second `__CChain_pop_CFrame__` pops the caller's CFrame, binding it to `cf2`.

`__CFrame_get_Closure__` then extracts the closure from each:

- `lc` receives the closure of `,(lc) ...` — the LCont syntactically written at the call site.
- `lc2` receives the closure of the caller's CFrame — the continuation that was pending before `__CChain_pop_LCont__` was invoked.

Finally, `lc lc2` invokes `lc` with `lc2` as its argument, binding the caller's continuation to the variable `lc` at the call site and proceeding with `...`.

In short, two pops are required because the call to `__CChain_pop_LCont__` itself introduces one CFrame onto the chain, so the LCont written at the call site occupies the top of the chain, and the caller's original continuation sits one level beneath it.

### `__Cont_get__ ,(return)`
Behavior:
Passes `return`, the escape continuation of the function that calls `__Cont_get__`, to the LCont (see "Continuation" in [SPEC.md](SPEC.html)).
Without an LCont, the top CFrame of the CChain is popped and its Closure is the LCont; if the CChain is empty too, the VProc stops with an error.
`return` keeps the CChain as it is after the LCont is taken, whose top CFrame is the LCont of the caller of the function.
Applying `return` to any number of operands, in one step:
1. sets the CChain to the kept one,
2. pops its top CFrame and applies the Closure of the CFrame to all the operands (to none without operands).
If the kept CChain is empty, `return` empties the CChain instead, so the VProc finishes, and the operands are dropped.
The LCont of the application of `return` is never used.
`return` can be applied any number of times, also after the function has returned.

`__type_name__` gives `Closure` for `return`; in traces it is written `(__Cont__ "n")`, where `n` numbers the continuations made so far, as a Ref is written (the kept CChain may contain `return` itself).

**Extended ConMa only (since 2026-11-13):** `__Cont_get__` is a primitive of extended ConMa (the feature `"control"`, section 16). In core ConMa it is the ConMa definition of `include/core/control.se`, with the same behavior, on top of `__CChain_pop_LCont__`, `__CChain_get__` and `__CChain_set__`; a program of extended ConMa that includes `core/control.se` uses that definition instead of the primitive.
A program that includes `control.se` uses that definition instead of the built-in one, because only global variables without a definition are looked up among the primitives (`Undefined` in [RESOLVER.md](RESOLVER.html)).
The two versions differ only in what can be seen of the steps: the ConMa version takes more than 30 steps for `__Cont_get__` and its `return` together, where the primitive takes 2 (one each), and its `return` is a variadic Closure with the CFrames of `control.se` in traces and in the CChain while it runs.

---

## 5. CFrame Primitives

### `__CFrame_new__ FuncExp SInfo ,(CFrame)`
Behavior:
Creates a CFrame and passes it to the LCont.
The CFrame consists of a Closure of `FuncExp`, the SInfo, and a null as the next CFrame.

### `__CFrame_get_Closure__ CFrame ,(Closure)`
Behavior:
Passes the Closure stored in `CFrame` to the LCont.

### `__CFrame_get_SInfo__ CFrame ,(String)`
Behavior:
Passes a string formed by concatenating the strings contained in the SInfo stored in `CFrame`, separated by colons to the LCont.

---

## 6. VProc Primitives

### `__VProc_spawn__ onError entryPoint sourceFileName errorSink argumentSeq inputSeq outputSink ,(VProc)`
Behavior:
Initiates the creation and execution of a new Virtual Process (VProc) through the following sequential phases:

1. **Process Initialization**: A new Virtual Process is allocated with its own CChain and Process Dictionary.
2. **Static Analysis and Loading**: The interpreter loads the program from the file specified by `sourceFileName`, relative to the current directory of the current VProc (see `__OS_chdir__`). The new VProc starts in the same current directory. During this loading phase, the interpreter performs a **global scan** of all `define` statements within the file and any included files.
3. **Environment Binding**: All identifiers identified during the scan are registered in the new program's GVEnv. This ensures that named functions can refer to each other recursively or out of order from the moment execution begins.
4. **Entry Point Execution**: The new VProc applies the global function named by the String `entryPoint` to the following arguments. A program normally uses `"__main__"`, which calls the program's `main` (see "Main" in SPEC.md).
* `errorSink`: For handling standard error output.
* `argumentSeq`: For program startup arguments.
* `inputSeq`: Representing the standard input stream. `__main__` takes a `LazyList` of lines (see "Main" in SPEC.md), but the primitive passes any value.
* `outputSink`: For standard output.

The new VProc is placed at the end of the ready queue, and the `VProc` is passed to the LCont.
The arguments are passed as they are: a closure passed from the parent keeps referring to the parent's program (its GVEnv), and the Refs and other values it refers to are shared.

* **Error**: If `sourceFileName` does not exist, loading it fails (for example, a syntax error), or `entryPoint` is not defined in the program, the interpreter invokes `onError` with an error message String, and no VProc is created. An error that occurs while the new VProc runs does not invoke `onError`.

### `__VProc_start__ Closure ,(VProc)`
Behavior:
Starts a new Virtual Process (VProc) that applies `Closure` to no arguments, and passes the `VProc` to the LCont.
Unlike `__VProc_spawn__`, it loads no file: the closure keeps referring to the program it was made in (its GVEnv), and the local variables, Refs and other values it refers to are shared with the VProc that made it.
The new VProc has its own CChain and Process Dictionary, starts in the current directory of the current VProc (see `__OS_chdir__`), and is placed at the end of the ready queue. It finishes when the closure returns to its empty CChain.
To get a result, the closure puts it into a Ref that the caller reads after `__VProc_wait__`.

* **Usage**: To run part of a program concurrently, for example each element of a shell pipeline, without the cost of loading a program file for each VProc.
* **Error**: Stops the current VProc with an error if `Closure` is not a Closure. An error that occurs while the new VProc runs finishes only the new VProc.

### `__VProc_id__ VProc ,(Number)`
Behavior:
Passes the number of `VProc` to the LCont: 1 for the first VProc, then 2, 3, ... in the order VProcs are made. It is the number that traces and error messages show.

* **Error**: Stops the current VProc with an error if `VProc` is not a VProc.

### `__VProc_kill__ VProc ,()`
Behavior:
Finishes `VProc`, wherever it is: it is removed from the ready queue and stops waiting (for the OS, another VProc, a LazyList or a Ref). If it is the current VProc, it stops after this primitive. A VProc that has already finished is left as it is.
If `VProc` is evaluating a `LazyList` that it claimed with `__LazyList_claim__`, it is not stopped at once: it keeps running until it has evaluated every such LazyList (published its cell, or left the evaluation with a continuation), and stops then (Step 33). So the LazyList stays readable by other VProcs. A VProc waiting inside such an evaluation (for input, for another VProc) therefore stops only after that wait ends.
The VProcs that wait for `VProc` with `__VProc_wait__` wake up when it stops. A `LazyList` made by `__LazyList_hold__` that `VProc` holds is left without a cell, so a VProc that claims it gets `onError` (see `__LazyList_claim__`).
OS processes that `VProc` started keep running; send them a signal with `__OS_kill__`.

* **Error**: Stops the current VProc with an error if `VProc` is not a VProc.

### `__VProc_current__ ,(VProc)`
Behavior:
Passes the current VProc to the LCont.

### `__VProc_suspend__ VProc ,()`
Behavior:
Suspends the `VProc`.
Moves the `VProc` from the ready queue to the blocked queue.
If the `VProc` is the current VProc, it stops after this primitive and, when it is resumed, continues with the LCont.
If the `VProc` is already blocked or has finished, nothing happens.

### `__VProc_resume__ VProc ,()`
Behavior:
Resumes the `VProc`.
Moves the `VProc` from the blocked queue to the end of the ready queue.
If the `VProc` is not blocked (it is ready, running, or has finished), nothing happens.

### `__VProc_wait__ onError VProc ,()`
Behavior:
The current VProc waits until `VProc` has finished, normally or with a runtime error, and then continues with its LCont. While it waits, it is not in the ready queue, and other VProcs keep running.
If `VProc` has already finished, it continues at once. Several VProcs may wait for the same `VProc`.
`__VProc_suspend__` and `__VProc_resume__` do not change a VProc that waits.
A VProc that waits for another VProc can only wake up when that one finishes: if no VProc is ready and none waits for the OS, the VProcs that wait for a VProc count as blocked for the deadlock check (see "Runtime Model" in SPEC.md).
The result of `VProc` is not returned. To get it, pass the child a Sink (for example, as `outputSink` of `__VProc_spawn__`) that puts its values into a Ref, and read the Ref after waiting; an empty Ref then means that the child finished without a result, for example with a runtime error.

* **Error**: If `VProc` is not a VProc, or is the current VProc, the interpreter invokes `onError` with an error message String.

---

## 7. PDict Primitives

### `__PDict_put__ key value ,()`
Behavior:
Associates the `value` with the `key` in the Process Dictionary.
Invokes the current LCont with no argument

### `__PDict_lookup_or__ key onMissing ,(value)`
Behavior:
Retrieves the value associated with `key` in the Process Dictionary.

* If the key exists, the associated value is passed to the current **LCont**.
* If the key does not exist, `onMissing` is invoked with `key` as its argument.

`onMissing` is invoked with the **same continuation** that `__PDict_lookup_or__` would have used for the successful case.
Therefore, if `onMissing` eventually calls that continuation, its return value becomes the result of the lookup.
However, if `onMissing` is itself a continuation (or otherwise does not invoke that continuation), control does not return to the call site.

Example:
```
__PDict_lookup_or__ key (,(key) __CChain_pop_LCont__ __NULL__) ,(value) ...
```
If no value is associated with `key`, the `onMissing` function invokes the same continuation with `__NULL__`, so `value` receives `__NULL__`.

Supplementary explanation:
When `onMissing` — the closure `(,(key) __CChain_pop_LCont__ __NULL__)` — is invoked, its body is:

```
__CChain_pop_LCont__ __NULL__
```

Here `__CChain_pop_LCont__` takes no parameters, so `__NULL__` is a surplus argument. Per the excess-argument rule, the runtime pushes a local continuation `(,(Sink) Sink __NULL__)` onto the CChain before entering the body of `__CChain_pop_LCont__`. At this point the CChain contains, from top to bottom:

1. the CFrame for `(,(Sink) Sink __NULL__)` — pushed due to the surplus argument
2. the CFrame for `,(value) ...` — the LCont of the `__PDict_lookup_or__` call site

`__CChain_pop_LCont__` then executes:

- The first `__CChain_pop_CFrame__` pops the CFrame for `(,(Sink) Sink __NULL__)`, binding its closure to `lc`.
- The second `__CChain_pop_CFrame__` pops the CFrame for `,(value) ...`, binding its closure to `lc2`.
- `lc lc2` invokes `(,(Sink) Sink __NULL__)` with `lc2` as its argument, binding `lc2` — the closure `,(value) ...` — to `Sink`.
- The body then evaluates `Sink __NULL__`, which applies `,(value) ...` to `__NULL__`, binding `__NULL__` to `value`.

The net result is that `value` receives `__NULL__`, exactly as if the lookup had succeeded and returned `__NULL__`.

---

## 8. Ref Primitives

### `__Ref_new__ value ,(Ref)`
Behavior:
Creates a Ref, sets the `value`, and passes it to the LCont.

### `__Ref_get__ Ref ,(value)`
Behavior:
Gets the `value` for the `Ref` and passes it to the LCont.

### `__Ref_set__ Ref value ,()`
Behavior:
Sets the `value` for the `Ref`.
Invokes the current LCont with no argument

### `__Ref_wait_change__ Ref value ,()`
* **Description**: Waits until the value of a `Ref` is another value.
* **Behavior**: If the value of `Ref` is `value` (the same value: for Numbers, an equal Number, with `+0` and `-0` the same and NaN the same as NaN, since Numbers have no identity; for any other value, including Strings, the same object), the current VProc waits (it is not in the ready queue) until another VProc sets another value, and then returns. Otherwise it returns at once. A VProc that reads the value, tests it, and then waits for it to change does not miss a change made in between, because it passes the value it read. A waiting VProc is counted as blocked for deadlock detection.
* **Error**: Stops the VProc with an error if `Ref` is not a `Ref`.

---

## 9. Null Primitives

### `__is_null__ Value ,(Boolean)`
Behavior:
Passes `__TRUE__` to the LCont if the `Value` is null, otherwise passes `__FALSE__`.

### `__NULL__`
A variable defined as null.

---

## 10. MSeq Primitives

### **`__MSeq_is_empty__ onError mseq ,(Boolean)`**

* **Description**: Takes an **mseq** and returns whether it is empty.
* **Returns**: `__TRUE__` if the mseq is an empty MSeq; `__FALSE__` if the mseq is a MSeq and it contains one or more elements.
* **Error**: `onError` is called with an error message String if the mseq is not a MSeq.

### **`__MSeq_uncons__ onError mseq ,(head tail)`**

* **Description**: Decomposes the **mseq** into its first element and the remaining sequence.
* **Returns**: If the mseq is a MSeq and not empty, returns two values: the **head** element and the **tail** (the remaining MSeq).
* **Error**: If the mseq is not a MSeq or is an empty MSeq, the Closure `onError` is invoked as an Operator Application with an error message String.

### **`__MSeq_set_head__ onError mseq value ,()`**

* **Description**: Performs a destructive update on the first position (index 0) of the **mseq**. An empty MSeq has no head, so nothing is created; see Error.
* **Behavior**: If the mseq is a MSeq and not empty, replaces the current **head** element with the provided `value` via an in-place update.
* **Error**: If the mseq is not a MSeq or is an empty MSeq, the Closure `onError` is invoked as an Operator Application with an error message String.
* **Returns**: Nothing (performs a side effect on the MSeq).

### **`__MSeq_append__ onError mseq value ,()`**

* **Description**: Appends a `value` to the end of the **mseq**, increasing the total element count.
* **Behavior**: If the mseq is a MSeq, appends `value` to the end of `mseq`.
* **Error**: If the mseq is not a MSeq, the Closure `onError` is invoked as an Operator Application with an error message String.
* **Returns**: Nothing (performs a side effect on the MSeq).

### **`__MSeq_new__ ,(MSeq)`**

* **Description**: Allocates and initializes a new, **empty MSeq** object.
* **Returns**: The newly created MSeq instance.

---

## 11. Dict Primitives

### **`__Dict_new__ ,(Dict)`**
* **Description**:
  Creates a new, empty Dict.
* **Returns**:
  A Dict containing no entries.

### **`__Dict_put__ Dict key value ,()`**
* **Description**:
  Associates `value` with `key` in the Dict.
* **Behavior**:
  * If `key` is not present, a new entry is created.
  * If `key` is already present, its associated value is **replaced** with `value`.
* **Returns**:
  Nothing (invokes the current LCont with an empty OList).

### **`__Dict_lookup_or__ Dict key onMissing ,(value)`**
* **Description**:
  Retrieves the value associated with `key`.
* **Behavior**:
  * If `key` exists, its associated value is passed to the current LCont.
  * If `key` does not exist, `onMissing` is invoked with `key` as its argument.
* **Continuation Rule**:
  * `onMissing` is invoked with the **same continuation** that would have been used if the lookup had succeeded.
  * If `onMissing` eventually invokes that continuation, its result becomes the result of the lookup.

### **`__Dict_remove__ Dict key ,()`**
* **Description**:
  Removes the entry associated with `key`.
* **Behavior**:
  * If `key` exists, the corresponding entry is removed.
  * If `key` does not exist, the operation has **no effect**.
* **Returns**:
  Nothing (invokes the current LCont with an empty OList).

### **`__Dict_keys__ Dict ,(Seq)`**
* **Description**:
  Produces a Sequence containing all keys in the Dict.
* **Behavior**:
  * The resulting Seq enumerates each key exactly once.
  * The order of keys is **implementation-defined**; a program should not rely on it. (`vm/python/vproc_step.py` uses insertion order; see Step 8 in ROADMAP.md.)
* **Returns**:
  A Seq of keys.

### **`__Dict_copy__ Dict ,(Dict)`**
* **Description**: Returns a new Dict with the same keys and values as `Dict`, in the same order (the keys come from `__Dict_keys__` in that order). The values are not copied. Changing one Dict afterwards does not change the other.
* **Usage**: ConSh copies its context, a Dict of about 35 keys, when it calls a function or enters a loop; with `__Dict_keys__` and a Sink this took about 10 steps for each key (Step 36). The ConMa version is in `include/data.se`.
* **Error**: A non-Dict argument stops the VProc with an error.

---

## 12. String Primitives

Positions and lengths count Unicode code points. An escape sequence such as `\n` is one character. Positions start at 0.
A non-String argument (or, for `__String_substring__`, a non-Number position, and for `__String_fromCode__`, a non-Number) stops the VProc with an error.

### **`__String_length__ String ,(Number)`**
* **Description**: Returns the number of characters in the `String`.

### **`__String_substring__ onError String start end ,(String)`**
* **Description**: Returns the characters of the `String` from position `start` up to, but not including, position `end`.
* **Returns**: A new `String`. If `start` equals `end`, the empty String.
* **Error**: If `start` or `end` is not an integer, or `0 <= start <= end <= length` does not hold, the interpreter invokes `onError` as the next operator with a single error message string as its argument.

### **`__String_find__ onError String pattern start ,(index)`**
* **Description**: Finds the first occurrence of the String `pattern` in `String` at or after position `start`.
* **Returns**: The position (a Number, counted in characters like `__String_substring__`) where `pattern` starts, or null if it does not occur. An empty `pattern` is found at `start`.
* **Usage**: Searching with one primitive instead of comparing one character at a time is much faster on long Strings; the line readers of `include/util.se` use it to find newlines.
* **Error**: If `start` is not an integer, or `0 <= start <= length` does not hold, the interpreter invokes `onError` with an error message string. A non-String `String` or `pattern` stops the VProc with an error.

### **`__String_find_any__ onError String chars start ,(index)`**
* **Description**: Finds the first character of `String` at or after position `start` that is one of the characters of `chars`.
* **Returns**: The position of that character (a Number), or null if there is none (also when `chars` is empty).
* **Usage**: ConSh checks every word for the glob characters `*`, `?` and `[` with one call (Step 36). The ConMa version (`include/data.se`) calls `__String_find__` for each character of `chars`.
* **Error**: As for `__String_find__`: if `start` is not an integer, or `0 <= start <= length` does not hold, invokes `onError` with an error message string; a non-String `String` or `chars` stops the VProc with an error.

### **`__String_strip_suffix__ String suffix ,(String)`**
* **Description**: If `String` ends with `suffix`, returns `String` without it; otherwise (and when `suffix` is empty) returns `String` itself.
* **Usage**: ConSh removes the newline (and a carriage return before it) from each line it reads (Step 36). The ConMa version is in `include/data.se`.
* **Error**: A non-String argument stops the VProc with an error.

### **`__Sexp_read__ onError String ,(value)`**
* **Description**: Reads the `String` as one S-expression and passes the value to the LCont.
* **Returns**: A list becomes an `LList` (the empty list `()` becomes null). A string in double quotes becomes a String; in it, `\n`, `\t` and `\r` stand for a newline, a tab and a carriage return, and `\` before any other character stands for that character (`\"`, `\\`). A symbol that starts with a digit becomes a Number; any other symbol becomes a String. Spaces, tabs and newlines may surround the S-expression and separate its items.
* **Usage**: ConSh reads the syntax tree that `consh_parse --pos` writes, one S-expression per line, with it. Reading the same text in ConMa one character at a time took seconds for a script of a few hundred characters.
* **Behavior**: Lists are read with an explicit stack, so any depth of nesting can be read.
* **Error**: If the String is not one well-formed S-expression, invokes `onError` with `"<message> at column <n>"`, where the message is `unterminated list`, `unterminated string`, `expected a value`, `invalid number` (a symbol that starts with a digit but is not a number) or `unexpected characters after an S-expression`, and `<n>` counts from 1. A non-String argument stops the VProc with an error.

### **`__String_concat__ aString bString ,(String)`**
* **Description**: Returns a new `String` made of `aString` followed by `bString`.

### **`__String_toCode__ onError String ,(Number)`**
* **Description**: Returns the Unicode code point of the one character of `String`.
* **Error**: If `String` does not have exactly one character, the interpreter invokes `onError` with an error message string.

### **`__String_fromCode__ onError Number ,(String)`**
* **Description**: Returns a `String` of one character, whose code point is `Number`. It is the inverse of `__String_toCode__`, and can make characters that a String literal cannot write, such as control characters.
* **Error**: If `Number` is not an integer from 0 to 0x10FFFF (1114111), or is a surrogate code point (0xD800 to 0xDFFF), the interpreter invokes `onError` with an error message string. A non-Number argument stops the VProc with an error.

### **`__String_equal__ aString bString ,(Boolean)`**
* **Description**: Returns `__TRUE__` if the two Strings have the same content, `__FALSE__` otherwise. A String made at run time equals a String literal with the same content.

---

## 13. Type Primitives

### **`__type_name__ Value ,(String)`**
* **Description**: Returns the name of the type of `Value`.
* **Returns**: One of the following Strings:

| Value | Result |
|---|---|
| null (including an empty LList and an empty CChain) | `"null"` |
| a String, a literal or one made at run time | `"String"` |
| a Number | `"Number"` |
| a Closure or a primitive | `"Closure"` |
| a Ref, CFrame, LList, MSeq, Dict, VProc or OSProc | `"Ref"`, `"CFrame"`, `"LList"`, `"MSeq"`, `"Dict"`, `"VProc"`, `"OSProc"` |
| a Stream, for input or output | `"Stream"` |
| a WebAssembly module of `__Wasm_compile__` (extended ConMa, section 16) | `"Wasm"` |
| an object of the host held by reference (`rt.byRef`; `__JS_fn_call__`, the wasm VM only) | `"HostObject"` |

* **Behavior**: A type is tested by comparing the result with `__String_equal__`:
```
__type_name__ value ,(t)
__String_equal__ t "String" ,(isString)
__if_then_else__ isString ...
```
* **Limitations**:
    * A Boolean, a Seq and a Sink are Closures, so they give `"Closure"`.
    * A non-empty CChain is an LList of CFrames, so it gives `"LList"`.
* **Error**: None. Every value has a type, so there is no `onError`.

## 14. LazyList Primitives

A `LazyList` (see "LazyList" in SPEC.md) is a `Ref` whose value is a thunk (a Closure), null (an evaluated empty list), an `LList` cell (head, and a `LazyList` as tail), or the `VProc` that is evaluating the thunk or holds the `LazyList`. These primitives read and set that value, each in one Operator application, so that several VProcs may evaluate the same `LazyList`. The other `LazyList` functions are defined in `include/util.se`.

With the mark, the interpreter keeps the CChain of the VProc at the claim (not a ConMa value). The VProc has **left the evaluation** when that CChain is no longer the bottom of its current CChain: a continuation has taken it out of the thunk. A `LazyList` made by `__LazyList_hold__` is never left.

### **`__LazyList_claim__ onError LazyList ,(thunk cell)`**
* **Description**: Starts the evaluation of a `LazyList`, or gets its cell.
* **Behavior**:
    * If the value is a thunk, sets the current VProc as the value and returns the thunk and null. The caller applies the thunk and sets the cell with `__LazyList_publish__`.
    * If the value is null or an `LList`, returns null and the value.
    * If the value is a VProc that has not finished but has left the evaluation, claims the `LazyList` again as if its value were the thunk: sets the current VProc as the value and returns the thunk and null.
    * If the value is another VProc that has not finished and has not left the evaluation, the current VProc waits (it is not in the ready queue) until the value is no longer such a VProc, and then runs `__LazyList_claim__` again.
* **Error**: The interpreter invokes `onError` with an error message String if `LazyList` is not a `Ref`, or is a `Ref` of another kind of value, if the value is the current VProc and it has not left the evaluation (the `LazyList` depends on itself, or this VProc holds it and has not published it yet), or if the value is a VProc that has finished without setting the cell.

### **`__LazyList_hold__ ,(LazyList)`**
* **Description**: Makes a `LazyList` that has no value yet and is held by the current VProc.
* **Behavior**: Returns a new `LazyList` whose value is the current VProc. Unlike a claimed `LazyList`, it is held wherever the VProc goes, until the VProc sets its cell with `__LazyList_publish__`. Another VProc that claims it waits; if the holding VProc finishes first, it gets `onError`. `__LazyList_pipe__` uses it for the tail that has no value yet.
* **Error**: None.

### **`__LazyList_publish__ LazyList cell ,()`**
* **Description**: Sets the cell of a `LazyList` that the current VProc has claimed or holds.
* **Behavior**: Sets `cell` as the value. The VProcs waiting for the `LazyList` in `__LazyList_claim__` wake up at the next scheduling step.
* **Error**: Stops the VProc with an error if `LazyList` is not a `Ref`, if its value is not the current VProc, or if `cell` is neither null nor an `LList`.

## 15. Control Primitives

`__if_then_else__`, `__if__` and `__unless__` are primitives of extended ConMa (the feature `"control"`, section 16, since 2026-11-13) that do what their ConMa definitions in `include/core/control.se` do (see "Control flow" in SPEC.md), in fewer steps. In core ConMa they are those definitions: `include/core/pure.se` includes `control.se`, and the Python VM has no such primitives.
A program of extended ConMa that includes `core/control.se` uses those definitions instead, because only global variables without a definition are looked up among the primitives (`Undefined` in [RESOLVER.md](RESOLVER.html)).

A **Boolean** here is a Closure that is one of the two Closures `,(t f) __NULL__ t` and `,(t f) __NULL__ f`, whatever its parameters are named: two parameters (left after a partial application), a Body whose Operator is null, whose OList is the first or the second parameter, and without an LCont.
The Booleans returned by the primitives, and `__TRUE__` and `__FALSE__` of `include/core/pure.se`, are of this form. In extended ConMa, the primitives `__TRUE__` and `__FALSE__` of the feature `"boolean"` (section 16) are Booleans too, and a module with that feature gets them from the primitives instead.

### **`__if_then_else__ Boolean then else`**
* **Description**: Applies `then` or `else`, as `Boolean` chooses, with the LCont.
* **Behavior**:
    * If `Boolean` is a Boolean, the chosen clause becomes the Operator, without operands and with the LCont of the application, in one step.
    * Otherwise, as the ConMa definition, `Boolean` is applied to `then` and `else`, and the Closure it passes back is applied: the LCont goes to the CChain (as when a Closure with an LCont is applied), `Boolean` becomes the Operator with the operands `then` and `else`, and the LCont is `,(clause) clause`. This is how a condition written as a function, such as `(,() __is_null__ x)`, is evaluated.
    * Operands after the third are dropped.
* **Error**: Stops the VProc with an error if there are fewer than three operands.

### **`__if__ Boolean then`** / **`__unless__ Boolean else`**
* **Description**: `__if_then_else__ Boolean then __nop__` and `__if_then_else__ Boolean __nop__ else`.
* **Behavior**: As `__if_then_else__`, with the Closure `,()` as the other clause. When that clause is chosen for a Boolean, the primitive returns to the LCont without values in the same step, as `__nop__` does.
* **Error**: Stops the VProc with an error if there are fewer than two operands.

### **`__if_null_then_else__ Value then else`** / **`__unless_null__ Value else`**
* **Description**: `__is_null__ Value ,(b) __if_then_else__ b then else` and `__is_null__ Value ,(b) __unless__ b else`, in one step (since 2026-11-13).
* **Behavior**: As `__if_then_else__` and `__unless__` with a Boolean: the chosen clause becomes the Operator with the LCont; when `__unless_null__` chooses the clause that does nothing, it returns to the LCont without values. Any value may be tested.
* **Error**: Stops the VProc with an error with too few operands.

### **`__Number_if_zero_then_else__ Number then else`** / **`__Number_unless_zero__ Number else`**
* **Description**: `__Number_is_zero__ Number ,(b) __if_then_else__ b then else` and `__Number_is_zero__ Number ,(b) __unless__ b else`, in one step (since 2026-11-13). `-0` is zero; NaN and infinities are not.
* **Error**: Stops the VProc with an error, under the name of the primitive (`__Number_if_zero_then_else__: expected Number, got String`), if `Number` is not a Number, or with too few operands.

### **`__Number_if_greater__ a b then`** / **`__Number_if_greater_then_else__ a b then else`**
* **Description**: `then` if `a > b`, the clause that does nothing or `else` otherwise: `__Number_subtract__ a b ,(d) __Number_is_positive__ d ,(g) __if__ g then` (or `__if_then_else__ g then else`) in one step (since 2026-11-13). The two agree on every pair of Numbers: a NaN is greater and less than nothing, `0` and `-0` are equal, and two infinities of the same sign are equal (their difference is NaN).
* **Error**: Stops the VProc with an error, under the name of the primitive, if `a` or `b` is not a Number, or with too few operands.

These six are primitives of the feature `"control"` too (section 16); their replacement definitions, in `include/core/control.se`, are the Bodies written above, so that they differ from the primitives in the steps, and in the name and step of the error for a value that is not a Number (that of the primitive that tests it). With clauses written as functions in place, the Rust VM chooses the clause when it loads the Body, as for `__if_then_else__` (vm/README.md, "Speed"). test/fast10 runs both versions with Null, 0, -0, NaN, infinities, pairs whose difference overflows and values that are not Numbers, and checks that the Rust and wasm VMs take as many steps choosing in place as one step at a time (`--trace`).

**Steps:** with a Boolean, choosing takes one step besides the clause, where the ConMa definitions take 7 (`__if_then_else__`) or 9 (`__if__`, `__unless__`); when `__if__` or `__unless__` chooses the clause that does nothing, that one step is all. A condition written as a function still has to be applied, so it saves only 1 step (`__if_then_else__`) or 3 (`__if__`, `__unless__`): to choose in one step, compute the Boolean first (`__is_null__ x ,(b) __if__ b ...`). The two versions differ only in the steps and in what traces show; with too few operands, the ConMa definitions are partially applied instead of stopping with an error, and surplus operands, which the primitives drop, are applied to what the definitions return (an `__if__` written with two clauses, which the primitive ran as if the second were not there, fails with the definition: `sjs/include/sjs_gen.se` had one, found when core ConMa got the definitions).

---

## 16. Primitives of Extended ConMa

These primitives are not part of core ConMa, the language defined above and in docs/SPEC.md. They belong to **extended ConMa**: a module that uses one of them as a global without a definition is marked by the frontend with `(Uses "feature")` after its `(F ...)`. The VMs of extended ConMa (Rust, wasm, transpiled) run the primitives; the VM of core ConMa (Python) refuses such a module, and `bin/to-core` translates it into core ConMa by putting in the replacement definitions of the feature, functions of core ConMa with the same names and meaning (`bin/vm` does this for the Python VM). A global that a module defines is used before a primitive of the same name on every VM.

This section is the whole specification of these primitives. The plans named at the end of each feature tell why and how they were made, for the developers (in Japanese): extended ConMa as a whole is docs/dev/FAST-PLAN-ja.md.

### Feature `"array"`: arrays

An array is a sequence of values read and written by index, from 0 to its length minus 1, which can be changed: every place that holds the same array sees a change. An index is a Number that is an integer from 0 to the length minus 1 (`-0` is 0). `__Array_get__` and `__Array_set__` apply `onError` with `"<name>: index is not a Number"`, `"<name>: index is not an integer"` (also for an infinity or NaN) or `"<name>: index out of range"` otherwise; `__Array_pop__` applies it with `"__Array_pop__: empty Array"` for an array of length 0; and the three of them apply it with `"<name>: not an Array"` for a value that is not an array. `onError` is applied with the LCont of the primitive, as for the other primitives. `__Array_length__` and `__Array_push__` stop the VProc when given a value that is not an array. None of them waits or switches VProcs.

**The type differs between the VMs.** On the VMs of extended ConMa (Rust, wasm, transpiled), an array is a value of its own: `__type_name__` gives `"Array"`, the Dict primitives fail on it, and as a key of a Dict it is compared by identity. The replacement definitions keep an array in a Dict (the values under the Number keys 0 to n-1, the length under the String key `"length"`), so that on the Python VM `__type_name__` gives `"Dict"` and the Dict primitives work on it. A program uses arrays only through these primitives (and as values, keys and operands of `__type_name__`, `__is_null__` and the like, without depending on the type name); anything else gives results that depend on the VM. The errors of `__Array_length__` and `__Array_push__` given a value that is not an array also differ (in the replacement definitions, the error of the Dict primitive inside them, or a message and exit). Replacement definitions: `include/core/array.se`. Background: docs/dev/ARRAY-PLAN-ja.md.

### **`__Array_new__ ,(array)`**
* **Description**: Makes an array of length 0.

### **`__Array_length__ array ,(n)`**
* **Description**: The length of the array, a Number.

### **`__Array_get__ onError array i ,(value)`**
* **Description**: The value at index `i`.

### **`__Array_set__ onError array i value ,()`**
* **Description**: Replaces the value at index `i` with `value`. The length does not change: to add a value, use `__Array_push__`.

### **`__Array_push__ array value ,()`**
* **Description**: Adds `value` at the end, at index n for an array of length n.

### **`__Array_pop__ onError array ,(value)`**
* **Description**: Takes the last value away and returns it.

### Feature `"bitwise32"`: bitwise operations

The 32-bit bitwise operations of JavaScript. Each operand is made a 32-bit integer with ToInt32: NaN and infinities become 0, other Numbers are truncated toward 0 and taken modulo 2^32, and the result is read as a signed integer. The results are signed 32-bit integers (`__Number_ushr32__` unsigned). A shift count is the low 5 bits of the ToUint32 of the right operand. There are no errors besides operands that are not Numbers, which stop the VProc. Replacement definitions: `include/core/bitwise32.se`. Background: docs/dev/BITWISE-PLAN-ja.md.

### **`__Number_and32__ a b ,(Number)`** / **`__Number_or32__`** / **`__Number_xor32__`**
* **Description**: `a & b`, `a | b`, `a ^ b` of JavaScript.

### **`__Number_not32__ a ,(Number)`**
* **Description**: `~a` of JavaScript.

### **`__Number_shl32__ a n ,(Number)`** / **`__Number_shr32__`** / **`__Number_ushr32__`**
* **Description**: `a << n`, `a >> n` (sign-propagating) and `a >>> n` (zero-fill, an unsigned result) of JavaScript.

### Feature `"boolean"`: the Booleans as primitives

In core ConMa, `__TRUE__` and `__FALSE__` are the Closures `,(then else) __NULL__ then` and `,(then else) __NULL__ else`, defined in `include/core/pure.se`. A module of extended ConMa is made with `include/ext` before `include/` (`conma build`, `bin/update-frontend`, `bench/module.sh`, ConSh), where `include/ext/pure.se` does not define them, so they are globals without a definition, and the frontend writes `(Uses "boolean")`. Modules of core ConMa are made with `include/core` before `include/` (test/resolver.sh, the Python VM). Replacement definitions: `include/core/pure.se`.

In a module with this feature, the Booleans the primitives return (`__is_null__`, the Number predicates, `__String_equal__` and the others) are these primitives too, not the Closures. `__type_name__` gives `"Closure"` for both, and `__if_then_else__`, `__if__` and `__unless__` take both. Background: 4.6 of docs/dev/FAST-PLAN-ja.md.

### Feature `"control"`: the control functions as primitives

`__if_then_else__`, `__if__`, `__unless__` (section 15), `__Cont_get__` (section 4), and the six conditionals that test a value themselves, `__if_null_then_else__`, `__unless_null__`, `__Number_if_zero_then_else__`, `__Number_unless_zero__`, `__Number_if_greater__` and `__Number_if_greater_then_else__` (section 15; since 2026-11-14 in the feature, which the frontends write for them too). In core ConMa they are the ConMa definitions of `include/core/control.se`, which `include/core/pure.se` includes; `include/ext/pure.se` does not, so a module of extended ConMa uses them without a definition, and the frontend writes `(Uses "control")`. Replacement definitions: `include/core/control.se`. Background: 4.6 of docs/dev/FAST-PLAN-ja.md.

### **`__TRUE__ then else ,(then)`** / **`__FALSE__ then else ,(else)`**
* **Description**: Passes `then` (`__TRUE__`) or `else` (`__FALSE__`) to the LCont, without applying it, in one step (the Closure takes two).
* **Error**: Stops the VProc with `__TRUE__: missing argument(s)` with fewer than two operands, where the Closure would be applied partially. Operands after the second are dropped, as by other primitives.

### Feature `"chan"`: channels

A channel is written by several VProcs and read by one reader, which takes the items as they arrive. Each writer has a chain of its own, written by one VProc only (a `Sink` of `__LazyList_pipe__` can only be used by the VProc that made it). The items of a chain are taken in the order they were written; between chains, the reader takes from the first chain that has an item and moves that chain to the end (unless it is the only one left), and looks for chains added since only when the chains it knows have no item and after every 16 items it takes. The reader learns that the channel has ended (every chain closed) only after looking for new chains: a chain is added by a VProc that already has a writer of the channel, or by the VProc that made it before reading starts, so no chain is added once every chain is closed.

The channel, its writers and its reader are Dicts whose entries are Refs, numbers and the other values described in `include/core/chan.se`; the primitives read and write the same Dicts and Refs as those definitions, so `__type_name__` gives `"Dict"` for them on every VM. A program uses them only through these primitives. A primitive that waits makes the VProc wait as `__Ref_wait_change__` does (it is not in the ready queue, and counts as blocked for deadlock detection) and is applied again when the VProc wakes up. A value that is not a channel, a writer or a reader (as made by these primitives) stops the VProc with an error (in the replacement definitions, the error of the primitive that fails inside them, or a message and exit). ConSh uses them for pipes and `$( )` between functions. Replacement definitions: `include/core/chan.se`. Background: docs/dev/CHAN-PLAN-ja.md.

### **`__Chan_new__ cap state ,(chan)`**
* **Description**: Makes a channel. `cap` is the number of items a writer may write that the reader has not taken yet; a writer with `cap` items not taken waits. `state` is null or a Ref: while a writer of the channel waits for room, the Ref is set to `"blocked"`, and when it wakes up, to `"running"` (ConSh waits on it at the end of a statement).

### **`__Chan_writer__ chan ,(writer)`**
* **Description**: Adds a chain to the channel and returns its writer. Only one VProc uses a writer, and it closes it with `__Chan_close__` when it has written everything.

### **`__Chan_of__ writer ,(chan)`**
* **Description**: The channel of a writer (to make another writer of the same channel for another VProc).

### **`__Chan_put__ onCancelled writer item ,()`**
* **Description**: Writes `item` to the chain of `writer`. If `cap` items of the chain have not been taken, waits until the reader takes one. If the reader has cancelled the channel (`__Chan_cancel__`), does not write, and applies `onCancelled` to no operands with the LCont of `__Chan_put__` (as a write to a closed pipe gets SIGPIPE); if `onCancelled` returns, it returns no values.

### **`__Chan_close__ writer ,()`**
* **Description**: Closes the chain of `writer`: after its items, the reader finds its end. Closing a closed writer does nothing.

### **`__Chan_cancel__ chan ,()`**
* **Description**: Tells the writers that the reader will not take more items: a later `__Chan_put__` applies its `onCancelled`, and the writers waiting for room wake up and do so.

### **`__Chan_reader__ chan ,(reader)`**
* **Description**: Makes the reader of the channel. A channel has one reader, and two VProcs do not use it at the same time (ConSh takes the items in the cells of a LazyList, evaluated one by one).

### **`__Chan_take__ reader ,(item found)`**
* **Description**: Takes the next item, by the order above, and returns it with `__TRUE__`. If no chain has an item, waits until one is written or every chain is closed. When every chain is closed (and has no item left), returns null and `__FALSE__`, again each time it is applied.

### Feature `"wasm"`: functions on numbers in WebAssembly

A program can write functions on numbers in a subset of the WebAssembly text format (WAT), as a kind of inline assembler, and call them. Only the VM for wasm32 (`vm/wasm`) runs them, with the WebAssembly of its host (Node.js, JavaScriptCore or a browser); the native VMs (Rust, transpiled) assemble the text and then apply `onError` with `"__Wasm_compile__: WebAssembly is not available"`, or with the error of the assembler. The replacement definitions (`include/core/wasm.se`) apply `onError` with the same message without assembling. The VM for wasm32 does the same with `--trace` or `CONMA_PROFILE`, whose steps are those of ConMa, and when the environment variable `CONMA_NO_WASM` is not empty. Background: docs/consh/dev/SJS-WASM-PLAN-ja.md, and docs/consh/dev/SJS-WASM-ARRAY-PLAN-ja.md for the memory and `__Dict_numbers__`.

**The subset of WAT** (`vm/src/prim/wasm_asm.rs`):

* One `(module ...)` of `(func ...)` and at most one `(memory $m? min max?)` (numbers of pages, of 64 KiB): no `import`, `table`, `global`, `start`, `data` or `elem`, and no import or export of the memory. The memory is the module's own, exported as `__memory`; the host fills it with zeros before each call (and then, for `__Wasm_call_memory__`, with the given words), so a function cannot reach anything but its arguments (and those words), an exported function gives the same result for the same arguments, and a call can be made again from the start. The size of the memory is not kept either: each call starts with the size of the module or what the words of `__Wasm_call_memory__` need, whichever is larger, whatever earlier calls grew it to (`memory.grow`, or more words; the host makes the instance again with a new memory when it is larger, since 2026-11-14), so that `memory.size` and `memory.grow` give the same results in a call made again after running out of fuel.
* `(func $name? (export "name")* (param $x? f64 ...)* (result f64) (local $y? type ...)* instruction*)`, the parts in this order: the parameters are `f64`, the result is exactly one `f64`, the locals are `f64`, `i32` or `i64`. The export names `__fuel` and `__memory` are reserved.
* The instructions on `f64`, `i32` and `i64`, and on the memory `f64.load` and `f64.store` (with `offset=` and `align=` of 1, 2, 4 or 8 bytes, 8 by default), `memory.size` and `memory.grow`: `local.get`, `local.set`, `local.tee`, the constants, arithmetic, comparisons, bitwise operations, conversions (also `trunc_sat`), `select`, `drop`, `nop`, `block`, `loop`, `if`/`else`, `br`, `br_if`, `call`, `return` and `unreachable`, written flat (`block $l ... end`) or folded (`(f64.add (local.get 0) (f64.const 1))`). Locals, labels and functions are named (`$x`) or numbered. Constants are decimal (also `inf` and `nan` for `f64.const`) or hexadecimal integers. Comments `;; ...` and `(; ... ;)` are allowed.
* A ConMa String cannot hold a newline, so a module is written on one line, with `\n`, or put together with `__String_concat__`.
* The assembler adds the **fuel**, an `i64` global that is taken by one at the start of each loop and of each function in a cycle of the call graph (a function calling itself, or calling back through others; the subset has no `call_indirect`, so a function in no cycle ends without its own fuel); when it is 0, the function stops (status `"fuel"`). So a loop or a recursion that does not end comes back to the VM.
* The types of the instructions are checked by the host when it compiles the module; its message is passed to `onError` (for example `CompileError: WebAssembly.Module(): ...` on Node.js).

### **`__Wasm_compile__ onError wat ,(module)`**
* **Description**: Makes the module of the String `wat`.
* **Returns**: The module, of type `"Wasm"`. The host forgets it when the last reference to it is dropped.
* **Error**: Applies `onError` with a message if `wat` is not a String, is not in the subset (`"__Wasm_compile__: line L col C: ..."`), does not pass the checks of the host, or WebAssembly is not available.

### **`__Wasm_call__ onError module name args fuel ,(status value)`**
* **Description**: Calls the function exported as the String `name` of `module` with the Numbers of the LList `args` (as many as its parameters), giving it `fuel` (an integer from 1 to 2^53).
* **Returns**: `"ok"` and the result (a Number), `"fuel"` and null if the fuel ran out before the function returned, or `"trap"` and the message of the host (a String; for example `RuntimeError: unreachable` or `RuntimeError: divide by zero` on Node.js). On `"fuel"`, the VM ends the time slice, so that the host gets its events (such as Ctrl-C) and other VProcs run before the program calls again, for example with twice the fuel. A call with `"fuel"` has no effect, as the function depends on its arguments only.
* **Error**: Applies `onError` with a message if `module` is not a module, `name` is not a String or not an exported function, `args` is not an LList of Numbers or has another length, or `fuel` is not an integer from 1 to 2^53.

### **`__Wasm_call_memory__ onError module name args memory fuel ,(status value memory)`**
* **Description**: As `__Wasm_call__`, for a module with a memory: before the call, the memory is filled with zeros and then with the Numbers of the LList `memory` as f64 words from address 0 (the host grows the memory if they do not fit).
* **Returns**: `status` and `value` as `__Wasm_call__`, and, when `status` is `"ok"`, the same number of f64 words of the memory after the call as an LList of Numbers (null for `"fuel"` and `"trap"`, after which the words are thrown away).
* **Error**: As `__Wasm_call__`, and if the module has no memory, `memory` is not an LList of Numbers, or it has more words than the memory can hold at its max (8192 words a page; 65536 pages without a max): onError, not `"trap"` (since 2026-11-14).

### **`__Dict_numbers__ onError dict n words ,(words)`** / **`__Dict_put_numbers__ dict n words ,(rest)`**
* **Description**: For copying the arrays of SJS into the memory of a module, in the feature `"wasm"` though they do not use WebAssembly. `__Dict_numbers__` puts the values of the keys `"0"`, `"1"`, ... `"n-1"` (Strings) of the Dict `dict`, one by one, in front of the LList `words`, so that the value of `"n-1"` comes first, and returns the new LList. `__Dict_put_numbers__` puts the first `n` Numbers of the LList `words` under the keys `"0"` to `"n-1"` of `dict` and returns the rest of `words`. `n` is an integer from 0 to 2^32. The replacement definitions in `include/core/wasm.se` do the same in ConMa, so all the VMs give the same results.
* **Error**: `__Dict_numbers__` applies `onError` with a message if a key is missing or its value is not a Number. Either stops the VProc if `dict` is not a Dict, `n` is not such an integer, or (`__Dict_put_numbers__`) `words` has fewer than `n` Numbers.

