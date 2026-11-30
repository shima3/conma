#!/usr/bin/env python3
"""vproc_step.py — Execute one Operator Application of a ConMa VProc."""

import sys, re, math, os, codecs, subprocess, pathlib, select, stat, errno, signal, json, time
from collections import deque
import types

class VProcError(Exception): pass

def sinfo_to_str(sinfo):
    """Format SInfo as 'filename:line:column' (as much of it as there is)."""
    if not sinfo:
        return None
    parts = [unquote(s) for s in sinfo if isinstance(s, str)]
    return ":".join(parts[:3]) if parts else None

def format_error(msg, sinfo):
    """Prefix msg with source location from sinfo if available."""
    loc = sinfo_to_str(sinfo)
    return f"{loc}: {msg}" if loc else msg


# ── S-expression ──────────────────────────────────────────────────────────────

def tokenize(text):
    return re.findall(r'"(?:[^"\\]|\\.)*"|\(|\)|[^\s()]+', text)

def parse_tokens(tokens):
    """Parse one S-expression from the front of tokens and remove its tokens."""
    rest = tokens[::-1]
    sexp = _parse_reversed(rest)
    tokens[:] = rest[::-1]
    return sexp

def _parse_reversed(rest):
    # rest holds the tokens in reverse order, so the next token is rest[-1].
    # list.pop() from the end takes constant time; pop(0) from the front takes
    # time in proportion to the length, which made reading a large module slow.
    if not rest: raise VProcError("EOF")
    tok = rest.pop()
    if tok == '(':
        lst = []
        while True:
            if not rest: raise VProcError("EOF")
            if rest[-1] == ')': break
            lst.append(_parse_reversed(rest))
        rest.pop(); return lst
    if tok == ')': raise VProcError("unexpected )")
    return tok

def parse_sexp(text):
    rest = tokenize(text)
    rest.reverse()
    return _parse_reversed(rest)

def _inline_len(x, limit):
    # Length of x printed on one line, stopping early once it exceeds limit
    # (so checking whether a deep tree fits costs O(limit), not O(tree size)).
    if not isinstance(x, list): return len(str(x))
    if not x: return 2
    n = 1
    for i in x:
        n += _inline_len(i, limit - n) + 1
        if n > limit: return n
    return n

def sexp_to_str(x, indent=0):
    if not isinstance(x, list): return str(x)
    if not x: return "()"
    if _inline_len(x, 80) <= 80:
        return "(" + " ".join(sexp_to_str(i) for i in x) + ")"
    pad = "  " * (indent + 1)
    inner = ("\n" + pad).join(sexp_to_str(i, indent + 1) for i in x)
    return "(" + inner + ")"

# ── Values ────────────────────────────────────────────────────────────────────

class _Null:
    def __repr__(self): return "null"
NULL = _Null()

def unquote(s):
    if isinstance(s, str) and len(s) >= 2 and s[0] == s[-1] == '"': return s[1:-1]
    return s

def quoted(s):
    if isinstance(s, str) and not (s.startswith('"') and s.endswith('"')): return f'"{s}"'
    return s

_STRING_ESCAPES = {'"': '\\"', '\\': '\\\\', '\n': '\\n', '\t': '\\t', '\r': '\\r'}

def string_value(text):
    """Make a String value from Python text produced at run time.
    Strings are kept in source form (quoted, escaped) like String literals,
    so the text is escaped as SPEC.md defines and always quoted."""
    return '"' + ''.join(_STRING_ESCAPES.get(ch, ch) for ch in text) + '"'

class Closure:
    def __init__(self, params, body, lvenv, gvenv=None, variadic=False):
        # lvenv is not copied: an LVEnv list is never changed in place.
        self.params, self.body, self.lvenv = list(params), body, lvenv
        # GVEnv of the module the closure was defined in. Global variables in
        # the body are looked up here, not in the GVEnv of the running VProc.
        self.gvenv = gvenv
        # A variadic closure (Head "Rest") has one parameter, bound to a Seq
        # of all the operands of an application.
        self.variadic = variadic
    def __repr__(self): return f"Closure(params={self.params})"

class SeqClosure:
    def __init__(self, olist, sinfo, lvenv):
        self.params, self.olist, self.sinfo, self.lvenv = ["__Sink__"], list(olist), sinfo, lvenv
    def __repr__(self): return f"SeqClosure({self.olist})"

class CFrame:
    def __init__(self, closure, sinfo): self.closure, self.sinfo = closure, sinfo
class Stream:
    """Wraps a raw OS file descriptor as a ConMa value."""
    _count = 0
    def __init__(self, fd, mode):
        Stream._count += 1
        self.serial = Stream._count     # identifies the Stream in traces
        self.fd   = fd                  # raw file descriptor
        self.mode = mode                # "r" or "w"
        self.closed = False
        self.std    = False             # one of the interpreter's own fds 0, 1, 2
        # Decodes UTF-8 across reads; a character may be split between reads.
        self.decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    def close(self):
        # Mark closed first: the fd number may be reused by a later pipe.
        if not self.closed:
            self.closed = True
            # fds 0, 1, 2 stay open: the interpreter itself still prints to them.
            if not self.std: os.close(self.fd)
    def kind(self):
        return "input Stream" if self.mode == "r" else "output Stream"
    def value_to_sexp(self):
        return ["__OSStream__", f'"{self.mode}:{self.serial}"']
    def __repr__(self):
        return f"Stream({self.mode}, fd={self.fd})"
class Number:
    """An immutable floating-point number as a ConMa value. It has no
    identity: two Numbers are the same value when they are equal (same_value)."""
    def __init__(self, value):
        self.value = float(value)
    def value_to_sexp(self):
        return ["__Number__", number_to_str(self.value)]
    def __repr__(self):
        return f"Number({self.value!r})"
def same_value(a, b):
    """Whether a and b are the same value (__Ref_wait_change__): Numbers when
    they are equal, +0 and -0 being the same and NaN the same as NaN; any other
    value only itself."""
    if isinstance(a, Number) and isinstance(b, Number):
        return a.value == b.value or (a.value != a.value and b.value != b.value)
    return a is b

class Ref:
    """A mutable cell holding a single ConMa value."""
    _count = 0
    def __init__(self, value):
        Ref._count += 1
        self.serial = Ref._count   # identifies the Ref in traces
        self.value  = value
    def value_to_sexp(self):
        # The content is not shown: a Ref may contain itself.
        return ["__Ref__", quoted(str(self.serial))]
    def __repr__(self):
        return f"Ref({self.serial})"

class MSeq:
    """A mutable sequence of ConMa values."""
    _count = 0
    def __init__(self, items=()):
        MSeq._count += 1
        self.serial = MSeq._count   # identifies the MSeq in traces
        self.items  = list(items)
    def value_to_sexp(self):
        # The content is not shown: an MSeq may contain itself.
        return ["__MSeq__", quoted(str(self.serial))]
    def __repr__(self):
        return f"MSeq({self.serial})"

class Dict:
    """A mutable mapping from keys to ConMa values, in insertion order.
    Keys are compared with values_equal."""
    _count = 0
    def __init__(self):
        Dict._count += 1
        self.serial  = Dict._count  # identifies the Dict in traces
        self.entries = []           # list of (key, value)
        # Position in entries of each key that has an index key (dict_key):
        # finding a key does not compare it with every key. Keys without an
        # index key (NaN) are found by comparing with values_equal.
        self.index   = {}
    def find(self, key):
        """Return the index of key, or -1."""
        k = dict_key(key)
        if k is not None:
            return self.index.get(k, -1)
        for i, (k, _) in enumerate(self.entries):
            if values_equal(k, key): return i
        return -1
    def append(self, key, value):
        """Add an entry for a key that is not in the Dict."""
        k = dict_key(key)
        if k is not None: self.index[k] = len(self.entries)
        self.entries.append((key, value))
    def remove(self, i):
        del self.entries[i]
        self.reindex()
    def reindex(self):
        """Rebuild the index after entries changed other than by append."""
        self.index = {}
        for i, (key, _) in enumerate(self.entries):
            k = dict_key(key)
            if k is not None: self.index[k] = i
    def value_to_sexp(self):
        # The content is not shown: a Dict may contain itself.
        return ["__Dict__", quoted(str(self.serial))]
    def __repr__(self):
        return f"Dict({self.serial})"

class OSProc:
    """An OS process started by __OS_spawn__."""
    _count = 0
    def __init__(self, popen):
        OSProc._count += 1
        self.serial = OSProc._count     # identifies the OSProc in traces (not the PID)
        self.popen  = popen             # subprocess.Popen
    def value_to_sexp(self):
        return ["__OSProc__", quoted(str(self.serial))]
    def __repr__(self):
        return f"OSProc({self.serial})"

class LList:
    """A cons cell representing a node in a linked list (also used for CChain)."""
    def __init__(self, head, tail):
        self.head = head  # any ConMa value (CFrame when used as CChain)
        self.tail = tail  # LList or NULL
    def value_to_sexp(self):
        return ["__LList__", value_to_sexp(self.head), value_to_sexp(self.tail)]
    def __repr__(self):
        return f"LList({self.head!r}, {self.tail!r})"




def is_null_value(v):
    return v is NULL or (isinstance(v, list) and v and v[0] == "Null")

def is_prim_func(v):
    return isinstance(v, list) and v[0] == "PrimFunc"

def number_to_str(x):
    """Format a float: integer values without a decimal point (below 1e21),
    other finite values by shortest repr, and inf, -inf, nan as such."""
    if math.isnan(x): return "nan"
    if math.isinf(x): return "inf" if x > 0 else "-inf"
    if x == int(x) and abs(x) < 1e21: return str(int(x))
    return repr(x)

def value_type_name(v):
    """Return the ConMa type name of a value, for error messages."""
    if is_null_value(v): return "null"
    if isinstance(v, (Closure, SeqClosure)) or is_prim_func(v) or callable(v): return "Closure"
    if isinstance(v, CFrame): return "CFrame"
    if isinstance(v, Stream): return v.kind()
    if isinstance(v, list) and v: return v[0]  # AST value node, e.g. "String"
    if isinstance(v, str): return "String"
    return type(v).__name__

# Type names returned by __type_name__, besides "null", "String" and "Closure"
_TYPE_NAMES = ((Number, "Number"), (Ref, "Ref"), (CFrame, "CFrame"), (LList, "LList"),
               (MSeq, "MSeq"), (Dict, "Dict"), (OSProc, "OSProc"), (Stream, "Stream"))

def type_name(v):
    """Return the type name that __type_name__ gives for a value. Unlike
    value_type_name, the names are a fixed list (see PRIMITIVES.md)."""
    if v is None or is_null_value(v): return "null"
    if isinstance(v, str) or (isinstance(v, list) and v and v[0] == "String"): return "String"
    if isinstance(v, (Closure, SeqClosure)) or is_prim_func(v) or callable(v): return "Closure"
    if isinstance(v, VProc): return "VProc"
    for cls, name in _TYPE_NAMES:
        if isinstance(v, cls): return name
    raise VProcError(f"__type_name__: unknown value: {v!r}")

# ── Module ────────────────────────────────────────────────────────────────────

# The params, Body and variadic flag of each Function AST, like _BODY_CACHE
_FUNCTION_CACHE = {}

def closure_from_function(func_ast, lvenv, gvenv):
    entry = _FUNCTION_CACHE.get(id(func_ast))
    if entry is None or entry[0] is not func_ast:
        head_node = body_node = None
        for child in func_ast[2:]:
            if isinstance(child, list):
                if child[0] == "Head": head_node = child
                elif child[0] == "Body": body_node = child
        params = [unquote(c[2]) for c in (head_node[2:] if head_node else [])
                  if isinstance(c, list) and c[0] == "Variable"]
        entry = (func_ast, params, body_node, is_variadic_head(head_node))
        _FUNCTION_CACHE[id(func_ast)] = entry
    _, params, body_node, variadic = entry
    return Closure(params, body_node, lvenv, gvenv, variadic)

def is_variadic_head(head_node):
    """True for the Head of a variadic Function: (Head pos Rest (Variable ...))."""
    return isinstance(head_node, list) and "Rest" in head_node[2:]

def check_core(module_sexp):
    """Raise LoadError if the module uses a feature of extended ConMa (a String of a
    (Uses ...) item, docs/dev/FAST-PLAN-ja.md 3.4): this VM runs core ConMa only.
    The message is that of the Rust VM (check_features of vm/src/module.rs)."""
    for item in module_sexp[2:]:
        if isinstance(item, list) and item and item[0] == "Uses" and len(item) > 1:
            f = item[1] if isinstance(item[1], str) else sexp_to_str(item[1])
            raise LoadError(f"the module uses a feature of extended ConMa that this VM does not run: {f} "
                            "(bin/to-core translates the module into core ConMa)")

def load_module(module_sexp):
    check_core(module_sexp)
    gvenv = {}
    for item in module_sexp[2:]:
        if not isinstance(item, list) or item[0] != "G": continue
        gid = int(item[1])
        if len(item) < 4 or item[3] == "Undefined":
            # gvenv[gid] = None
            gvenv[gid] = PRIMITIVES.get(unquote(item[2]))
        else:
            val = item[3]
            if isinstance(val, list) and val[0] == "Function":
                gvenv[gid] = closure_from_function(val, [], gvenv)
            elif isinstance(val, list) and val[0] == "Null":
                gvenv[gid] = NULL
            elif isinstance(val, list) and val[0] == "PrimFunc":
                prim = globals().get(unquote(val[1]))
                if prim is None:
                    raise VProcError(f"Primitive not implemented: {val[1]}")
                gvenv[gid] = prim
            else:
                gvenv[gid] = val
    return gvenv

# ── Conversion ────────────────────────────────────────────────────────────────

def parse_lvenv_node(node, gvenv):
    if not isinstance(node, list) or not node or node[0] != "__LVEnv__": return []
    return [(unquote(item[0]), sexp_to_value(item[1], gvenv)) for item in node[1:]]

def sexp_to_value(sexp, gvenv):
    if sexp is None: return None
    if isinstance(sexp, str):
        return NULL if sexp in ("null", "__NULL__") else sexp
    if not isinstance(sexp, list) or not sexp: return sexp
    tag = sexp[0]
    if tag == "__Closure__":
        head_node  = sexp[1] if len(sexp) > 1 else ["Head",["0","0"]]
        body_node  = sexp[2] if len(sexp) > 2 else None
        lvenv_node = sexp[3] if len(sexp) > 3 else ["__LVEnv__"]
        params = [unquote(c[2]) for c in (head_node[2:] if isinstance(head_node,list) else [])
                  if isinstance(c,list) and c[0]=="Variable"]
        inner_lvenv = parse_lvenv_node(lvenv_node, gvenv)
        return Closure(params, body_node, inner_lvenv, gvenv, is_variadic_head(head_node))
    if tag == "Null": return NULL
    return sexp  # raw AST

def value_to_sexp(val):
    if val is None: return ["Null",["0","0"]]
    if isinstance(val, _Null): return ["Null",["0","0"]]
    if isinstance(val, str): return val
    if isinstance(val, Closure): return closure_to_sexp(val)
    if isinstance(val, SeqClosure): return seqclosure_to_sexp(val)
    if isinstance(val, CFrame): return ["__CFrame__", value_to_sexp(val.closure), ["__SInfo__"]+(val.sinfo or [])]
    if isinstance(val, list): return val
    if isinstance(val, Stream): return val.value_to_sexp()
    if isinstance(val, Number): return val.value_to_sexp()
    if isinstance(val, LList): return val.value_to_sexp()
    if isinstance(val, (Ref, MSeq, Dict, VProc, OSProc)): return val.value_to_sexp()
    if callable(val): return ["PrimFunc", quoted(val.__name__)]
    return str(val)

def closure_to_sexp(c):
    head_children = [["Variable",["0","0"],quoted(p)] for p in c.params]
    if c.variadic: head_children = ["Rest"] + head_children
    return ["__Closure__",
            ["Head",["0","0"]] + head_children,
            c.body if c.body is not None else ["Body",["0","0"]],
            lvenv_to_sexp(c.lvenv)]

def seqclosure_to_sexp(sc):
    sinfo_part = [["__SInfo__"] + sc.sinfo] if sc.sinfo else []
    body = (["Body",["0","0"]] + sinfo_part +
            [["Operator",["0","0"],["Variable",["0","0"],'"__Sink__"',["L","0"]]],
             ["OList",["0","0"]] + [value_to_sexp(v) for v in sc.olist],
             ["LCont",["0","0"],["Null",["0","0"]]]])
    return ["__Closure__",
            ["Head",["0","0"],["Variable",["0","0"],'"__Sink__"']],
            body,
            lvenv_to_sexp(sc.lvenv)]

def lvenv_to_sexp(lvenv):
    return ["__LVEnv__"] + [[quoted(n), value_to_sexp(v)] for n,v in lvenv]


# ── CChain helpers (LList-based) ──────────────────────────────────────────────

def cchain_empty():
    """Return an empty CChain (NULL)."""
    return NULL

def cchain_is_empty(cc):
    return is_null_value(cc)

def cchain_push(cc, cf):
    """Prepend CFrame cf to CChain cc, returning the new CChain."""
    return LList(cf, cc)

def cchain_pop(cc):
    """Pop the top CFrame from CChain cc.
    Returns (CFrame, rest_CChain) or raises VProcError if empty."""
    if is_null_value(cc):
        return None, NULL
    return cc.head, cc.tail

def cchain_to_list(cc):
    """Convert LList-based CChain to Python list of CFrames (for serialization)."""
    result = []
    while not is_null_value(cc):
        result.append(cc.head)
        cc = cc.tail
    return result

def list_to_cchain(frames):
    """Convert Python list of CFrames to LList-based CChain."""
    cc = NULL
    for cf in reversed(frames):
        cc = LList(cf, cc)
    return cc

# ── VProc ─────────────────────────────────────────────────────────────────────

class VProc(dict):
    """The state of a Virtual Process. It is also the ConMa value that
    __VProc_current__ and __VProc_spawn__ return.
    Besides the fields of the S-expression format it has
      serial  — number shown in traces and error messages
      state   — "ready", "running", "blocked", "waiting" or "finished"
      gvenv   — GVEnv of the program the VProc was started with
      cwd     — the current directory of the VProc, an absolute path. A new
                VProc starts in the directory of the VProc that spawned it
                (the first one, in the interpreter's), and __OS_chdir__
                changes only the current VProc's."""
    _count = 0
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        VProc._count += 1
        self.serial = VProc._count
        self.state  = "ready"
        self.cwd    = os.getcwd()
        self.claims = []         # LazyLists this VProc has claimed and may be evaluating
        self.kill_pending = False  # __VProc_kill__ waits until it has evaluated them
    def value_to_sexp(self):
        return ["__VProcRef__", quoted(str(self.serial))]
    def __repr__(self):
        return f"VProc({self.serial})"
    __hash__ = object.__hash__
    __eq__   = object.__eq__

def make_vproc(operator, olist, source_file, gvenv, cwd=None):
    """Create a VProc that applies operator to olist, in the current
    directory cwd (the interpreter's if None)."""
    vp = VProc(sinfo=None, operator=operator, olist=list(olist), lcont=None,
               lvenv=[], gvenv_files=[source_file], cchain=NULL, pdict=[])
    vp["gvenv"] = gvenv
    if cwd is not None:
        vp.cwd = cwd
    return vp

def _vproc_path(vp, path):
    """path relative to the current directory of vp (an absolute path is kept).
    The empty path stays empty, so that the OS rejects it."""
    return os.path.join(vp.cwd, path) if path else path

def is_terminal(vp):
    """True when the VProc has reached a normal halting state."""
    return (is_null_value(vp["operator"]) and vp["lcont"] is None
            and cchain_is_empty(vp["cchain"]))

# ── VProc ─────────────────────────────────────────────────────────────────────

def vproc_from_sexp(sexp, gvenv):
    if sexp[0] != "__VProc__": raise VProcError(f"Expected __VProc__")
    raw = {item[0]: item[1:] for item in sexp[1:]}

    vp = VProc()
    vp["sinfo"] = list(raw["__SInfo__"]) if raw.get("__SInfo__") else None
    op_items = raw.get("__Operator__", [])
    vp["operator"] = sexp_to_value(op_items[0], gvenv) if op_items else None
    vp["olist"] = [sexp_to_value(x, gvenv) for x in raw.get("__OList__", [])]

    lc_items = raw.get("__LCont__", [])
    if not lc_items:
        vp["lcont"] = None
    else:
        lc = lc_items[0]
        # (Null ...) as LCont means absent (no LCont)
        if isinstance(lc, list) and lc and lc[0] == "Null":
            vp["lcont"] = None
        else:
            vp["lcont"] = sexp_to_value(lc, gvenv)

    vp["lvenv"] = parse_lvenv_node(["__LVEnv__"] + raw.get("__LVEnv__", []), gvenv)
    vp["gvenv_files"] = [unquote(x) for x in raw.get("__GVEnv__", [])]

    _frames = []
    for item in raw.get("__CChain__", []):
        closure = sexp_to_value(item[0], gvenv)
        sinfo   = item[1][1:] if len(item) > 1 and isinstance(item[1], list) else None
        _frames.append(CFrame(closure, sinfo))
    vp["cchain"] = list_to_cchain(_frames)

    vp["pdict"] = [(sexp_to_value(p[0],gvenv), sexp_to_value(p[1],gvenv))
                   for p in raw.get("__PDict__", [])]
    return vp

def vproc_to_sexp(vp):
    lc = vp["lcont"]
    lcont_part = ["__LCont__"] + ([] if lc is None else [value_to_sexp(lc)])

    cchain_items = [[value_to_sexp(cf.closure), ["__SInfo__"]+(cf.sinfo or [])]
                    for cf in cchain_to_list(vp["cchain"])]
    return ["__VProc__",
            ["__SInfo__"] + (vp["sinfo"] or []),
            ["__Operator__", value_to_sexp(vp["operator"])],
            ["__OList__"] + [value_to_sexp(v) for v in vp["olist"]],
            lcont_part,
            lvenv_to_sexp(vp["lvenv"]),
            ["__GVEnv__"] + [quoted(f) for f in vp["gvenv_files"]],
            ["__CChain__"] + cchain_items,
            ["__PDict__"] + [[value_to_sexp(k),value_to_sexp(v)] for k,v in vp["pdict"]]]

# ── Evaluator ─────────────────────────────────────────────────────────────────

def eval_expr(expr, lvenv, gvenv):
    if not isinstance(expr, list) or not expr: raise VProcError(f"Cannot eval: {expr!r}")
    kind = expr[0]
    if kind == "Variable":
        b = expr[3] if len(expr) > 3 else None
        if isinstance(b, list) and b[0] == "L":
            idx = int(b[1])
            if idx >= len(lvenv): raise VProcError(f"LVEnv[{idx}] out of range")
            return lvenv[idx][1]
        if isinstance(b, list) and b[0] == "G":
            val = gvenv.get(int(b[1]))
            if val is None: raise VProcError(f"G{b[1]} ({unquote(expr[2])!r}) Undefined")
            return val
        raise VProcError(f"Unknown binding: {b!r}")
    if kind == "String": return expr          # preserve AST node
    if kind == "Null":   return NULL          # omitted Operator → null value
    if kind == "FuncExp": return closure_from_function(expr[2], lvenv, gvenv)
    raise VProcError(f"Unknown expr kind: {kind!r}")

# The parts of each Body, compiled once (compile_body): evaluating a Body
# then does not walk its AST again. Keyed by id(); the Body is kept in the
# entry so that its id is not reused.
_BODY_CACHE = {}

def compile_expr(expr):
    """A tuple that eval_compiled evaluates like eval_expr evaluates expr."""
    if not isinstance(expr, list) or not expr: return ("X", expr)
    kind = expr[0]
    if kind == "Variable":
        b = expr[3] if len(expr) > 3 else None
        if isinstance(b, list) and b[0] == "L": return ("L", int(b[1]))
        if isinstance(b, list) and b[0] == "G": return ("G", int(b[1]), expr[2])
        return ("X", expr)
    if kind == "String":  return ("C", expr)
    if kind == "Null":    return ("C", NULL)
    if kind == "FuncExp": return ("F", expr[2])
    return ("X", expr)

def eval_compiled(c, lvenv, gvenv):
    tag = c[0]
    if tag == "L":
        idx = c[1]
        if idx >= len(lvenv): raise VProcError(f"LVEnv[{idx}] out of range")
        return lvenv[idx][1]
    if tag == "C": return c[1]
    if tag == "G":
        val = gvenv.get(c[1])
        if val is None: raise VProcError(f"G{c[1]} ({unquote(c[2])!r}) Undefined")
        return val
    if tag == "F": return closure_from_function(c[1], lvenv, gvenv)
    return eval_expr(c[1], lvenv, gvenv)

def compile_body(body_node):
    sinfo = operator_c = None
    olist_c = []
    lcont_c = None      # None, ("F", Function AST) or ("V", __Closure__ S-expression)
    for child in body_node[2:]:
        if not isinstance(child, list): continue
        k = child[0]
        if k == "SInfo":   sinfo = child[2:]
        elif k == "Operator" and len(child) > 2:
            operator_c = compile_expr(child[2])
        elif k == "OList":
            olist_c = [compile_expr(op) for op in child[2:]]
        elif k == "LCont" and len(child) > 2:
            lc = child[2]
            if isinstance(lc, list) and lc[0] == "Null":
                lcont_c = None
            elif isinstance(lc, list) and lc[0] == "Function":
                lcont_c = ("F", lc)
            elif isinstance(lc, list) and lc[0] == "__Closure__":
                lcont_c = ("V", lc)
    return (body_node, sinfo, operator_c, olist_c, lcont_c)

def extract_body(body_node, lvenv, gvenv):
    entry = _BODY_CACHE.get(id(body_node))
    if entry is None or entry[0] is not body_node:
        entry = compile_body(body_node)
        _BODY_CACHE[id(body_node)] = entry
    _, sinfo, operator_c, olist_c, lcont_c = entry
    operator_val = None if operator_c is None else eval_compiled(operator_c, lvenv, gvenv)
    olist_vals = [eval_compiled(c, lvenv, gvenv) for c in olist_c]
    if lcont_c is None: lcont_val = None
    elif lcont_c[0] == "F": lcont_val = closure_from_function(lcont_c[1], lvenv, gvenv)
    else: lcont_val = sexp_to_value(lcont_c[1], gvenv)
    return sinfo, operator_val, olist_vals, lcont_val

def step(vp, gvenv):
    operator = vp["operator"]
    olist    = vp["olist"]
    lcont    = vp["lcont"]

    # Null Operator
    if is_null_value(operator):
        if lcont is not None:
            vp["operator"] = lcont
            vp["lcont"]    = None
        else:
            if cchain_is_empty(vp["cchain"]): raise VProcError("Null Operator: CChain empty, no LCont")
            cf, vp["cchain"] = cchain_pop(vp["cchain"])
            vp["operator"] = cf.closure
            vp["sinfo"]    = cf.sinfo
        return

    # SeqClosure
    if isinstance(operator, SeqClosure):
        if olist:
            vp["operator"] = olist[0]
            vp["olist"]    = list(operator.olist)
            vp["lvenv"]    = operator.lvenv
        else:
            if cchain_is_empty(vp["cchain"]): raise VProcError("SeqClosure: no OList and CChain empty")
            cf, vp["cchain"] = cchain_pop(vp["cchain"])
            vp["olist"]    = list(operator.olist)
            vp["operator"] = cf.closure
            vp["sinfo"]    = cf.sinfo
            vp["lvenv"]    = operator.lvenv
        return

    # ── Primitive dispatch ───────────────────────────────────────────────────
    if callable(operator):
        operator(vp, gvenv)
        return

    if is_prim_func(operator):
        prim = globals().get(unquote(operator[1]))
        if prim is None:
            raise VProcError(f"Primitive not implemented: {operator!r}")
        prim(vp, gvenv)
        return

    if not isinstance(operator, Closure):
        raise VProcError(f"Not a function: {sexp_to_str(value_to_sexp(operator))}")

    params = operator.params
    body_node = operator.body
    closure_lvenv = operator.lvenv

    # Variadic: the parameter is bound to a Seq of all the operands (an
    # empty Seq if there are none). The closure runs even without operands,
    # so there are never surplus operands.
    if operator.variadic:
        cur_sinfo = vp["sinfo"]
        if lcont is not None:
            vp["cchain"] = cchain_push(vp["cchain"], CFrame(lcont, cur_sinfo))
        seq = SeqClosure(list(olist), cur_sinfo, vp["lvenv"])
        new_lvenv = [(params[0], seq)] + list(closure_lvenv)
        if body_node is None: raise VProcError("Closure has no Body")
        body_gvenv = operator.gvenv if operator.gvenv is not None else gvenv
        sinfo, op_val, olist_vals, lc_val = extract_body(body_node, new_lvenv, body_gvenv)
        vp["sinfo"]    = sinfo
        vp["operator"] = op_val
        vp["olist"]    = olist_vals
        vp["lcont"]    = lc_val
        vp["lvenv"]    = new_lvenv
        return

    # Head empty
    if not params:
        cur_lvenv = vp["lvenv"]
        cur_sinfo = vp["sinfo"]
        # Step 1: push LCont if present
        if lcont is not None:
            vp["cchain"] = cchain_push(vp["cchain"], CFrame(lcont, cur_sinfo))
        # Step 2: surplus OList → SeqClosure
        if olist:
            vp["cchain"] = cchain_push(vp["cchain"], CFrame(SeqClosure(list(olist), cur_sinfo, cur_lvenv), cur_sinfo))
            vp["olist"] = []
        # Step 3: load Body
        if body_node is None: raise VProcError("Closure has no Body")
        body_gvenv = operator.gvenv if operator.gvenv is not None else gvenv
        sinfo, op_val, olist_vals, lc_val = extract_body(body_node, closure_lvenv, body_gvenv)
        vp["sinfo"]    = sinfo
        vp["operator"] = op_val
        vp["olist"]    = olist_vals
        vp["lcont"]    = lc_val
        vp["lvenv"]    = closure_lvenv
        return

    # Head not empty, OList not empty
    if olist:
        new_params = list(params)
        new_lvenv  = list(closure_lvenv)
        rem_olist  = list(olist)
        while new_params and rem_olist:
            new_lvenv = [(new_params.pop(0), rem_olist.pop(0))] + new_lvenv
        vp["operator"] = Closure(new_params, body_node, new_lvenv, operator.gvenv)
        vp["olist"]    = rem_olist
        return

    # Head not empty, OList empty
    if lcont is not None:
        vp["olist"]    = [operator]
        vp["operator"] = lcont
        vp["lcont"]    = None
    else:
        if cchain_is_empty(vp["cchain"]): raise VProcError("Partial apply: OList empty, no LCont, CChain empty")
        cf, vp["cchain"] = cchain_pop(vp["cchain"])
        vp["olist"]    = [operator]
        vp["operator"] = cf.closure
        vp["sinfo"]    = cf.sinfo

# ── Primitive Implementations ─────────────────────────────────────────────────

def _prim_return(vp, results):
    """Standard return protocol: LCont → Operator, results → OList, LCont → absent."""
    lc = vp["lcont"]
    vp["operator"] = lc if lc is not None else NULL  # may be None → handled as Null Operator next step
    vp["olist"]    = list(results)
    vp["lcont"]    = None


def prim_is_null(vp, gvenv):
    """__is_null__ Value — passes __TRUE__ or __FALSE__ to LCont."""
    if not vp["olist"]:
        raise VProcError("__is_null__: missing argument")
    val = vp["olist"].pop(0)
    # __TRUE__ = ,(t f) t,  __FALSE__ = ,(t f) f
    # Represented as Closure objects with appropriate bodies.
    result = TRUE_CLOSURE if is_null_value(val) else FALSE_CLOSURE
    _prim_return(vp, [result])


def prim_type_name(vp, gvenv):
    """__type_name__ Value ,(String) — the name of the type of Value."""
    if not vp["olist"]:
        raise VProcError("__type_name__: missing argument")
    val = vp["olist"].pop(0)
    _prim_return(vp, [string_value(type_name(val))])


def prim_null(vp, gvenv):
    """__NULL__ — passes null to LCont."""
    _prim_return(vp, [NULL])


# ── OS Primitives ──────────────────────────────────────────────────────


def prim_OS_exit_normal(vp, gvenv):
    """__OS_exit_normal__ ,() — terminate interpreter with exit code 0."""
    sys.exit(0)


def prim_OS_exit_error(vp, gvenv):
    """__OS_exit_error__ ,() — terminate interpreter with exit code 1."""
    sys.exit(1)


def prim_OS_exit(vp, gvenv):
    """__OS_exit__ onError Number ,() — terminate interpreter with the exit
    code Number. A Number that is not an integer in 0..255 goes to onError."""
    name  = "__OS_exit__"
    olist = vp["olist"]
    if len(olist) < 2: raise VProcError(f"{name}: missing argument(s)")
    on_error = olist.pop(0)
    code = olist.pop(0)
    _check_number(name, code)
    x = code.value
    if not (math.isfinite(x) and x == int(x) and 0 <= x <= 255):
        _prim_error(vp, on_error, f"{name}: not an exit code: {number_to_str(x)}")
        return
    sys.exit(int(x))

# Boolean closures: ,(t f) t  and  ,(t f) f
# Head: [t, f], Body returns t (or f)
# Built as Closure objects with synthetic AST bodies.
def _make_bool_closure(param_name):
    """Return a Closure ,(t f) <param_name>."""
    head_node = ["Head", ["0","0"],
                 ["Variable", ["0","0"], '"t"'],
                 ["Variable", ["0","0"], '"f"']]
    body_node = ["Body", ["0","0"],
                 ["Operator", ["0","0"],
                  ["Null", ["0", "0"]]],
                 ["OList", ["0","0"],
                  ["Variable", ["0","0"], f'"{param_name}"',
                   ["L", "1" if param_name == "t" else "0"]]],
                 ["LCont", ["0","0"]]]
    return Closure(["t", "f"], body_node, [])

TRUE_CLOSURE  = _make_bool_closure("t")
FALSE_CLOSURE = _make_bool_closure("f")

_ESCAPE_MAP = {'"': '"', '\\': '\\', 'n': '\n', 't': '\t', 'r': '\r'}

def unescape(s):
    """Process escape sequences defined in SPEC.md: \" \\ \\n \\t \\r"""
    if '\\' not in s: return s
    out = []
    it = iter(s)
    for ch in it:
        if ch == '\\':
            nxt = next(it, None)
            if nxt is None:
                raise VProcError(f"unescape: trailing backslash in {s!r}")
            replacement = _ESCAPE_MAP.get(nxt)
            if replacement is None:
                raise VProcError(f"unescape: unknown escape \\{nxt} in {s!r}")
            out.append(replacement)
        else:
            out.append(ch)
    return ''.join(out)

def _value_to_display(val):
    """Convert a VProc value to a human-readable string for output."""
    if isinstance(val, list) and val and val[0] == "String":
        # String AST node: ["String", sinfo, '"text"']
        return unescape(unquote(val[2])) if len(val) > 2 else ""
    if isinstance(val, str):
        return unescape(unquote(val))
    # Closure, SeqClosure, NULL, raw list → render as S-expression
    return sexp_to_str(value_to_sexp(val))


def prim_OS_print(vp, gvenv):
    """__OS_print__ Value — prints Value to stdout, resumes the LCont with an empty OList."""
    if not vp["olist"]:
        raise VProcError("__OS_print__: missing argument")
    val = vp["olist"].pop(0)
    print(_value_to_display(val), end='')
    _prim_return(vp, [])

def prim_OS_print_error(vp, gvenv):
    """__OS_print_error__ Value — prints Value to stderr, resumes the LCont with an empty OList."""
    if not vp["olist"]:
        raise VProcError("__OS_print_error__: missing argument")
    val = vp["olist"].pop(0)
    print(_value_to_display(val), end='', file=sys.stderr)
    _prim_return(vp, [])


def _prim_error(vp, on_error, message):
    """Invoke onError closure with an error message string."""
    vp["operator"] = on_error
    vp["olist"]    = [string_value(message)]
    # do not clear lcont to continue after error handling
    # vp["lcont"]    = None


def prim_OS_get_String(vp, gvenv):
    """__OS_get_String__ ,(String) — read one line from standard input.
    The String includes the trailing newline, if any. Passes null at EOF."""
    line = sys.stdin.readline()
    _prim_return(vp, [string_value(line) if line else NULL])


# ── OS Process Primitives ─────────────────────────────────────────────────────

def prim_OS_get_envDict(vp, gvenv):
    """__OS_get_envDict__ ,(envDict) — a new Dict copied from the
    interpreter's environment variables."""
    d = Dict()
    d.entries = [(string_value(k), string_value(v)) for k, v in os.environ.items()]
    d.reindex()
    _prim_return(vp, [d])

def prim_OS_spawn(vp, gvenv):
    """__OS_spawn__ onError commandMSeq inputStream outputStream errorStream envDict ,(OSProc)
    Starts a process in the process group of the interpreter (see _spawn)."""
    _spawn(vp, "__OS_spawn__", False)

def prim_OS_spawn_detached(vp, gvenv):
    """__OS_spawn_detached__ onError commandMSeq inputStream outputStream errorStream envDict ,(OSProc)
    Like __OS_spawn__, but the process starts in a new session (setsid): it
    is not in the process group of the terminal, so a Ctrl-C (SIGINT) or
    Ctrl-Z typed at the terminal does not reach it, and it has no
    controlling terminal."""
    _spawn(vp, "__OS_spawn_detached__", True)

def _spawn(vp, name, detached):
    """__OS_spawn__ onError commandMSeq inputStream outputStream errorStream envDict ,(OSProc)

    inputStream must be an input Stream (the child reads it) and
    outputStream/errorStream output Streams; null means the child inherits
    the interpreter's own stream. The executable is looked up like execvpe:
    a name without "/" is searched in the PATH of envDict, which is exactly
    the child's environment. The Streams are not closed."""
    olist = vp["olist"]
    if len(olist) < 6: raise VProcError(f"{name}: missing argument(s)")
    on_error, command, stdin, stdout, stderr, env_dict = [olist.pop(0) for _ in range(6)]
    if not isinstance(command, MSeq):
        _prim_error(vp, on_error, f"{name}: expected MSeq command, got {value_type_name(command)}")
        return
    if not command.items:
        _prim_error(vp, on_error, f"{name}: empty command")
        return
    for item in command.items:
        if value_type_name(item) != "String":
            _prim_error(vp, on_error, f"{name}: expected String in command, got {value_type_name(item)}")
            return
    args = [_value_to_display(item) for item in command.items]
    fds = []
    for stream, mode in ((stdin, "r"), (stdout, "w"), (stderr, "w")):
        if is_null_value(stream):
            fds.append(None)                    # inherit the interpreter's stream
        elif _check_stream(vp, on_error, name, stream, mode):
            fds.append(stream.fd)
        else:
            return
    if not isinstance(env_dict, Dict):
        _prim_error(vp, on_error, f"{name}: expected Dict envDict, got {value_type_name(env_dict)}")
        return
    env = {}
    for k, v in env_dict.entries:
        if value_type_name(k) != "String" or value_type_name(v) != "String":
            _prim_error(vp, on_error, f"{name}: envDict keys and values must be Strings")
            return
        env[_value_to_display(k)] = _value_to_display(v)
    # Write out our own buffered output first, so that it comes before the child's.
    sys.stdout.flush()
    sys.stderr.flush()
    try:
        popen = subprocess.Popen(args, stdin=fds[0], stdout=fds[1], stderr=fds[2], env=env,
                                 cwd=vp.cwd, start_new_session=detached)
    except OSError as e:
        _prim_error(vp, on_error, f"{name}: {e.strerror}: {args[0]}")
        return
    _prim_return(vp, [OSProc(popen)])

def prim_OS_poll(vp, gvenv):
    """__OS_poll__ onError OSProc ,(status)
    Passes the exit code as a Number if the process has exited (a negative
    signal number if a signal killed it), or null if it is still running."""
    olist = vp["olist"]
    if len(olist) < 2: raise VProcError("__OS_poll__: missing argument(s)")
    on_error = olist.pop(0)
    proc     = olist.pop(0)
    if not isinstance(proc, OSProc):
        _prim_error(vp, on_error, f"__OS_poll__: expected OSProc, got {value_type_name(proc)}")
        return
    try:
        code = proc.popen.poll()
    except OSError as e:
        _prim_error(vp, on_error, f"__OS_poll__: {e}")
        return
    _prim_return(vp, [NULL if code is None else Number(code)])


def prim_OS_wait(vp, gvenv):
    """__OS_wait__ onError OSProc ,(status)
    Like __OS_poll__, but if the process is still running the VProc waits
    (without using the CPU) until it exits, then gets the exit code."""
    olist = vp["olist"]
    if len(olist) < 2: raise VProcError("__OS_wait__: missing argument(s)")
    on_error = olist.pop(0)
    proc     = olist.pop(0)
    if not isinstance(proc, OSProc):
        _prim_error(vp, on_error, f"__OS_wait__: expected OSProc, got {value_type_name(proc)}")
        return
    # Install the SIGCHLD wakeup before polling: if the process exited after
    # the poll but before the install, select() would never be woken up.
    SCHEDULER._install_sigchld()
    code = proc.popen.poll()
    if code is not None:
        _prim_return(vp, [Number(code)])
        return
    _prim_return(vp, [])                # the exit code is added when it wakes up
    SCHEDULER.wait(vp, proc)

def prim_OS_wait_readable(vp, gvenv):
    """__OS_wait_readable__ onError inputStream ,()
    The VProc waits until inputStream has data or is at EOF, so that the
    next __OS_read__ does not return "". It also wakes up if another VProc
    closes the Stream."""
    olist = vp["olist"]
    if len(olist) < 2: raise VProcError("__OS_wait_readable__: missing argument(s)")
    on_error = olist.pop(0)
    stream   = olist.pop(0)
    if not _check_stream(vp, on_error, "__OS_wait_readable__", stream, "r"): return
    readable, _, _ = select.select([stream.fd], [], [], 0)
    _prim_return(vp, [])
    if not readable:
        SCHEDULER.wait(vp, stream)


def prim_OS_wait_writable(vp, gvenv):
    """__OS_wait_writable__ onError outputStream ,()
    The VProc waits until outputStream can take at least PIPE_BUF bytes
    (512 or more) without blocking, so that the next __OS_write__ of that
    many bytes or fewer does not block the interpreter. It also wakes up if
    the reader of a pipe has closed it (the next __OS_write__ then fails) or
    if another VProc closes the Stream."""
    olist = vp["olist"]
    if len(olist) < 2: raise VProcError("__OS_wait_writable__: missing argument(s)")
    on_error = olist.pop(0)
    stream   = olist.pop(0)
    if not _check_stream(vp, on_error, "__OS_wait_writable__", stream, "w"): return
    _, writable, _ = select.select([], [stream.fd], [], 0)
    _prim_return(vp, [])
    if not writable:
        SCHEDULER.wait(vp, stream)


def prim_OS_getpid(vp, gvenv):
    """__OS_getpid__ ,(Number) — the process ID of the interpreter."""
    _prim_return(vp, [Number(os.getpid())])


def _js_args_bad(v):
    """The type name of the first value of the LList v that is neither a
    String nor an LList (null or an LList), or None if there is none."""
    while not is_null_value(v):
        if not isinstance(v, LList):
            return value_type_name(v)
        h = v.head
        if is_null_value(h) or isinstance(h, LList):
            bad = _js_args_bad(h)
            if bad is not None:
                return bad
        elif value_type_name(h) != "String":
            return value_type_name(h)
        v = v.tail
    return None

def prim_JS_call(vp, gvenv):
    """__JS_call__ onError code args ,(inputStream outputStream)
    Evaluate the JavaScript code with args in the host of the VM for wasm32
    (vm/wasm). This VM has no JavaScript: after checking the arguments, it
    goes to onError."""
    name  = "__JS_call__"
    olist = vp["olist"]
    if len(olist) < 3: raise VProcError(f"{name}: missing argument(s)")
    on_error = olist.pop(0)
    code     = olist.pop(0)
    args     = olist.pop(0)
    if value_type_name(code) != "String":
        _prim_error(vp, on_error, f"{name}: expected String code, got {value_type_name(code)}")
        return
    bad = _js_args_bad(args)
    if bad is not None:
        _prim_error(vp, on_error, f"{name}: expected an LList of Strings and LLists, got {bad}")
        return
    _prim_error(vp, on_error, f"{name}: JavaScript is not available")

def prim_JS_value(vp, gvenv):
    """__JS_value__ onError id ,(String)
    A JS value numbered id in the host of the VM for wasm32 (vm/wasm), as the
    S-expression of a value of ConSh. This VM has no JavaScript: after
    checking the argument, it goes to onError."""
    name  = "__JS_value__"
    olist = vp["olist"]
    if len(olist) < 2: raise VProcError(f"{name}: missing argument(s)")
    on_error = olist.pop(0)
    id_      = olist.pop(0)
    if value_type_name(id_) != "String":
        _prim_error(vp, on_error, f"{name}: expected String id, got {value_type_name(id_)}")
        return
    _prim_error(vp, on_error, f"{name}: JavaScript is not available")

def prim_JS_fn_compile(vp, gvenv):
    """__JS_fn_compile__ onError text ,(module)
    Make the JavaScript text into a module of functions of the host of the VM for wasm32 (vm/src/prim/jsfn.rs).
    This VM has no JavaScript: after checking the argument, it goes to onError."""
    name  = "__JS_fn_compile__"
    olist = vp["olist"]
    if len(olist) < 2: raise VProcError(f"{name}: missing argument(s)")
    on_error = olist.pop(0)
    text     = olist.pop(0)
    if value_type_name(text) != "String":
        _prim_error(vp, on_error, f"{name}: expected String text, got {value_type_name(text)}")
        return
    _prim_error(vp, on_error, f"{name}: JavaScript is not available")

def prim_Module_load(vp, gvenv):
    """__Module_load__ onError text ,(main)
    Load a module into the running program (vm/src/prim/load.rs; R1 of docs/dev/CONJS-REPL-PLAN.md, for the
    interactive mode of ConJS, which runs on the wasm VM only). This VM does not: after checking the argument,
    it goes to onError."""
    name  = "__Module_load__"
    olist = vp["olist"]
    if len(olist) < 2: raise VProcError(f"{name}: missing argument(s)")
    on_error = olist.pop(0)
    text     = olist.pop(0)
    if value_type_name(text) != "String":
        _prim_error(vp, on_error, f"{name}: expected String text, got {value_type_name(text)}")
        return
    _prim_error(vp, on_error, f"{name}: not available in this VM")

def prim_JS_fn_call(vp, gvenv):
    """__JS_fn_call__ onError module name args ,(status value)
    Call a function of a module of __JS_fn_compile__ in the host of the VM for wasm32 (vm/src/prim/jsfn.rs).
    This VM has no JavaScript: after checking the arguments, it goes to onError."""
    name  = "__JS_fn_call__"
    olist = vp["olist"]
    if len(olist) < 4: raise VProcError(f"{name}: missing argument(s)")
    on_error = olist.pop(0)
    module   = olist.pop(0)
    fname    = olist.pop(0)
    args     = olist.pop(0)
    if value_type_name(module) != "Number":
        _prim_error(vp, on_error, f"{name}: expected a Number module, got {value_type_name(module)}")
        return
    if value_type_name(fname) != "String":
        _prim_error(vp, on_error, f"{name}: expected String name, got {value_type_name(fname)}")
        return
    if args is not None and value_type_name(args) != "LList":
        _prim_error(vp, on_error, f"{name}: expected an LList of arguments, got {value_type_name(args)}")
        return
    _prim_error(vp, on_error, f"{name}: JavaScript is not available")

def prim_JS_fn_resume(vp, gvenv):
    """__JS_fn_resume__ onError generator how value ,(status value)
    Go on with a generator of the host of the VM for wasm32 (vm/src/prim/jsfn.rs). This VM has no
    JavaScript: after checking the arguments, it goes to onError."""
    name  = "__JS_fn_resume__"
    olist = vp["olist"]
    if len(olist) < 4: raise VProcError(f"{name}: missing argument(s)")
    on_error = olist.pop(0)
    gen      = olist.pop(0)
    how      = olist.pop(0)
    olist.pop(0)
    if value_type_name(gen) != "Number":
        _prim_error(vp, on_error, f"{name}: expected a Number generator, got {value_type_name(gen)}")
        return
    if value_type_name(how) != "String" or how not in ("next", "throw"):
        _prim_error(vp, on_error, f'{name}: expected "next" or "throw"')
        return
    _prim_error(vp, on_error, f"{name}: JavaScript is not available")

# The features that __Feature_available__ answers true for on this VM: the features of extended ConMa, which work on
# every VM (on this one through the replacement definitions of bin/to-core), but not "wasm", whose primitives go to
# onError here as on the native VMs, "test", the test functions of __Host_call__ that every VM has, and "time"
# (time.now and time.sleep, as on the native VMs). This VM has no other platform feature ("js" and the
# others; docs/dev/PLATFORM-PLAN-ja.md)
FEATURES_AVAILABLE = ("array", "bitwise32", "boolean", "chan", "control", "test", "time")

def prim_Feature_available(vp, gvenv):
    """__Feature_available__ name ,(Boolean)
    True if the feature named name can be used here: a feature of extended
    ConMa (except "wasm"), or a platform feature that this VM and its host
    have. This VM has no WebAssembly and no platform feature."""
    (name,) = _string_args(vp, "__Feature_available__", 1)
    _prim_return(vp, [TRUE_CLOSURE if name in FEATURES_AVAILABLE else FALSE_CLOSURE])

# The functions of the host for __Host_call__ that every VM has (vm/src/prim/host.rs, Host::new): those
# of the platform feature "test", for the tests. This VM has no other host. A value for the host is a
# float, a str, a bool, a _HostDict or a list of them (the empty LList, null, is []).
def _host_test_add(args):
    total = 0.0
    for a in args:
        if not isinstance(a, float):
            raise _HostError("test.add: expected Numbers")
        total += a
    return total

def _host_test_fail(args):
    raise _HostError("test.fail: failed")

class _HostError(Exception):
    pass

# The function of the platform feature "time" (docs/dev/PLATFORM-PLAN-ja.md 4.4, stage P5), as on the native
# VMs: time.now, the time in milliseconds since 1970-01-01 00:00 UTC. time.sleep, which waits, is handled by
# __Host_start__ (the scheduler finishes it when the time has come).
def _host_time_now(args):
    return time.time() * 1000.0

HOST_FUNCTIONS = {"test.add": _host_test_add, "test.echo": lambda args: list(args), "test.fail": _host_test_fail,
                  "time.now": _host_time_now}

class _HostDict(list):
    """A Dict for the host: a list of (key, value), the keys Strings in the order they were put in."""

def _host_boolean(v):
    """True or False if v is a Boolean, the Closure ,(t f) __NULL__ t or ,(t f) __NULL__ f (as
    boolean_choice of vm/src/prim/control.rs); None for any other value."""
    if not isinstance(v, Closure) or v.variadic or len(v.params) != 2:
        return None
    b = v.body
    try:
        # ["Body", pos, (["SInfo", ...],) ["Operator", pos, ["Null", pos]], ["OList", pos, var], ["LCont", pos]]
        parts = [x for x in b[2:] if x[0] != "SInfo"]
        if b[0] != "Body" or len(parts) != 3:
            return None
        op, olist, lcont = parts
        if op[0] != "Operator" or op[2][0] != "Null" or lcont[0] != "LCont" or len(lcont) != 2:
            return None
        if olist[0] != "OList" or len(olist) != 3:
            return None
        var = olist[2]
        if var[0] != "Variable" or len(var) < 4 or var[3][0] != "L":
            return None
        return {"1": True, "0": False}.get(var[3][1])
    except (IndexError, TypeError):
        return None

def _to_host(v, path=()):
    """A value for the host, or raise _HostError with the type name of the first value that cannot go
    (vm/src/prim/host.rs, to_host). path: the ids of the Dicts being converted around v."""
    if is_null_value(v):
        return []
    b = _host_boolean(v)
    if b is not None:
        return b
    if isinstance(v, Dict):
        if id(v) in path:
            raise _HostError("a Dict that contains itself")
        inner = path + (id(v),)
        entries = _HostDict()
        for k, x in list(v.entries):
            if value_type_name(k) != "String":
                raise _HostError(f"Dict with a {value_type_name(k)} key")
            entries.append((_value_to_display(k), _to_host(x, inner)))
        return entries
    t = value_type_name(v)
    if t == "Number":
        return v.value
    if t == "String":
        return _value_to_display(v)
    if isinstance(v, LList):
        items = []
        while not is_null_value(v):
            if not isinstance(v, LList):
                raise _HostError(value_type_name(v))
            items.append(_to_host(v.head, path))
            v = v.tail
        return items
    raise _HostError(t)

def _from_host(h):
    if isinstance(h, bool):
        return TRUE_CLOSURE if h else FALSE_CLOSURE
    if isinstance(h, float):
        return Number(h)
    if isinstance(h, str):
        return string_value(h)
    if isinstance(h, _HostDict):
        d = Dict()
        for k, x in h:
            key = string_value(k)
            i = d.find(key)
            if i < 0: d.append(key, _from_host(x))
            else:     d.entries[i] = (d.entries[i][0], _from_host(x))
        return d
    result = NULL
    for item in reversed(h):
        result = LList(_from_host(item), result)
    return result

def prim_Host_call(vp, gvenv):
    """__Host_call__ onError name args ,(result)
    Call the function of the host named name with args (an LList of Numbers,
    Strings and LLists of them). This VM has only the functions every VM has
    (HOST_FUNCTIONS); another name goes to onError."""
    prim  = "__Host_call__"
    olist = vp["olist"]
    if len(olist) < 3: raise VProcError(f"{prim}: missing argument(s)")
    on_error = olist.pop(0)
    name     = olist.pop(0)
    args     = olist.pop(0)
    if value_type_name(name) != "String":
        _prim_error(vp, on_error, f"{prim}: expected String name, got {value_type_name(name)}")
        return
    fname = _value_to_display(name)
    try:
        hargs = _to_host(args)
        if not isinstance(hargs, list):
            raise _HostError(value_type_name(args))
    except _HostError as e:
        _prim_error(vp, on_error, f"{prim}: expected an LList of Numbers, Strings, Booleans, Dicts and LLists, got {e}")
        return
    f = HOST_FUNCTIONS.get(fname)
    if f is None:
        _prim_error(vp, on_error, f'{prim}: no host function "{fname}"')
        return
    try:
        result = f(hargs)
    except _HostError as e:
        _prim_error(vp, on_error, str(e))
        return
    _prim_return(vp, [_from_host(result)])

def _host_name_args(vp, prim, on_error, name, args):
    """The name and the arguments of a call of the host, or None after going to onError."""
    if value_type_name(name) != "String":
        _prim_error(vp, on_error, f"{prim}: expected String name, got {value_type_name(name)}")
        return None
    try:
        hargs = _to_host(args)
        if not isinstance(hargs, list):
            raise _HostError(value_type_name(args))
    except _HostError as e:
        _prim_error(vp, on_error, f"{prim}: expected an LList of Numbers, Strings, Booleans, Dicts and LLists, got {e}")
        return None
    return _value_to_display(name), hargs

def _host_done(w, stream, ok, value):
    """Finish a call of __Host_start__: keep the result on its Stream and close the write end of its
    pipe, which wakes the reader (vm/src/prim/host.rs, HostResults; a result of any size can be given).
    A Stream closed meanwhile (its VProc was killed) drops the result."""
    if not stream.closed:
        stream.host_result = (ok, value)
    os.close(w)

def prim_Host_start(vp, gvenv):
    """__Host_start__ onError name args ,(inputStream)
    Start the function of the host named name with args; when it has finished, inputStream is at its
    end (__OS_wait_readable__), and __Host_result__ gives its result. The functions of HOST_FUNCTIONS
    finish at once; test.later (its first argument is a count) by the virtual clock."""
    _host_start(vp, "__Host_start__", False)

def prim_Host_start_tracked(vp, gvenv):
    """__Host_start_tracked__ onError name args Ref ,(inputStream)
    __Host_start__, and in the same step, put the Stream in front of the LList in the Ref (as
    __OS_open_tracked__), so that a killed VProc leaves no pipe open."""
    _host_start(vp, "__Host_start_tracked__", True)

def _host_start(vp, prim, tracked):
    olist = vp["olist"]
    n = 4 if tracked else 3
    if len(olist) < n: raise VProcError(f"{prim}: missing argument(s)")
    on_error, name, args = [olist.pop(0) for _ in range(3)]
    track = olist.pop(0) if tracked else None
    if tracked and not (isinstance(track, Ref) and (is_null_value(track.value) or isinstance(track.value, LList))):
        got = f"a Ref of {value_type_name(track.value)}" if isinstance(track, Ref) else value_type_name(track)
        _prim_error(vp, on_error, f"{prim}: expected a Ref of an LList, got {got}")
        return
    na = _host_name_args(vp, prim, on_error, name, args)
    if na is None: return
    fname, hargs = na
    later = fname == "test.later"
    sleep = fname == "time.sleep"
    f = HOST_FUNCTIONS.get(fname)
    if sleep:
        if not (hargs and isinstance(hargs[0], float) and hargs[0] >= 0):
            _prim_error(vp, on_error, f"{prim}: time.sleep: expected milliseconds (a Number, 0 or more)")
            return
    elif later:
        if not (hargs and isinstance(hargs[0], float) and hargs[0] >= 0):
            _prim_error(vp, on_error, f"{prim}: test.later: expected a count (a Number, 0 or more) first")
            return
    elif f is None:
        _prim_error(vp, on_error, f'{prim}: no host function "{fname}"')
        return
    r, w = os.pipe()
    stream = Stream(r, "r")
    if later:
        SCHEDULER.later_calls += 1
        SCHEDULER.later_jobs.append((SCHEDULER.later_clock + hargs[0], SCHEDULER.later_calls, w, stream, hargs))
    elif sleep:
        # The scheduler finishes it when the time has come (Scheduler.finish_timers)
        SCHEDULER.timers.append((time.monotonic() + min(hargs[0], 1e12) / 1000.0, w, stream))
    else:
        try:
            _host_done(w, stream, True, f(hargs))
        except _HostError as e:
            _host_done(w, stream, False, str(e))
    if tracked:
        track.value = LList(stream, track.value)
        SCHEDULER.ref_changed = True
    _prim_return(vp, [stream])

def prim_Host_result(vp, gvenv):
    """__Host_result__ onError inputStream ,(result)
    The result of the call of __Host_start__ that gave inputStream, which is then closed. onError if
    the call failed, or has not finished (the pipe is not at its end)."""
    prim  = "__Host_result__"
    olist = vp["olist"]
    if len(olist) < 2: raise VProcError(f"{prim}: missing argument(s)")
    on_error = olist.pop(0)
    stream   = olist.pop(0)
    if not _check_stream(vp, on_error, prim, stream, "r"): return
    data = b""
    while True:
        readable, _, _ = select.select([stream.fd], [], [], 0)
        if not readable:
            _prim_error(vp, on_error, f"{prim}: the call has not finished")
            return
        chunk = os.read(stream.fd, 4096)
        if not chunk: break
        data += chunk
    stream.close()
    # every function of this VM keeps its result on the Stream (_host_done)
    ok, value = getattr(stream, "host_result", (False, f"{prim}: the call has no result"))
    if not ok:
        _prim_error(vp, on_error, value)
        return
    _prim_return(vp, [_from_host(value)])

def prim_OS_sysconf(vp, gvenv):
    """__OS_sysconf__ onError name ,(Number)
    The value of the system configuration variable name (a String such as
    "SC_ARG_MAX", one of the names of sysconf(3)). An unknown name, or a
    variable that the OS does not define, goes to onError."""
    name  = "__OS_sysconf__"
    olist = vp["olist"]
    if len(olist) < 2: raise VProcError(f"{name}: missing argument(s)")
    on_error = olist.pop(0)
    var      = olist.pop(0)
    if value_type_name(var) != "String":
        _prim_error(vp, on_error, f"{name}: expected String name, got {value_type_name(var)}")
        return
    var = _value_to_display(var)
    if var not in os.sysconf_names:
        _prim_error(vp, on_error, f"{name}: unknown name: {var}")
        return
    try:
        value = os.sysconf(var)
    except OSError as e:
        _prim_error(vp, on_error, f"{name}: {e.strerror}: {var}")
        return
    if value == -1:                     # the OS has no value (no limit)
        _prim_error(vp, on_error, f"{name}: no value: {var}")
        return
    _prim_return(vp, [Number(value)])


def prim_OS_trap_interrupt(vp, gvenv):
    """__OS_trap_interrupt__ Ref ,()
    From now on, SIGINT (Ctrl-C) does not stop the interpreter. Instead, each
    SIGINT sets the value of Ref to a new Number (the number of SIGINTs so
    far), which wakes the VProcs waiting for Ref with __Ref_wait_change__,
    also while the interpreter sleeps in select()."""
    olist = vp["olist"]
    if not olist: raise VProcError("__OS_trap_interrupt__: missing argument")
    ref = olist.pop(0)
    if not isinstance(ref, Ref):
        raise VProcError(f"__OS_trap_interrupt__: expected Ref, got {value_type_name(ref)}")
    SCHEDULER._install_sigchld()        # signals wake select() through the wakeup pipe
    SCHEDULER.trapped = True
    count = [0]
    def on_interrupt(signum, frame):
        count[0] += 1
        ref.value = Number(float(count[0]))
        SCHEDULER.ref_changed = True
    signal.signal(signal.SIGINT, on_interrupt)
    _prim_return(vp, [])


def prim_OS_kill(vp, gvenv):
    """__OS_kill__ onError OSProc signal ,()
    Sends the signal (a Number, such as 15 for SIGTERM) to the process.
    Nothing happens if the process has already been waited for."""
    olist = vp["olist"]
    if len(olist) < 3: raise VProcError("__OS_kill__: missing argument(s)")
    on_error = olist.pop(0)
    proc     = olist.pop(0)
    sig      = olist.pop(0)
    if not isinstance(proc, OSProc):
        _prim_error(vp, on_error, f"__OS_kill__: expected OSProc, got {value_type_name(proc)}")
        return
    if (value_type_name(sig) != "Number" or not math.isfinite(sig.value)
            or sig.value != int(sig.value) or not 1 <= int(sig.value) <= 64):
        _prim_error(vp, on_error, f"__OS_kill__: expected a signal number from 1 to 64")
        return
    try:
        proc.popen.send_signal(int(sig.value))
    except (OSError, ValueError) as e:
        _prim_error(vp, on_error, f"__OS_kill__: {e}")
        return
    _prim_return(vp, [])


def prim_OS_dup(vp, gvenv):
    """__OS_dup__ onError Stream ,(Stream)
    A new Stream on a duplicate of the file descriptor of Stream (dup), with
    the same mode. Closing either does not close the other, so a program can
    give each user of an open file its own Stream to close."""
    olist = vp["olist"]
    if len(olist) < 2: raise VProcError("__OS_dup__: missing argument(s)")
    on_error = olist.pop(0)
    stream   = olist.pop(0)
    if not _check_stream(vp, on_error, "__OS_dup__", stream): return
    try:
        fd = os.dup(stream.fd)
    except OSError as e:
        _prim_error(vp, on_error, f"__OS_dup__: {e.strerror}")
        return
    _prim_return(vp, [Stream(fd, stream.mode)])

def prim_OS_pipe(vp, gvenv):
    """__OS_pipe__ ,(inputStream outputStream) — create an OS pipe."""
    r_fd, w_fd = os.pipe()
    _prim_return(vp, [Stream(r_fd, 'r'), Stream(w_fd, 'w')])


_STD_STREAMS = {}   # fd -> Stream, made on first use so that each call returns the same Stream

def _std_stream(fd, mode):
    if fd not in _STD_STREAMS:
        stream = Stream(fd, mode)
        stream.std = True
        _STD_STREAMS[fd] = stream
    return _STD_STREAMS[fd]

def prim_OS_get_stdin(vp, gvenv):
    """__OS_get_stdin__ ,(inputStream) — the interpreter's standard input."""
    _prim_return(vp, [_std_stream(0, "r")])

def prim_OS_get_stdout(vp, gvenv):
    """__OS_get_stdout__ ,(outputStream) — the interpreter's standard output."""
    _prim_return(vp, [_std_stream(1, "w")])

def prim_OS_get_stderr(vp, gvenv):
    """__OS_get_stderr__ ,(outputStream) — the interpreter's standard error."""
    _prim_return(vp, [_std_stream(2, "w")])


def _check_stream(vp, on_error, name, stream, mode=None):
    """Check that stream is an open Stream (of the given mode, if any).
    Invokes onError and returns False if not."""
    if not isinstance(stream, Stream) or (mode and stream.mode != mode):
        expected = {"r": "input Stream", "w": "output Stream"}.get(mode, "Stream")
        _prim_error(vp, on_error, f"{name}: expected {expected}, got {value_type_name(stream)}")
        return False
    if stream.closed:
        _prim_error(vp, on_error, f"{name}: closed {stream.kind()}")
        return False
    return True


def prim_OS_read(vp, gvenv):
    """__OS_read__ onError inputStream ,(String)
    Non-blocking read from inputStream (up to 4096 bytes).
      "..."  — data read (may be a partial line; includes trailing newline if full line)
      ""     — no data available yet (writer still open)
      null   — EOF (writer closed)
    On error, calls onError with an error message string.
    """
    olist = vp["olist"]
    if len(olist) < 2:
        raise VProcError("__OS_read__: missing argument(s)")
    on_error = olist.pop(0)
    stream   = olist.pop(0)
    if not _check_stream(vp, on_error, "__OS_read__", stream, "r"): return
    try:
        # Check for data with select instead of setting O_NONBLOCK: the flag
        # belongs to the open pipe, which a child process may share as its
        # standard input.
        readable, _, _ = select.select([stream.fd], [], [], 0)
        if not readable:
            _prim_return(vp, [string_value("")])                  # no data yet
            return
        data = os.read(stream.fd, 4096)
    except OSError as e:
        _prim_error(vp, on_error, f"__OS_read__: {e}")
        return
    if data == b"":
        rest = stream.decoder.decode(b"", final=True)         # incomplete character at EOF
        _prim_return(vp, [string_value(rest) if rest else NULL])    # EOF
    else:
        # "" if the data ends inside a character and nothing else was read
        _prim_return(vp, [string_value(stream.decoder.decode(data))])


def prim_OS_write(vp, gvenv):
    """__OS_write__ onError outputStream String ,()
    Write String to outputStream. No newline is appended.
    On success, resumes LCont with an empty OList.
    On error, calls onError with an error message string.
    """
    olist = vp["olist"]
    if len(olist) < 3:
        raise VProcError("__OS_write__: missing argument(s)")
    on_error = olist.pop(0)
    stream   = olist.pop(0)
    val      = olist.pop(0)
    if not _check_stream(vp, on_error, "__OS_write__", stream, "w"): return
    data = _value_to_display(val).encode('utf-8')
    if stream.std:
        # Write out what __OS_print__ has buffered, so that the order is kept.
        sys.stdout.flush()
        sys.stderr.flush()
    try:
        while data:                     # os.write may write only part of data
            data = data[os.write(stream.fd, data):]
    except OSError as e:
        _prim_error(vp, on_error, f"__OS_write__: {e}")
        return
    _prim_return(vp, [])


def prim_OS_close(vp, gvenv):
    """__OS_close__ onError Stream ,()
    Close inputStream or outputStream.
    On success, resumes LCont with an empty OList.
    On error, calls onError with an error message string.
    """
    olist = vp["olist"]
    if len(olist) < 2:
        raise VProcError("__OS_close__: missing argument(s)")
    on_error = olist.pop(0)
    stream   = olist.pop(0)
    if not _check_stream(vp, on_error, "__OS_close__", stream): return
    try:
        stream.close()
    except OSError as e:
        _prim_error(vp, on_error, f"__OS_close__: {e}")
        return
    _prim_return(vp, [])


# ── OS File and Directory Primitives ──────────────────────────────────────────

# mode -> (os.open flags, Stream mode)
_OPEN_MODES = {
    "r": (os.O_RDONLY, "r"),
    "w": (os.O_WRONLY | os.O_CREAT | os.O_TRUNC, "w"),
    "a": (os.O_WRONLY | os.O_CREAT | os.O_APPEND, "w"),
}

def prim_OS_open(vp, gvenv):
    """__OS_open__ onError path mode ,(Stream)
    Open the file path (relative to the current VProc's directory). mode "r" gives
    an input Stream; "w" (create or truncate) and "a" (create or append)
    give an output Stream."""
    _os_open(vp, "__OS_open__", False)

def prim_OS_open_tracked(vp, gvenv):
    """__OS_open_tracked__ onError path mode Ref ,(Stream)
    __OS_open__, and in the same step, put the Stream in front of the LList in
    the Ref, so that a VProc killed between two steps never leaves a file open
    but not recorded."""
    _os_open(vp, "__OS_open_tracked__", True)

def _os_open(vp, name, tracked):
    olist = vp["olist"]
    n = 4 if tracked else 3
    if len(olist) < n: raise VProcError(f"{name}: missing argument(s)")
    on_error, path, mode = [olist.pop(0) for _ in range(3)]
    track = olist.pop(0) if tracked else None
    if tracked and not (isinstance(track, Ref) and (is_null_value(track.value) or isinstance(track.value, LList))):
        got = f"a Ref of {value_type_name(track.value)}" if isinstance(track, Ref) else value_type_name(track)
        _prim_error(vp, on_error, f"{name}: expected a Ref of an LList, got {got}")
        return
    for what, val in (("path", path), ("mode", mode)):
        if value_type_name(val) != "String":
            _prim_error(vp, on_error, f"{name}: expected String {what}, got {value_type_name(val)}")
            return
    path, mode = _value_to_display(path), _value_to_display(mode)
    if mode not in _OPEN_MODES:
        _prim_error(vp, on_error, f"{name}: invalid mode: \"{mode}\"")
        return
    flags, stream_mode = _OPEN_MODES[mode]
    try:
        fd = os.open(_vproc_path(vp, path), flags, 0o666)
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            os.close(fd)
            raise IsADirectoryError(errno.EISDIR, os.strerror(errno.EISDIR))
    except OSError as e:
        _prim_error(vp, on_error, f"{name}: {e.strerror}: {path}")
        return
    stream = Stream(fd, stream_mode)
    if tracked:
        track.value = LList(stream, track.value)
        SCHEDULER.ref_changed = True
    _prim_return(vp, [stream])

def prim_OS_chdir(vp, gvenv):
    """__OS_chdir__ onError path ,()
    Change the current directory of the current VProc. The interpreter's own
    current directory and other VProcs' do not change."""
    name  = "__OS_chdir__"
    olist = vp["olist"]
    if len(olist) < 2: raise VProcError(f"{name}: missing argument(s)")
    on_error = olist.pop(0)
    path     = olist.pop(0)
    if value_type_name(path) != "String":
        _prim_error(vp, on_error, f"{name}: expected String path, got {value_type_name(path)}")
        return
    path = _value_to_display(path)
    try:
        target = _vproc_path(vp, path)
        st = os.stat(target)
        if not stat.S_ISDIR(st.st_mode):
            raise NotADirectoryError(errno.ENOTDIR, os.strerror(errno.ENOTDIR))
        if not os.access(target, os.X_OK):
            raise PermissionError(errno.EACCES, os.strerror(errno.EACCES))
    except OSError as e:
        _prim_error(vp, on_error, f"{name}: {e.strerror}: {path}")
        return
    # The real path, as os.getcwd() would give after os.chdir()
    vp.cwd = os.path.realpath(target)
    _prim_return(vp, [])

def prim_OS_getcwd(vp, gvenv):
    """__OS_getcwd__ ,(String) — the absolute path of the current VProc's directory."""
    _prim_return(vp, [string_value(vp.cwd)])

def prim_OS_realpath(vp, gvenv):
    """__OS_realpath__ onError path ,(String)
    The absolute path of path (relative to the current VProc's directory) with
    "..", "." and symbolic links resolved. A missing path goes to onError."""
    name  = "__OS_realpath__"
    olist = vp["olist"]
    if len(olist) < 2: raise VProcError(f"{name}: missing argument(s)")
    on_error = olist.pop(0)
    path     = olist.pop(0)
    if value_type_name(path) != "String":
        _prim_error(vp, on_error, f"{name}: expected String path, got {value_type_name(path)}")
        return
    path = _value_to_display(path)
    try:
        # realpath() has no strict mode before Python 3.10: check the path first
        target = _vproc_path(vp, path)
        os.stat(target)
        real = os.path.realpath(target)
    except OSError as e:
        _prim_error(vp, on_error, f"{name}: {e.strerror}: {path}")
        return
    _prim_return(vp, [string_value(real)])


def prim_OS_listdir(vp, gvenv):
    """__OS_listdir__ onError path ,(names)
    The names in the directory path (relative to the current VProc's
    directory), without "." and "..", as an LList of Strings in code point
    order. A path that is missing or not a directory goes to onError."""
    name  = "__OS_listdir__"
    olist = vp["olist"]
    if len(olist) < 2: raise VProcError(f"{name}: missing argument(s)")
    on_error = olist.pop(0)
    path     = olist.pop(0)
    if value_type_name(path) != "String":
        _prim_error(vp, on_error, f"{name}: expected String path, got {value_type_name(path)}")
        return
    path = _value_to_display(path)
    try:
        names = sorted(os.listdir(_vproc_path(vp, path)))
    except OSError as e:
        _prim_error(vp, on_error, f"{name}: {e.strerror}: {path}")
        return
    result = NULL
    for n in reversed(names):
        result = LList(string_value(n), result)
    _prim_return(vp, [result])


# ── Number Primitives ─────────────────────────────────────────────────────────

# Optional sign, digits with an optional fraction, optional exponent (ASCII only)
_NUMBER_RE = re.compile(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?')

def _check_number(name, val):
    if not isinstance(val, Number):
        raise VProcError(f"{name}: expected Number, got {value_type_name(val)}")

def prim_Number_fromString(vp, gvenv):
    """__Number_fromString__ onError String ,(Number)"""
    olist = vp["olist"]
    if len(olist) < 2:
        raise VProcError("__Number_fromString__: missing argument(s)")
    on_error = olist.pop(0)
    val      = olist.pop(0)
    if value_type_name(val) != "String":
        _prim_error(vp, on_error, f"__Number_fromString__: expected String, got {value_type_name(val)}")
        return
    s = _value_to_display(val)
    if not _NUMBER_RE.fullmatch(s):
        _prim_error(vp, on_error, f"__Number_fromString__: invalid number: \"{s}\"")
        return
    n = float(s)
    if math.isinf(n):
        _prim_error(vp, on_error, f"__Number_fromString__: out of range: \"{s}\"")
        return
    _prim_return(vp, [Number(n)])

def prim_Number_toString(vp, gvenv):
    """__Number_toString__ Number ,(String)"""
    olist = vp["olist"]
    if not olist: raise VProcError("__Number_toString__: missing argument")
    val = olist.pop(0)
    _check_number("__Number_toString__", val)
    _prim_return(vp, [string_value(number_to_str(val.value))])

def prim_Number_is_zero(vp, gvenv):
    """__Number_is_zero__ Number ,(Boolean)"""
    olist = vp["olist"]
    if not olist: raise VProcError("__Number_is_zero__: missing argument")
    val = olist.pop(0)
    _check_number("__Number_is_zero__", val)
    _prim_return(vp, [TRUE_CLOSURE if val.value == 0 else FALSE_CLOSURE])

def prim_Number_is_positive(vp, gvenv):
    """__Number_is_positive__ Number ,(Boolean)"""
    olist = vp["olist"]
    if not olist: raise VProcError("__Number_is_positive__: missing argument")
    val = olist.pop(0)
    _check_number("__Number_is_positive__", val)
    _prim_return(vp, [TRUE_CLOSURE if val.value > 0 else FALSE_CLOSURE])

def prim_Number_is_negative(vp, gvenv):
    """__Number_is_negative__ Number ,(Boolean)"""
    olist = vp["olist"]
    if not olist: raise VProcError("__Number_is_negative__: missing argument")
    val = olist.pop(0)
    _check_number("__Number_is_negative__", val)
    _prim_return(vp, [TRUE_CLOSURE if val.value < 0 else FALSE_CLOSURE])

def prim_Number_is_negative_zero(vp, gvenv):
    """__Number_is_negative_zero__ Number ,(Boolean)"""
    olist = vp["olist"]
    if not olist: raise VProcError("__Number_is_negative_zero__: missing argument")
    val = olist.pop(0)
    _check_number("__Number_is_negative_zero__", val)
    neg_zero = val.value == 0 and math.copysign(1.0, val.value) < 0
    _prim_return(vp, [TRUE_CLOSURE if neg_zero else FALSE_CLOSURE])

def _prim_binop(vp, name, op):
    olist = vp["olist"]
    if len(olist) < 2: raise VProcError(f"{name}: missing argument(s)")
    a = olist.pop(0)
    b = olist.pop(0)
    _check_number(name, a)
    _check_number(name, b)
    _prim_return(vp, [Number(op(a.value, b.value))])

def prim_Number_add(vp, gvenv):
    """__Number_add__ Number Number ,(Number)"""
    _prim_binop(vp, "__Number_add__", lambda a, b: a + b)

def prim_Number_subtract(vp, gvenv):
    """__Number_subtract__ Number Number ,(Number)"""
    _prim_binop(vp, "__Number_subtract__", lambda a, b: a - b)

def prim_Number_multiply(vp, gvenv):
    """__Number_multiply__ Number Number ,(Number)"""
    _prim_binop(vp, "__Number_multiply__", lambda a, b: a * b)

def prim_Number_divide(vp, gvenv):
    """__Number_divide__ onError Number Number ,(Number)"""
    olist = vp["olist"]
    if len(olist) < 3: raise VProcError("__Number_divide__: missing argument(s)")
    on_error = olist.pop(0)
    a = olist.pop(0)
    b = olist.pop(0)
    _check_number("__Number_divide__", a)
    _check_number("__Number_divide__", b)
    if b.value == 0:
        _prim_error(vp, on_error, "__Number_divide__: division by zero")
        return
    _prim_return(vp, [Number(a.value / b.value)])

def prim_Number_remainder(vp, gvenv):
    """__Number_remainder__ onError Number Number ,(Number): fmod of C (% of JavaScript), exact"""
    olist = vp["olist"]
    if len(olist) < 3: raise VProcError("__Number_remainder__: missing argument(s)")
    on_error = olist.pop(0)
    a = olist.pop(0)
    b = olist.pop(0)
    _check_number("__Number_remainder__", a)
    _check_number("__Number_remainder__", b)
    if b.value == 0:
        _prim_error(vp, on_error, "__Number_remainder__: division by zero")
        return
    x, y = a.value, b.value
    # math.fmod raises for an infinite x; a NaN gives NaN; a finite x and an infinite y give x (as f64 % in Rust)
    if math.isinf(x) or math.isnan(x) or math.isnan(y):
        r = math.nan
    elif math.isinf(y):
        r = x
    else:
        r = math.fmod(x, y)
    _prim_return(vp, [Number(r)])

def prim_Number_sqrt(vp, gvenv):
    """__Number_sqrt__ onError Number ,(Number)"""
    olist = vp["olist"]
    if len(olist) < 2: raise VProcError("__Number_sqrt__: missing argument(s)")
    on_error = olist.pop(0)
    val = olist.pop(0)
    _check_number("__Number_sqrt__", val)
    if val.value < 0:
        _prim_error(vp, on_error, "__Number_sqrt__: square root of a negative number")
        return
    _prim_return(vp, [Number(math.sqrt(val.value) if val.value == val.value else val.value)])

def prim_Number_floor(vp, gvenv):
    """__Number_floor__ Number ,(Number)"""
    olist = vp["olist"]
    if not olist: raise VProcError("__Number_floor__: missing argument")
    val = olist.pop(0)
    _check_number("__Number_floor__", val)
    x = val.value
    if math.isfinite(x):
        # a float, as the Rust VM gives (f64::floor): -0 stays -0 (__Number_is_negative_zero__)
        r = float(math.floor(x))
        x = math.copysign(0.0, x) if r == 0 else r
    _prim_return(vp, [Number(x)])


# ── CChain / CFrame Primitives ────────────────────────────────────────────────

def prim_CChain_get(vp, gvenv):
    """__CChain_get__ ,(CChain) — pass current CChain (LList) to LCont."""
    _prim_return(vp, [vp["cchain"]])


def prim_CChain_set(vp, gvenv):
    """__CChain_set__ CChain ,() — replace current CChain; invoke LCont directly."""
    olist = vp["olist"]
    if not olist:
        raise VProcError("__CChain_set__: missing argument")
    cc = olist.pop(0)
    if not (is_null_value(cc) or isinstance(cc, LList)):
        raise VProcError(f"__CChain_set__: expected CChain (LList or null), got {value_type_name(cc)}")
    vp["cchain"] = cc
    lc = vp["lcont"]
    vp["operator"] = lc if lc is not None else NULL
    vp["olist"]    = []
    vp["lcont"]    = None


def prim_CChain_push_CFrame(vp, gvenv):
    """__CChain_push_CFrame__ CFrame — push CFrame onto CChain; invoke LCont with no arg."""
    olist = vp["olist"]
    if not olist:
        raise VProcError("__CChain_push_CFrame__: missing argument")
    cf = olist.pop(0)
    if not isinstance(cf, CFrame):
        raise VProcError(f"__CChain_push_CFrame__: expected CFrame, got {value_type_name(cf)}")
    vp["cchain"] = cchain_push(vp["cchain"], cf)
    _prim_return(vp, [])


def prim_CChain_pop_CFrame(vp, gvenv):
    """__CChain_pop_CFrame__ ,(CFrame|null) — pop top CFrame; pass null if empty."""
    if cchain_is_empty(vp["cchain"]):
        _prim_return(vp, [NULL])
    else:
        cf, vp["cchain"] = cchain_pop(vp["cchain"])
        _prim_return(vp, [cf])


# __Cont_get__, __if_then_else__, __if__ and __unless__ are not primitives of core ConMa: their
# definitions are in include/core/control.se (built in in extended ConMa, the feature "control";
# docs/dev/FAST-PLAN-ja.md 4.6).


# ── LList Primitives ──────────────────────────────────────────────────────────

def prim_LList_cons(vp, gvenv):
    """__LList_cons__ head tail ,(newList)"""
    olist = vp["olist"]
    if len(olist) < 2:
        raise VProcError("__LList_cons__: missing argument(s)")
    head = olist.pop(0)
    tail = olist.pop(0)
    _prim_return(vp, [LList(head, tail)])


def prim_LList_uncons(vp, gvenv):
    """__LList_uncons__ onError list ,(head tail)"""
    olist = vp["olist"]
    if len(olist) < 2:
        raise VProcError("__LList_uncons__: missing argument(s)")
    on_error = olist.pop(0)
    lst      = olist.pop(0)
    if not isinstance(lst, LList):
        _prim_error(vp, on_error, f"__LList_uncons__: expected LList, got {value_type_name(lst)}")
        return
    _prim_return(vp, [lst.head, lst.tail])


def _llist_cells(name, lst):
    """The elements of a list that ends with null; raise for anything else."""
    items = []
    while isinstance(lst, LList):
        items.append(lst.head)
        lst = lst.tail
    if lst is not NULL:
        raise VProcError(f"{name}: expected LList, got {value_type_name(lst)}")
    return items

def prim_LList_append(vp, gvenv):
    """__LList_append__ a b ,(list) — the elements of a followed by b
    (b is not copied)."""
    olist = vp["olist"]
    if len(olist) < 2:
        raise VProcError("__LList_append__: missing argument(s)")
    a = olist.pop(0)
    b = olist.pop(0)
    lst = b
    for head in reversed(_llist_cells("__LList_append__", a)):
        lst = LList(head, lst)
    _prim_return(vp, [lst])

def prim_LList_length(vp, gvenv):
    """__LList_length__ list ,(Number)"""
    olist = vp["olist"]
    if len(olist) < 1:
        raise VProcError("__LList_length__: missing argument(s)")
    lst = olist.pop(0)
    _prim_return(vp, [Number(float(len(_llist_cells("__LList_length__", lst))))])


# ── Ref Primitives ────────────────────────────────────────────────────────────

def prim_Ref_new(vp, gvenv):
    """__Ref_new__ value ,(Ref)"""
    olist = vp["olist"]
    if not olist: raise VProcError("__Ref_new__: missing argument")
    _prim_return(vp, [Ref(olist.pop(0))])

def prim_Ref_get(vp, gvenv):
    """__Ref_get__ Ref ,(value)"""
    olist = vp["olist"]
    if not olist: raise VProcError("__Ref_get__: missing argument")
    ref = olist.pop(0)
    if not isinstance(ref, Ref):
        raise VProcError(f"__Ref_get__: expected Ref, got {value_type_name(ref)}")
    _prim_return(vp, [ref.value])

def prim_Ref_set(vp, gvenv):
    """__Ref_set__ Ref value ,()"""
    olist = vp["olist"]
    if len(olist) < 2: raise VProcError("__Ref_set__: missing argument(s)")
    ref   = olist.pop(0)
    value = olist.pop(0)
    if not isinstance(ref, Ref):
        raise VProcError(f"__Ref_set__: expected Ref, got {value_type_name(ref)}")
    ref.value = value
    SCHEDULER.ref_changed = True
    _prim_return(vp, [])


# ── PDict Primitives ──────────────────────────────────────────────────────────

def dict_key(v):
    """A hashable key that is equal for two values exactly when values_equal
    holds, or None for a value that is not equal even to itself (NaN)."""
    if isinstance(v, Number):
        return None if v.value != v.value else ("N", v.value)
    t = value_type_name(v)
    if t == "null":   return ("null",)
    if t == "String": return ("S", _value_to_display(v))
    return ("O", id(v))

def values_equal(a, b):
    """Key equality for PDict and Dict.
    Strings compare by content, Numbers by value and null equals null;
    any other value is equal only to itself."""
    ta, tb = value_type_name(a), value_type_name(b)
    if ta != tb: return False
    if ta == "null": return True
    if ta == "String": return _value_to_display(a) == _value_to_display(b)
    if ta == "Number": return a.value == b.value
    return a is b

def prim_PDict_put(vp, gvenv):
    """__PDict_put__ key value ,()"""
    olist = vp["olist"]
    if len(olist) < 2: raise VProcError("__PDict_put__: missing argument(s)")
    key   = olist.pop(0)
    value = olist.pop(0)
    pdict = vp["pdict"]
    for i, (k, _) in enumerate(pdict):
        if values_equal(k, key):
            pdict[i] = (k, value)
            break
    else:
        pdict.append((key, value))
    _prim_return(vp, [])

def prim_PDict_lookup_or(vp, gvenv):
    """__PDict_lookup_or__ key onMissing ,(value)

    If key is missing, onMissing is applied to key with the same LCont."""
    olist = vp["olist"]
    if len(olist) < 2: raise VProcError("__PDict_lookup_or__: missing argument(s)")
    key        = olist.pop(0)
    on_missing = olist.pop(0)
    for k, v in vp["pdict"]:
        if values_equal(k, key):
            _prim_return(vp, [v])
            return
    vp["operator"] = on_missing
    vp["olist"]    = [key]


# ── MSeq Primitives ───────────────────────────────────────────────────────────

def _mseq_args(vp, name, count):
    """Pop onError, an MSeq and count-2 more arguments.
    Returns (onError, mseq, rest), or None after invoking onError if the
    second argument is not an MSeq."""
    olist = vp["olist"]
    if len(olist) < count: raise VProcError(f"{name}: missing argument(s)")
    args = [olist.pop(0) for _ in range(count)]
    on_error, mseq, rest = args[0], args[1], args[2:]
    if not isinstance(mseq, MSeq):
        _prim_error(vp, on_error, f"{name}: expected MSeq, got {value_type_name(mseq)}")
        return None
    return on_error, mseq, rest

def prim_MSeq_new(vp, gvenv):
    """__MSeq_new__ ,(MSeq)"""
    _prim_return(vp, [MSeq()])

def prim_MSeq_is_empty(vp, gvenv):
    """__MSeq_is_empty__ onError mseq ,(Boolean)"""
    args = _mseq_args(vp, "__MSeq_is_empty__", 2)
    if args is None: return
    _, mseq, _ = args
    _prim_return(vp, [TRUE_CLOSURE if not mseq.items else FALSE_CLOSURE])

def prim_MSeq_uncons(vp, gvenv):
    """__MSeq_uncons__ onError mseq ,(head tail)

    tail is a new MSeq holding the remaining elements; it does not share
    storage with mseq."""
    args = _mseq_args(vp, "__MSeq_uncons__", 2)
    if args is None: return
    on_error, mseq, _ = args
    if not mseq.items:
        _prim_error(vp, on_error, "__MSeq_uncons__: empty MSeq")
        return
    _prim_return(vp, [mseq.items[0], MSeq(mseq.items[1:])])

def prim_MSeq_set_head(vp, gvenv):
    """__MSeq_set_head__ onError mseq value ,()"""
    args = _mseq_args(vp, "__MSeq_set_head__", 3)
    if args is None: return
    on_error, mseq, (value,) = args
    if not mseq.items:
        _prim_error(vp, on_error, "__MSeq_set_head__: empty MSeq")
        return
    mseq.items[0] = value
    _prim_return(vp, [])

def prim_MSeq_append(vp, gvenv):
    """__MSeq_append__ onError mseq value ,()"""
    args = _mseq_args(vp, "__MSeq_append__", 3)
    if args is None: return
    _, mseq, (value,) = args
    mseq.items.append(value)
    _prim_return(vp, [])


# ── Dict Primitives ───────────────────────────────────────────────────────────

def _dict_args(vp, name, count):
    """Pop a Dict and count-1 more arguments; raise if the first is not a Dict."""
    olist = vp["olist"]
    if len(olist) < count: raise VProcError(f"{name}: missing argument(s)")
    args = [olist.pop(0) for _ in range(count)]
    if not isinstance(args[0], Dict):
        raise VProcError(f"{name}: expected Dict, got {value_type_name(args[0])}")
    return args

def prim_Dict_new(vp, gvenv):
    """__Dict_new__ ,(Dict)"""
    _prim_return(vp, [Dict()])

def prim_Dict_put(vp, gvenv):
    """__Dict_put__ Dict key value ,()"""
    d, key, value = _dict_args(vp, "__Dict_put__", 3)
    i = d.find(key)
    if i < 0: d.append(key, value)
    else:     d.entries[i] = (d.entries[i][0], value)
    _prim_return(vp, [])

def prim_Dict_lookup_or(vp, gvenv):
    """__Dict_lookup_or__ Dict key onMissing ,(value)

    If key is missing, onMissing is applied to key with the same LCont."""
    d, key, on_missing = _dict_args(vp, "__Dict_lookup_or__", 3)
    i = d.find(key)
    if i >= 0:
        _prim_return(vp, [d.entries[i][1]])
        return
    vp["operator"] = on_missing
    vp["olist"]    = [key]

def prim_Dict_remove(vp, gvenv):
    """__Dict_remove__ Dict key ,()"""
    d, key = _dict_args(vp, "__Dict_remove__", 2)
    i = d.find(key)
    if i >= 0: d.remove(i)
    _prim_return(vp, [])

def prim_Dict_copy(vp, gvenv):
    """__Dict_copy__ Dict ,(Dict) — a new Dict with the same keys and values,
    in the same order."""
    (d,) = _dict_args(vp, "__Dict_copy__", 1)
    c = Dict()
    c.entries = list(d.entries)
    c.index   = dict(d.index)
    _prim_return(vp, [c])

def prim_Dict_keys(vp, gvenv):
    """__Dict_keys__ Dict ,(Seq) — the keys in insertion order."""
    (d,) = _dict_args(vp, "__Dict_keys__", 1)
    _prim_return(vp, [SeqClosure([k for k, _ in d.entries], None, [])])


# ── String Primitives ─────────────────────────────────────────────────────────

def _string_args(vp, name, count):
    """Pop count Strings and return their text (escapes processed);
    raise if any argument is not a String. Indices count code points."""
    olist = vp["olist"]
    if len(olist) < count: raise VProcError(f"{name}: missing argument(s)")
    args = [olist.pop(0) for _ in range(count)]
    for a in args:
        if value_type_name(a) != "String":
            raise VProcError(f"{name}: expected String, got {value_type_name(a)}")
    return [_value_to_display(a) for a in args]

def prim_String_length(vp, gvenv):
    """__String_length__ String ,(Number)"""
    (s,) = _string_args(vp, "__String_length__", 1)
    _prim_return(vp, [Number(float(len(s)))])

def prim_String_concat(vp, gvenv):
    """__String_concat__ aString bString ,(String)"""
    a, b = _string_args(vp, "__String_concat__", 2)
    _prim_return(vp, [string_value(a + b)])

def prim_String_equal(vp, gvenv):
    """__String_equal__ aString bString ,(Boolean)"""
    a, b = _string_args(vp, "__String_equal__", 2)
    _prim_return(vp, [TRUE_CLOSURE if a == b else FALSE_CLOSURE])

def prim_String_substring(vp, gvenv):
    """__String_substring__ onError String start end ,(String)

    The code points from start up to, but not including, end. start and end
    must be integers with 0 <= start <= end <= length, or onError is invoked."""
    name  = "__String_substring__"
    olist = vp["olist"]
    if len(olist) < 4: raise VProcError(f"{name}: missing argument(s)")
    on_error = olist.pop(0)
    (s,) = _string_args(vp, name, 1)
    start = olist.pop(0)
    end   = olist.pop(0)
    _check_number(name, start)
    _check_number(name, end)
    for x in (start.value, end.value):
        if not (math.isfinite(x) and x == int(x)):
            _prim_error(vp, on_error, f"{name}: not an integer index: {number_to_str(x)}")
            return
    i, j = int(start.value), int(end.value)
    if not (0 <= i <= j <= len(s)):
        _prim_error(vp, on_error,
                    f"{name}: index out of range: {i} {j} (length {len(s)})")
        return
    _prim_return(vp, [string_value(s[i:j])])

def prim_String_find(vp, gvenv):
    """__String_find__ onError String pattern start ,(index)

    The position of the first occurrence of pattern in String at or after
    position start, or null if there is none. An empty pattern is found at
    start. start must be an integer with 0 <= start <= length, or onError is
    invoked."""
    name  = "__String_find__"
    olist = vp["olist"]
    if len(olist) < 4: raise VProcError(f"{name}: missing argument(s)")
    on_error = olist.pop(0)
    (s, pattern) = _string_args(vp, name, 2)
    start = olist.pop(0)
    _check_number(name, start)
    x = start.value
    if not (math.isfinite(x) and x == int(x)):
        _prim_error(vp, on_error, f"{name}: not an integer index: {number_to_str(x)}")
        return
    i = int(x)
    if not (0 <= i <= len(s)):
        _prim_error(vp, on_error, f"{name}: index out of range: {i} (length {len(s)})")
        return
    found = s.find(pattern, i)
    _prim_return(vp, [NULL if found < 0 else Number(float(found))])

def prim_String_find_any(vp, gvenv):
    """__String_find_any__ onError String chars start ,(index)

    The position of the first character at or after position start that is
    one of the characters of chars, or null if there is none. start is
    checked as in __String_find__."""
    name  = "__String_find_any__"
    olist = vp["olist"]
    if len(olist) < 4: raise VProcError(f"{name}: missing argument(s)")
    on_error = olist.pop(0)
    (s, chars) = _string_args(vp, name, 2)
    start = olist.pop(0)
    _check_number(name, start)
    x = start.value
    if not (math.isfinite(x) and x == int(x)):
        _prim_error(vp, on_error, f"{name}: not an integer index: {number_to_str(x)}")
        return
    i = int(x)
    if not (0 <= i <= len(s)):
        _prim_error(vp, on_error, f"{name}: index out of range: {i} (length {len(s)})")
        return
    found = next((j for j in range(i, len(s)) if s[j] in chars), None)
    _prim_return(vp, [NULL if found is None else Number(float(found))])

def prim_String_strip_suffix(vp, gvenv):
    """__String_strip_suffix__ String suffix ,(String) — String without suffix
    at its end, or String itself if it does not end with suffix."""
    name  = "__String_strip_suffix__"
    olist = vp["olist"]
    if len(olist) < 2: raise VProcError(f"{name}: missing argument(s)")
    original = olist[0]
    (s, suffix) = _string_args(vp, name, 2)
    if suffix and s.endswith(suffix):
        _prim_return(vp, [string_value(s[:-len(suffix)])])
    else:
        _prim_return(vp, [original])

_SEXP_DELIMITERS = ('', ' ', '\t', '\n', '\r', '(', ')', '"')
_SEXP_ESCAPES = {'n': '\n', 't': '\t', 'r': '\r'}

class _SexpError(Exception):
    def __init__(self, msg, i):
        super().__init__(msg)
        self.msg, self.i = msg, i

def _sexp_char(text, i):
    return text[i] if 0 <= i < len(text) else ''

def _sexp_skip(text, i):
    while _sexp_char(text, i) in (' ', '\t', '\n', '\r') and _sexp_char(text, i) != '':
        i += 1
    return i

def _sexp_atom(text, i):
    """Read a string or a symbol at i (not a list); return it and the next position."""
    ch = _sexp_char(text, i)
    if ch == '"':
        out = []
        i += 1
        while True:
            ch = _sexp_char(text, i)
            if ch == '':
                raise _SexpError("unterminated string", i)
            if ch == '"':
                return string_value(''.join(out)), i + 1
            if ch == '\\':
                e = _sexp_char(text, i + 1)
                if e == '':
                    raise _SexpError("unterminated string", i + 1)
                out.append(_SEXP_ESCAPES.get(e, e))
                i += 2
            else:
                out.append(ch)
                i += 1
    if ch in _SEXP_DELIMITERS:
        raise _SexpError("expected a value", i)
    start = i
    while _sexp_char(text, i) not in _SEXP_DELIMITERS:
        i += 1
    symbol = text[start:i]
    if '0' <= symbol[0] <= '9':
        if not _NUMBER_RE.fullmatch(symbol) or math.isinf(float(symbol)):
            raise _SexpError("invalid number", start)
        return Number(float(symbol)), i
    return string_value(symbol), i

def _sexp_value(text, i):
    """Read one value at i; return the value and the next position. Lists are
    read with an explicit stack, so deep nesting does not hit Python's
    recursion limit."""
    stack = []                  # the items of the lists being read, outermost first
    while True:
        i = _sexp_skip(text, i)
        ch = _sexp_char(text, i)
        if ch == '(':
            stack.append([])
            i += 1
            continue
        if stack and ch == ')':
            items = stack.pop()
            i += 1
            value = NULL
            for item in reversed(items):
                value = LList(item, value)
        elif stack and ch == '':
            raise _SexpError("unterminated list", i)
        else:
            value, i = _sexp_atom(text, i)
        if not stack:
            return value, i
        stack[-1].append(value)

def prim_Sexp_read(vp, gvenv):
    """__Sexp_read__ onError String ,(value)
    Read the String as one S-expression: a list becomes an LList (the empty
    list null), a string in double quotes a String (with the escapes \\",
    \\\\, \\n, \\t and \\r), a symbol that starts with a digit a Number, and
    any other symbol a String. Spaces and newlines may surround it. A
    malformed S-expression goes to onError with "<message> at column <n>"."""
    name  = "__Sexp_read__"
    olist = vp["olist"]
    if len(olist) < 2: raise VProcError(f"{name}: missing argument(s)")
    on_error = olist.pop(0)
    (text,) = _string_args(vp, name, 1)
    try:
        value, i = _sexp_value(text, 0)
        i = _sexp_skip(text, i)
        if i != len(text):
            raise _SexpError("unexpected characters after an S-expression", i)
    except _SexpError as e:
        _prim_error(vp, on_error, f"{e.msg} at column {e.i + 1}")
        return
    _prim_return(vp, [value])

def prim_String_toCode(vp, gvenv):
    """__String_toCode__ onError String ,(Number)
    The code point of a String of one character, or onError."""
    name  = "__String_toCode__"
    olist = vp["olist"]
    if len(olist) < 2: raise VProcError(f"{name}: missing argument(s)")
    on_error = olist.pop(0)
    (s,) = _string_args(vp, name, 1)
    if len(s) != 1:
        _prim_error(vp, on_error, f"{name}: expected one character, got length {len(s)}")
        return
    _prim_return(vp, [Number(float(ord(s)))])

def prim_String_fromCode(vp, gvenv):
    """__String_fromCode__ onError Number ,(String)
    The String of one character with the code point Number. A Number that is
    not an integer in 0..0x10FFFF, or is a surrogate (0xD800..0xDFFF), goes to
    onError."""
    name  = "__String_fromCode__"
    olist = vp["olist"]
    if len(olist) < 2: raise VProcError(f"{name}: missing argument(s)")
    on_error = olist.pop(0)
    code = olist.pop(0)
    _check_number(name, code)
    x = code.value
    if not (math.isfinite(x) and x == int(x)
            and 0 <= x <= 0x10FFFF and not 0xD800 <= x <= 0xDFFF):
        _prim_error(vp, on_error, f"{name}: not a code point: {number_to_str(x)}")
        return
    _prim_return(vp, [string_value(chr(int(x)))])


# ── Scheduler ─────────────────────────────────────────────────────────────────

POLL_INTERVAL = 64   # steps between checks of the OS while some VProc is ready

MASK64 = (1 << 64) - 1

class SplitMix64:
    """The pseudo-random numbers of CONMA_SEED (the same as in vm/src/sched.rs)."""
    def __init__(self, seed): self.state = seed & MASK64
    def below(self, n):
        """A number in 0 .. n-1."""
        self.state = (self.state + 0x9E3779B97F4A7C15) & MASK64
        z = self.state
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK64
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK64
        return (z ^ (z >> 31)) % n

def seed_from_env():
    """The SplitMix64 of CONMA_SEED, or None when it is not set."""
    text = os.environ.get("CONMA_SEED", "")
    if text == "": return None
    if not text.isdigit() or int(text) > MASK64:
        print(f"Error: CONMA_SEED must be a number from 0 to {MASK64}: {text!r}", file=sys.stderr)
        sys.exit(2)
    return SplitMix64(int(text))

class Scheduler:
    """Round-robin scheduler. Each scheduling step runs one Operator
    application of the VProc at the front of the ready queue."""
    def __init__(self):
        self.ready   = deque()   # VProcs waiting to run
        self.vprocs  = []        # every VProc, in creation order
        self.current = None      # the VProc running the current step
        self.steps   = 0         # number of steps run so far
        self.waiting = []        # (VProc, OSProc or Stream) waiting for the OS
        self.joining = []        # (VProc, VProc) waiting for another VProc to finish
        self.lazy    = []        # (VProc, Ref) waiting for another VProc to evaluate a LazyList
        self.changes = []        # (VProc, Ref, value) waiting for the value of a Ref to change
        # Whether a VProc may have finished, or a Ref may have changed, since
        # joining or changes was last checked: they are checked only then,
        # instead of on every step.
        self.finished_any = False
        self.main_failed = False      # the first VProc ended with an error
        self.ref_changed  = False
        self.wakeup  = None      # read end of the pipe that SIGCHLD writes to
        self.unpolled = 0        # steps since the OS was last checked for the waiting VProcs
        self.trapped  = False    # __OS_trap_interrupt__ was called: a signal can change a Ref
        self.rng      = None     # CONMA_SEED: choose the next VProc at random (run)
        # The calls of test.later (__Host_start__) by the virtual clock: the clock, the number of
        # the last call, and (deadline, number, write end of the pipe, Stream, result) of each call
        self.later_clock = 0.0
        self.later_calls = 0
        self.later_jobs  = []
        # The calls of time.sleep by the real clock: (when, write end of the pipe, Stream). They are
        # finished between two steps, so that a VProc sees the result written and the pipe closed at once
        self.timers = []

    def finish_timers(self):
        """Finish the calls of time.sleep whose time has come."""
        now = time.monotonic()
        due = [t for t in self.timers if t[0] <= now]
        if due:
            self.timers = [t for t in self.timers if t[0] > now]
            for _, w, stream in due:
                _host_done(w, stream, True, [])

    def finish_later(self):
        """Finish the call of test.later with the earliest deadline (then the first called), and move
        the virtual clock to its deadline (docs/dev/PLATFORM-PLAN-ja.md 3.4); False if there is none."""
        if not self.later_jobs:
            return False
        job = min(self.later_jobs, key=lambda j: (j[0], j[1]))
        self.later_jobs.remove(job)
        self.later_clock = job[0]
        _host_done(job[2], job[3], True, job[4])
        return True

    def _install_sigchld(self):
        """Make SIGCHLD write a byte to a pipe, so that select() wakes up
        when a child process exits."""
        if self.wakeup is not None: return
        r, w = os.pipe()
        os.set_blocking(r, False)
        os.set_blocking(w, False)
        signal.set_wakeup_fd(w)
        signal.signal(signal.SIGCHLD, lambda signum, frame: None)
        self.wakeup = r

    def wait(self, vp, target):
        """Make vp wait until the OSProc target exits, or the Stream target
        is readable (an input Stream) or writable (an output Stream). vp has already returned to its LCont; for an
        OSProc the exit code is given to it when it wakes up."""
        if isinstance(target, OSProc): self._install_sigchld()
        if vp.state == "ready": self.ready.remove(vp)
        vp.state = "waiting"
        self.waiting.append((vp, target))

    def join(self, vp, target):
        """Make vp wait until the VProc target has finished. vp has already
        returned to its LCont."""
        if vp.state == "ready": self.ready.remove(vp)
        vp.state = "waiting"
        self.joining.append((vp, target))

    def check_joining(self):
        """Wake the VProcs whose target VProc has finished."""
        still = []
        for vp, target in self.joining:
            if target.state == "finished":
                vp.state = "ready"
                self.ready.append(vp)
            else:
                still.append((vp, target))
        self.joining = still

    def wait_lazy(self, vp, ref):
        """Make vp wait until the LazyList ref is no longer being evaluated
        by another VProc. vp has not returned: it runs __LazyList_claim__
        again when it wakes up."""
        if vp.state == "ready": self.ready.remove(vp)
        vp.state = "waiting"
        self.lazy.append((vp, ref))

    def check_lazy(self):
        """Wake the VProcs whose LazyList has been evaluated, or whose
        evaluating VProc has finished or left the evaluation without
        evaluating it."""
        still = []
        for vp, ref in self.lazy:
            owner = ref.value
            if isinstance(owner, VProc) and owner.state != "finished" and not lazy_abandoned(ref):
                still.append((vp, ref))
            else:
                vp.state = "ready"
                self.ready.append(vp)
        self.lazy = still

    def wait_change(self, vp, ref, value):
        """Make vp wait until the value of ref is no longer value. vp has
        already returned to its LCont."""
        if vp.state == "ready": self.ready.remove(vp)
        vp.state = "waiting"
        self.changes.append((vp, ref, value))

    def check_changes(self):
        """Wake the VProcs whose Ref has changed."""
        still = []
        for vp, ref, value in self.changes:
            if same_value(ref.value, value):
                still.append((vp, ref, value))
            else:
                vp.state = "ready"
                self.ready.append(vp)
        self.changes = still

    def check_waiting(self, block):
        """Wake the VProcs whose OSProc has exited or whose Stream is
        readable (an input Stream) or writable (an output Stream). If block, sleep in select() until one of them can wake."""
        fds = [t.fd for _, t in self.waiting if isinstance(t, Stream) and not t.closed and t.mode == "r"]
        wfds = [t.fd for _, t in self.waiting if isinstance(t, Stream) and not t.closed and t.mode == "w"]
        if self.wakeup is not None: fds.append(self.wakeup)
        timeout = None if block else 0
        if block and self.timers:
            # a call of time.sleep that is not due yet: sleep no longer than until then
            timeout = max(0.0, min(t[0] for t in self.timers) - time.monotonic())
        if any(isinstance(t, Stream) and t.closed for _, t in self.waiting):
            timeout = 0                 # a closed Stream wakes its VProc at once
        if fds or wfds or timeout == 0:
            r, w, _ = select.select(fds, wfds, [], timeout)
            readable = set(r) | set(w)  # an fd is either read or written here
        else:
            readable = set()
        if self.wakeup in readable:
            try:
                while os.read(self.wakeup, 4096): pass
            except BlockingIOError:
                pass
        still = []
        for vp, target in self.waiting:
            if isinstance(target, OSProc):
                code = target.popen.poll()
                if code is None:
                    still.append((vp, target)); continue
                vp["olist"] = [Number(code)] + vp["olist"]
            elif not (target.closed or target.fd in readable):
                still.append((vp, target)); continue
            vp.state = "ready"
            self.ready.append(vp)
        self.waiting = still

    def add(self, vp):
        vp.state = "ready"
        self.vprocs.append(vp)
        self.ready.append(vp)

    def kill(self, vp):
        """Finish vp, wherever it is. If vp is evaluating a LazyList that it
        claimed, it finishes when it has evaluated all of them (kill_pending),
        so that the LazyLists stay readable; otherwise at once."""
        if vp.state == "finished": return
        if evaluating_lazy(vp):
            vp.kill_pending = True
            return
        self.kill_now(vp)

    def kill_now(self, vp):
        """Finish vp at once: remove it from the ready queue and from every
        list of waiting VProcs. A finished VProc is left as it is. The VProcs
        that wait for vp, or for a LazyList that vp holds, wake up as if vp
        had finished by itself."""
        if vp.state == "finished": return
        if vp.state == "ready": self.ready.remove(vp)
        self.waiting = [(v, t) for v, t in self.waiting if v is not vp]
        self.joining = [(v, t) for v, t in self.joining if v is not vp]
        self.lazy    = [(v, r) for v, r in self.lazy if v is not vp]
        self.changes = [(v, r, x) for v, r, x in self.changes if v is not vp]
        vp.state = "finished"
        self.finished_any = True

    def suspend(self, vp):
        """Block vp. A blocked or finished VProc is left as it is."""
        if vp.state == "ready":
            self.ready.remove(vp)
            vp.state = "blocked"
        elif vp.state == "running":
            vp.state = "blocked"         # not put back into the ready queue

    def resume(self, vp):
        """Make a blocked vp ready. Any other VProc is left as it is."""
        if vp.state == "blocked":
            vp.state = "ready"
            self.ready.append(vp)

    def run(self, on_step=None):
        """Run until every VProc has finished. on_step(vp) is called after
        each step. A VProc that raises VProcError is finished with an error
        message; the others keep running. Returns normally when every VProc
        has finished; exits with code 2 on deadlock."""
        self.rng = seed_from_env()
        while True:
            while self.ready and is_terminal(self.ready[0]):
                self.ready.popleft().state = "finished"
                self.finished_any = True
            if self.joining and self.finished_any:
                self.finished_any = False
                self.check_joining()
            if self.lazy:
                self.check_lazy()
            if self.changes and self.ref_changed:
                self.ref_changed = False
                self.check_changes()
            if self.waiting:
                if self.timers:
                    self.finish_timers()
                if not self.ready:
                    # Without a ready VProc, sleep in the OS instead of busy waiting.
                    # A call of test.later finishes first (the virtual clock moves),
                    # and the check does not sleep then: its reader may have gone.
                    self.unpolled = 0
                    self.check_waiting(block=not self.finish_later())
                    if not self.ready: continue
                elif self.unpolled >= POLL_INTERVAL:
                    # While other VProcs are ready, check the OS only every
                    # POLL_INTERVAL steps: select() and waitpid() on every step
                    # took about a third of the time of a busy pipe.
                    self.unpolled = 0
                    self.check_waiting(block=False)
                else:
                    self.unpolled += 1
            if not self.ready and self.trapped and self.changes:
                # A VProc may wait for the Ref of __OS_trap_interrupt__:
                # sleep until a signal arrives instead of reporting a deadlock.
                self.check_waiting(block=True)
                continue
            if not self.ready:
                # A VProc waiting for another VProc cannot wake up either.
                joining = [vp for vp, _ in self.joining + self.lazy] + [vp for vp, _, _ in self.changes]
                blocked = [vp for vp in self.vprocs if vp.state == "blocked" or vp in joining]
                if not blocked:
                    return
                ids = ", ".join(str(vp.serial) for vp in blocked)
                print(f"Deadlock: no VProc is ready; blocked VProc(s): {ids}", file=sys.stderr)
                sys.exit(2)
            if self.rng is not None and len(self.ready) > 1:
                # CONMA_SEED: move a VProc chosen at random to the front.
                i = self.rng.below(len(self.ready))
                if i > 0:
                    chosen = self.ready[i]
                    del self.ready[i]
                    self.ready.appendleft(chosen)
                if is_terminal(self.ready[0]):
                    continue        # the top of the loop finishes it
            vp = self.ready.popleft()
            if is_terminal(vp):
                # A VProc woken after the check at the top of the loop (its last
                # application was __VProc_wait__ or __Ref_wait_change__, which
                # return before waiting) has nothing left to do: it has finished.
                vp.state = "finished"
                self.finished_any = True
                continue
            vp.state = "running"
            self.current = vp
            try:
                step(vp, vp.get("gvenv"))
                self.steps += 1
                if on_step: on_step(vp)
            except VProcError as e:
                # The step number is the number of steps completed before the error.
                print(f"Error in VProc {vp.serial} at step {self.steps}: {format_error(e, vp.get('sinfo'))}", file=sys.stderr)
                if vp.serial == 1:
                    self.main_failed = True     # the exit code is 1 (vproc_run.py)
                self.steps += 1
                vp.state = "finished"
                self.finished_any = True
            finally:
                self.current = None
            if vp.kill_pending and vp.state != "finished" and not evaluating_lazy(vp):
                self.kill_now(vp)       # it left its LazyLists by a continuation
            if vp.state == "running":
                if is_terminal(vp):
                    vp.state = "finished"
                    self.finished_any = True
                else:
                    vp.state = "ready"
                    self.ready.append(vp)

SCHEDULER = Scheduler()


# ── Program loading ───────────────────────────────────────────────────────────

ROOT_DIR    = pathlib.Path(__file__).resolve().parents[2]      # the repository
BIN_DIR     = ROOT_DIR / "bin"
INCLUDE_DIR = ROOT_DIR / "include"

class LoadError(Exception): pass

def build_name_index(module_sexp):
    """Map each global name in a module to its GID."""
    index = {}
    for item in module_sexp[2:]:
        if not isinstance(item, list) or item[0] != "G": continue
        name = unquote(item[2]) if len(item) > 2 else None
        if name: index[name] = int(item[1])
    return index

def first_line(text):
    """The first line of the error output of a tool (stripped)."""
    lines = text.strip().splitlines()
    return lines[0].strip() if lines else ""

def load_program(source_file, cwd=None):
    """Run bin/includer and bin/resolver on source_file (relative to the
    directory cwd, the interpreter's if None) and load the result.
    Returns (module_sexp, gvenv).
    Raises LoadError if the file is missing or a tool fails."""
    if not os.path.isfile(os.path.join(cwd or os.getcwd(), source_file)):
        raise LoadError(f"file not found: {source_file}")
    try:
        inc = subprocess.run([str(BIN_DIR / "includer"), "--include", str(INCLUDE_DIR / "core"), "--include", str(INCLUDE_DIR), source_file],
                             capture_output=True, text=True, cwd=cwd)
    except OSError as e:
        raise LoadError(f"cannot run includer: {e}")
    if inc.returncode != 0:
        # the first line: the error itself (bin/includer then says which of its tools failed,
        # which the ConMa frontend, used by the Rust VM, does not)
        raise LoadError(f"includer failed: {first_line(inc.stderr)}")
    # Make file names in SInfo relative to the directory above the
    # repository, as test/resolver.sh does, so that logs do not depend on
    # where the repository is.
    ast = inc.stdout.replace(f'"{ROOT_DIR.parent}/', '"')
    try:
        res = subprocess.run([str(BIN_DIR / "resolver")], input=ast, capture_output=True, text=True)
    except OSError as e:
        raise LoadError(f"cannot run resolver: {e}")
    if res.returncode != 0:
        raise LoadError(f"resolver failed: {first_line(res.stderr)}")
    # a name used as a built-in of extended ConMa that include/core does not define (a file that does not
    # include pure.se): bin/to-core puts in its definition, so that the module is of core ConMa
    text = res.stdout
    if "(Uses " in text.split("\n", 1)[0]:
        try:
            con = subprocess.run([str(BIN_DIR / "to-core")], input=text, capture_output=True, text=True)
        except OSError as e:
            raise LoadError(f"cannot run to-core: {e}")
        if con.returncode != 0:
            raise LoadError(f"to-core failed: {first_line(con.stderr)}")
        text = con.stdout
    module_sexp = parse_sexp(text)
    return module_sexp, load_module(module_sexp)


# ── VProc Primitives ──────────────────────────────────────────────────────────

def _check_vproc(name, val):
    if not isinstance(val, VProc):
        raise VProcError(f"{name}: expected VProc, got {value_type_name(val)}")

def prim_VProc_current(vp, gvenv):
    """__VProc_current__ ,(VProc)"""
    _prim_return(vp, [vp])

def prim_VProc_suspend(vp, gvenv):
    """__VProc_suspend__ VProc ,()
    Suspending the current VProc blocks it; it continues with its LCont
    when resumed."""
    olist = vp["olist"]
    if not olist: raise VProcError("__VProc_suspend__: missing argument")
    target = olist.pop(0)
    _check_vproc("__VProc_suspend__", target)
    _prim_return(vp, [])
    SCHEDULER.suspend(target)

def prim_VProc_resume(vp, gvenv):
    """__VProc_resume__ VProc ,()"""
    olist = vp["olist"]
    if not olist: raise VProcError("__VProc_resume__: missing argument")
    target = olist.pop(0)
    _check_vproc("__VProc_resume__", target)
    _prim_return(vp, [])
    SCHEDULER.resume(target)

def prim_VProc_wait(vp, gvenv):
    """__VProc_wait__ onError VProc ,()
    The current VProc waits until VProc has finished, normally or with a
    runtime error. It returns at once if VProc has already finished."""
    name  = "__VProc_wait__"
    olist = vp["olist"]
    if len(olist) < 2: raise VProcError(f"{name}: missing argument(s)")
    on_error = olist.pop(0)
    target   = olist.pop(0)
    if not isinstance(target, VProc):
        _prim_error(vp, on_error, f"{name}: expected VProc, got {value_type_name(target)}")
        return
    if target is vp:
        _prim_error(vp, on_error, f"{name}: a VProc cannot wait for itself")
        return
    _prim_return(vp, [])
    if target.state != "finished":
        SCHEDULER.join(vp, target)

def prim_VProc_id(vp, gvenv):
    """__VProc_id__ VProc ,(Number)
    The number of the VProc: 1 for the first VProc, then 2, 3, ... in the
    order they are made. It is the number in traces and error messages."""
    olist = vp["olist"]
    if not olist: raise VProcError("__VProc_id__: missing argument")
    target = olist.pop(0)
    if not isinstance(target, VProc):
        raise VProcError(f"__VProc_id__: expected VProc, got {value_type_name(target)}")
    _prim_return(vp, [Number(target.serial)])

def prim_VProc_kill(vp, gvenv):
    """__VProc_kill__ VProc ,()
    Finishes VProc at once. If it is the current VProc, it stops after this
    primitive."""
    olist = vp["olist"]
    if not olist: raise VProcError("__VProc_kill__: missing argument")
    target = olist.pop(0)
    if not isinstance(target, VProc):
        raise VProcError(f"__VProc_kill__: expected VProc, got {value_type_name(target)}")
    _prim_return(vp, [])
    SCHEDULER.kill(target)

# ── LazyList Primitives ───────────────────────────────────────────────────────

# A LazyList that a VProc is evaluating holds that VProc as its value. The
# Ref also keeps lazy_chain, the CChain of the VProc when it claimed the
# LazyList (HELD for __LazyList_hold__), and lazy_thunk, the thunk.
HELD = object()

def lazy_abandoned(ref):
    """True if the VProc that claimed the LazyList ref has left its
    evaluation: the CChain at the claim is no longer the bottom of its
    CChain, because a continuation took it out of the thunk. A LazyList
    made by __LazyList_hold__ is never abandoned."""
    chain = ref.lazy_chain
    if chain is HELD: return False
    node = ref.value["cchain"]
    while node is not chain:
        if is_null_value(node): return True
        node = node.tail
    return False

def evaluating_lazy(vp):
    """True if vp is evaluating a LazyList that it claimed and has not left
    (a LazyList made by __LazyList_hold__ does not count). Forgets the
    LazyLists that vp no longer evaluates."""
    vp.claims = [r for r in vp.claims
                 if r.value is vp and getattr(r, "lazy_chain", HELD) is not HELD
                 and not lazy_abandoned(r)]
    return bool(vp.claims)

def prim_LazyList_claim(vp, gvenv):
    """__LazyList_claim__ onError LazyList ,(thunk cell)
    A LazyList is a Ref whose value is a thunk (a Closure), null, an LList
    cell, or the VProc that is evaluating it. In one step: a thunk is
    replaced with the current VProc and returned with a null cell; an
    evaluated LazyList returns a null thunk and its cell; a LazyList that
    another VProc is evaluating makes the current VProc wait and run this
    primitive again when that VProc has set the cell, finished, or left
    the evaluation. A LazyList whose evaluating VProc has left the
    evaluation is claimed again, and its thunk is returned again."""
    name  = "__LazyList_claim__"
    olist = vp["olist"]
    if len(olist) < 2: raise VProcError(f"{name}: missing argument(s)")
    on_error, lazy = olist[0], olist[1]
    if not isinstance(lazy, Ref):
        del olist[:2]
        _prim_error(vp, on_error, f"{name}: expected LazyList, got {value_type_name(lazy)}")
        return
    value = lazy.value
    if isinstance(value, VProc):
        if value.state == "finished":
            del olist[:2]
            _prim_error(vp, on_error, f"{name}: VProc {value.serial} finished without evaluating the LazyList")
            return
        if not lazy_abandoned(lazy):
            if value is vp:
                del olist[:2]
                if lazy.lazy_chain is HELD:
                    _prim_error(vp, on_error, f"{name}: the LazyList has no value yet and is held by this VProc")
                else:
                    _prim_error(vp, on_error, f"{name}: the LazyList depends on itself")
            else:
                SCHEDULER.wait_lazy(vp, lazy)   # the Operator and OList stay for the retry
            return
        value = lazy.lazy_thunk
    del olist[:2]
    if value_type_name(value) == "Closure":
        lazy.value      = vp
        lazy.lazy_chain = vp["cchain"]
        lazy.lazy_thunk = value
        # Keep only the LazyLists vp still evaluates, so that claims does not
        # keep evaluated LazyLists (and the lines in them) alive.
        vp.claims = [r for r in vp.claims if r.value is vp]
        vp.claims.append(lazy)
        _prim_return(vp, [value, NULL])
    elif is_null_value(value) or isinstance(value, LList):
        _prim_return(vp, [NULL, value])
    else:
        _prim_error(vp, on_error, f"{name}: expected LazyList, got a Ref of {value_type_name(value)}")

def prim_LazyList_hold(vp, gvenv):
    """__LazyList_hold__ ,(LazyList)
    Returns a new LazyList that has no value yet and is held by the current
    VProc until it sets the cell with __LazyList_publish__. Unlike a claimed
    LazyList, it stays held wherever the VProc goes; other VProcs that
    evaluate it wait, and get onError if the VProc finishes first."""
    lazy = Ref(vp)
    lazy.lazy_chain = HELD
    lazy.lazy_thunk = NULL
    _prim_return(vp, [lazy])

def prim_LazyList_publish(vp, gvenv):
    """__LazyList_publish__ LazyList cell ,()
    Sets the cell (null or an LList) of a LazyList that the current VProc
    has claimed or holds. The VProcs waiting for it wake up at the next step."""
    name  = "__LazyList_publish__"
    olist = vp["olist"]
    if len(olist) < 2: raise VProcError(f"{name}: missing argument(s)")
    lazy = olist.pop(0)
    cell = olist.pop(0)
    if not isinstance(lazy, Ref):
        raise VProcError(f"{name}: expected LazyList, got {value_type_name(lazy)}")
    if lazy.value is not vp:
        raise VProcError(f"{name}: the LazyList is not being evaluated by this VProc")
    if not (is_null_value(cell) or isinstance(cell, LList)):
        raise VProcError(f"{name}: expected null or LList, got {value_type_name(cell)}")
    lazy.value = cell
    SCHEDULER.ref_changed = True
    del lazy.lazy_chain, lazy.lazy_thunk
    vp.claims = [r for r in vp.claims if r is not lazy]
    _prim_return(vp, [])
    if vp.kill_pending and not evaluating_lazy(vp):
        SCHEDULER.kill_now(vp)      # a delayed __VProc_kill__

def prim_Ref_wait_change(vp, gvenv):
    """__Ref_wait_change__ Ref value ,()
    The current VProc waits until the value of Ref is not value (the same
    object). It returns at once if the value is already another one."""
    name  = "__Ref_wait_change__"
    olist = vp["olist"]
    if len(olist) < 2: raise VProcError(f"{name}: missing argument(s)")
    ref   = olist.pop(0)
    value = olist.pop(0)
    if not isinstance(ref, Ref):
        raise VProcError(f"{name}: expected Ref, got {value_type_name(ref)}")
    _prim_return(vp, [])
    if same_value(ref.value, value):
        SCHEDULER.wait_change(vp, ref, value)

def prim_VProc_spawn(vp, gvenv):
    """__VProc_spawn__ onError entryPoint sourceFileName errorSink argumentSeq inputSeq outputSink ,(VProc)

    Loads sourceFileName as a new program and starts a VProc that applies
    its global function entryPoint to errorSink argumentSeq inputSeq
    outputSink. If the file is missing, includer or resolver fails, or
    entryPoint is not defined, onError is applied to an error message."""
    olist = vp["olist"]
    if len(olist) < 7: raise VProcError("__VProc_spawn__: missing argument(s)")
    on_error, entry, source = olist.pop(0), olist.pop(0), olist.pop(0)
    sink_args = [olist.pop(0) for _ in range(4)]
    for what, val in (("entryPoint", entry), ("sourceFileName", source)):
        if value_type_name(val) != "String":
            _prim_error(vp, on_error, f"__VProc_spawn__: expected String {what}, got {value_type_name(val)}")
            return
    entry, source = _value_to_display(entry), _value_to_display(source)
    try:
        module_sexp, child_gvenv = load_program(source, vp.cwd)
    except LoadError as e:
        _prim_error(vp, on_error, f"__VProc_spawn__: {e}")
        return
    gid = build_name_index(module_sexp).get(entry)
    func = child_gvenv.get(gid) if gid is not None else None
    if func is None or is_null_value(func):
        _prim_error(vp, on_error, f"__VProc_spawn__: entry point not defined: {entry}")
        return
    child = make_vproc(func, sink_args, source, child_gvenv, vp.cwd)
    SCHEDULER.add(child)
    _prim_return(vp, [child])


def prim_VProc_start(vp, gvenv):
    """__VProc_start__ Closure ,(VProc)

    Starts a VProc that applies Closure to no arguments, in the program of
    the closure (its GVEnv) and in the current directory of the current
    VProc. Unlike __VProc_spawn__, it loads no file."""
    olist = vp["olist"]
    if not olist: raise VProcError("__VProc_start__: missing argument")
    func = olist.pop(0)
    if not isinstance(func, Closure):
        raise VProcError(f"__VProc_start__: expected Closure, got {value_type_name(func)}")
    child = make_vproc(func, [], None, func.gvenv or gvenv, vp.cwd)
    child["gvenv_files"] = list(vp["gvenv_files"])
    SCHEDULER.add(child)
    _prim_return(vp, [child])


# ── CFrame Primitives ─────────────────────────────────────────────────────────

def prim_CFrame_get_Closure(vp, gvenv):
    """__CFrame_get_Closure__ CFrame ,(Closure) — pass CFrame's closure to LCont."""
    olist = vp["olist"]
    if not olist:
        raise VProcError("__CFrame_get_Closure__: missing argument")
    val = olist.pop(0)
    if not isinstance(val, CFrame):
        raise VProcError(f"__CFrame_get_Closure__: expected CFrame, got {value_type_name(val)}")
    _prim_return(vp, [val.closure])

def prim_CFrame_get_SInfo(vp, gvenv):
    """__CFrame_get_SInfo__ CFrame ,(String)"""
    olist = vp["olist"]
    if not olist:
        raise VProcError("__CFrame_get_SInfo__: missing argument")
    val = olist.pop(0)
    if not isinstance(val, CFrame):
        raise VProcError(f"__CFrame_get_SInfo__: expected CFrame, got {value_type_name(val)}")
    s = ":".join(unquote(x) for x in (val.sinfo or []) if isinstance(x, str))
    _prim_return(vp, [string_value(s)])

def prim_CFrame_new(vp, gvenv):
    """__CFrame_new__ FuncExp SInfo ,(CFrame)

    SInfo is a colon-separated String, as returned by __CFrame_get_SInfo__,
    or null for no SInfo."""
    olist = vp["olist"]
    if len(olist) < 2:
        raise VProcError("__CFrame_new__: missing argument(s)")
    closure = olist.pop(0)
    sinfo   = olist.pop(0)
    if value_type_name(closure) != "Closure":
        raise VProcError(f"__CFrame_new__: expected Closure, got {value_type_name(closure)}")
    if is_null_value(sinfo):
        parts = []
    elif value_type_name(sinfo) == "String":
        text  = _value_to_display(sinfo)
        parts = [quoted(x) for x in text.split(":")] if text else []
    else:
        raise VProcError(f"__CFrame_new__: expected String or null SInfo, got {value_type_name(sinfo)}")
    _prim_return(vp, [CFrame(closure, parts)])


PRIMITIVES = {
    "__is_null__":             prim_is_null,
    "__type_name__":           prim_type_name,
    "__OS_exit_normal__":      prim_OS_exit_normal,
    "__OS_exit_error__":       prim_OS_exit_error,
    "__OS_exit__":             prim_OS_exit,
    "__OS_print__":            prim_OS_print,
    "__OS_print_error__":      prim_OS_print_error,
    "__OS_pipe__":             prim_OS_pipe,
    "__OS_dup__":              prim_OS_dup,
    "__OS_get_stdin__":        prim_OS_get_stdin,
    "__OS_get_stdout__":       prim_OS_get_stdout,
    "__OS_get_stderr__":       prim_OS_get_stderr,
    "__OS_get_String__":       prim_OS_get_String,
    "__OS_get_envDict__":      prim_OS_get_envDict,
    "__OS_spawn__":            prim_OS_spawn,
    "__OS_spawn_detached__":   prim_OS_spawn_detached,
    "__OS_poll__":             prim_OS_poll,
    "__OS_wait__":             prim_OS_wait,
    "__OS_wait_writable__":    prim_OS_wait_writable,
    "__OS_wait_readable__":    prim_OS_wait_readable,
    "__OS_read__":             prim_OS_read,
    "__OS_write__":            prim_OS_write,
    "__OS_close__":            prim_OS_close,
    "__OS_open__":             prim_OS_open,
    "__OS_open_tracked__":     prim_OS_open_tracked,
    "__OS_chdir__":            prim_OS_chdir,
    "__OS_getcwd__":           prim_OS_getcwd,
    "__OS_realpath__":         prim_OS_realpath,
    "__Number_fromString__":   prim_Number_fromString,
    "__Number_toString__":     prim_Number_toString,
    "__Number_is_zero__":      prim_Number_is_zero,
    "__Number_is_positive__":  prim_Number_is_positive,
    "__Number_is_negative__":  prim_Number_is_negative,
    "__Number_is_negative_zero__": prim_Number_is_negative_zero,
    "__Number_add__":          prim_Number_add,
    "__Number_subtract__":     prim_Number_subtract,
    "__Number_multiply__":     prim_Number_multiply,
    "__Number_divide__":       prim_Number_divide,
    "__Number_remainder__":    prim_Number_remainder,
    "__Number_sqrt__":         prim_Number_sqrt,
    "__Number_floor__":        prim_Number_floor,
    "__CChain_get__":          prim_CChain_get,
    "__CChain_set__":          prim_CChain_set,
    "__CChain_push_CFrame__":  prim_CChain_push_CFrame,
    "__CChain_pop_CFrame__":   prim_CChain_pop_CFrame,
    "__LList_cons__":          prim_LList_cons,
    "__LList_uncons__":        prim_LList_uncons,
    "__CFrame_get_Closure__":  prim_CFrame_get_Closure,
    "__CFrame_get_SInfo__":    prim_CFrame_get_SInfo,
    "__CFrame_new__":          prim_CFrame_new,
    "__Ref_new__":             prim_Ref_new,
    "__Ref_get__":             prim_Ref_get,
    "__Ref_set__":             prim_Ref_set,
    "__PDict_put__":           prim_PDict_put,
    "__PDict_lookup_or__":     prim_PDict_lookup_or,
    "__MSeq_new__":            prim_MSeq_new,
    "__MSeq_is_empty__":       prim_MSeq_is_empty,
    "__MSeq_uncons__":         prim_MSeq_uncons,
    "__MSeq_set_head__":       prim_MSeq_set_head,
    "__MSeq_append__":         prim_MSeq_append,
    "__Dict_new__":            prim_Dict_new,
    "__Dict_put__":            prim_Dict_put,
    "__Dict_lookup_or__":      prim_Dict_lookup_or,
    "__Dict_remove__":         prim_Dict_remove,
    "__Dict_keys__":           prim_Dict_keys,
    "__Dict_copy__":           prim_Dict_copy,
    "__LList_append__":        prim_LList_append,
    "__LList_length__":        prim_LList_length,
    "__String_find_any__":     prim_String_find_any,
    "__String_strip_suffix__": prim_String_strip_suffix,
    "__String_length__":       prim_String_length,
    "__String_substring__":    prim_String_substring,
    "__String_find__":         prim_String_find,
    "__Sexp_read__":           prim_Sexp_read,
    "__String_concat__":       prim_String_concat,
    "__String_toCode__":       prim_String_toCode,
    "__String_fromCode__":     prim_String_fromCode,
    "__String_equal__":        prim_String_equal,
    "__VProc_current__":       prim_VProc_current,
    "__VProc_suspend__":       prim_VProc_suspend,
    "__VProc_resume__":        prim_VProc_resume,
    "__VProc_wait__":          prim_VProc_wait,
    "__VProc_spawn__":         prim_VProc_spawn,
    "__VProc_start__":         prim_VProc_start,
    "__VProc_id__":            prim_VProc_id,
    "__VProc_kill__":          prim_VProc_kill,
    "__OS_getpid__":           prim_OS_getpid,
    "__OS_kill__":             prim_OS_kill,
    "__OS_sysconf__":          prim_OS_sysconf,
    "__OS_listdir__":          prim_OS_listdir,
    "__OS_trap_interrupt__":   prim_OS_trap_interrupt,
    "__LazyList_claim__":      prim_LazyList_claim,
    "__LazyList_hold__":       prim_LazyList_hold,
    "__LazyList_publish__":    prim_LazyList_publish,
    "__Ref_wait_change__":     prim_Ref_wait_change,
    "__JS_call__":             prim_JS_call,
    "__JS_value__":            prim_JS_value,
    "__JS_fn_compile__":       prim_JS_fn_compile,
    "__Module_load__":         prim_Module_load,
    "__JS_fn_call__":          prim_JS_fn_call,
    "__JS_fn_resume__":        prim_JS_fn_resume,
    "__Feature_available__":   prim_Feature_available,
    "__Host_call__":           prim_Host_call,
    "__Host_start__":          prim_Host_start,
    "__Host_start_tracked__":  prim_Host_start_tracked,
    "__Host_result__":         prim_Host_result,
}

# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    sys.stdout.reconfigure(newline="\n")  # "\n", not "\r\n", on Windows too
    sys.stderr.reconfigure(newline="\n")
    if len(sys.argv) != 2:
        print("usage: vproc_step.py <module_file>", file=sys.stderr); sys.exit(1)
    gvenv = load_module(parse_sexp(open(sys.argv[1]).read()))
    vp    = vproc_from_sexp(parse_sexp(sys.stdin.read()), gvenv)
    try:
        step(vp, gvenv)
    except VProcError as e:
        print(f"Error: {format_error(e, vp.get('sinfo'))}", file=sys.stderr); sys.exit(1)
    print(sexp_to_str(vproc_to_sexp(vp)))

if __name__ == "__main__":
    main()
