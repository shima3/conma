//! The table of primitives. A primitive is looked up by its ConMa name for a
//! global variable without a definition, and by the name of its Python
//! function for `(PrimFunc "...")`; traces write the Python name, so that they
//! match vm/python/vproc_step.py.

use crate::sched::Machine;
use crate::vproc::VProc;

pub mod array;
pub mod basic;
mod cchain;
pub mod chan;
pub mod collections;
pub mod control;
pub(crate) mod host;
mod js;
pub(crate) mod jsfn;
mod wasm;
pub mod wasm_asm;
pub mod lazy;
mod load;
pub mod llist;
pub mod number;
mod process;
pub mod stream;
pub mod os;
mod refs;
pub mod string;
pub mod vprocs;

pub enum VmError {
    /// An error that finishes the VProc (VProcError).
    Error(String),
    /// The interpreter exits with this code.
    Exit(i32),
}

pub type PResult = Result<(), VmError>;

pub fn err<T>(msg: impl Into<String>) -> Result<T, VmError> {
    Err(VmError::Error(msg.into()))
}

pub struct PrimDef {
    pub name: &'static str,
    pub pyname: &'static str,
    pub f: fn(&mut Machine, &mut VProc) -> PResult,
}

macro_rules! prims {
    ($( $name:literal => $py:literal, $f:path; )*) => {
        static PRIMS: &[PrimDef] = &[ $( PrimDef { name: $name, pyname: $py, f: $f }, )* ];
    };
}

prims! {
    "__is_null__"          => "prim_is_null", basic::is_null;
    "__type_name__"        => "prim_type_name", basic::type_name;
    "__OS_exit_normal__"   => "prim_OS_exit_normal", os::exit_normal;
    "__OS_exit_error__"    => "prim_OS_exit_error", os::exit_error;
    "__OS_print__"         => "prim_OS_print", os::print;
    "__OS_print_error__"   => "prim_OS_print_error", os::print_error;
    "__LList_cons__"       => "prim_LList_cons", llist::cons;
    "__LList_uncons__"     => "prim_LList_uncons", llist::uncons;
    "__OS_exit__"          => "prim_OS_exit", os::exit;
    "__Number_fromString__" => "prim_Number_fromString", number::from_string;
    "__Number_toString__"  => "prim_Number_toString", number::to_string;
    "__Number_is_zero__"   => "prim_Number_is_zero", number::is_zero;
    "__Number_is_positive__" => "prim_Number_is_positive", number::is_positive;
    "__Number_is_negative__" => "prim_Number_is_negative", number::is_negative;
    "__Number_is_negative_zero__" => "prim_Number_is_negative_zero", number::is_negative_zero;
    "__Number_add__"       => "prim_Number_add", number::add;
    "__Number_subtract__"  => "prim_Number_subtract", number::subtract;
    "__Number_multiply__"  => "prim_Number_multiply", number::multiply;
    "__Number_divide__"    => "prim_Number_divide", number::divide;
    "__Number_remainder__" => "prim_Number_remainder", number::remainder;
    "__Number_sqrt__"      => "prim_Number_sqrt", number::sqrt;
    "__Number_floor__"     => "prim_Number_floor", number::floor;
    "__Number_and32__"     => "prim_Number_and32", number::and32;
    "__Number_or32__"      => "prim_Number_or32", number::or32;
    "__Number_xor32__"     => "prim_Number_xor32", number::xor32;
    "__Number_not32__"     => "prim_Number_not32", number::not32;
    "__Number_shl32__"     => "prim_Number_shl32", number::shl32;
    "__Number_shr32__"     => "prim_Number_shr32", number::shr32;
    "__Number_ushr32__"    => "prim_Number_ushr32", number::ushr32;
    "__CChain_get__"       => "prim_CChain_get", cchain::get;
    "__CChain_set__"       => "prim_CChain_set", cchain::set;
    "__CChain_push_CFrame__" => "prim_CChain_push_CFrame", cchain::push_cframe;
    "__CChain_pop_CFrame__" => "prim_CChain_pop_CFrame", cchain::pop_cframe;
    "__Cont_get__"         => "prim_Cont_get", cchain::cont_get;
    "__if_then_else__"     => "prim_if_then_else", control::if_then_else;
    "__if__"               => "prim_if", control::if_;
    "__TRUE__"             => "prim_TRUE", control::true_;
    "__FALSE__"            => "prim_FALSE", control::false_;
    "__unless__"           => "prim_unless", control::unless;
    "__if_null_then_else__" => "prim_if_null_then_else", control::if_null_then_else;
    "__unless_null__"      => "prim_unless_null", control::unless_null;
    "__Number_if_zero_then_else__" => "prim_Number_if_zero_then_else", control::number_if_zero_then_else;
    "__Number_unless_zero__"      => "prim_Number_unless_zero", control::number_unless_zero;
    "__Number_if_greater__" => "prim_Number_if_greater", control::number_if_greater;
    "__Number_if_greater_then_else__" => "prim_Number_if_greater_then_else", control::number_if_greater_then_else;
    "__CFrame_get_Closure__" => "prim_CFrame_get_Closure", cchain::cframe_get_closure;
    "__CFrame_get_SInfo__" => "prim_CFrame_get_SInfo", cchain::cframe_get_sinfo;
    "__CFrame_new__"       => "prim_CFrame_new", cchain::cframe_new;
    "__Ref_new__"          => "prim_Ref_new", refs::ref_new;
    "__Ref_get__"          => "prim_Ref_get", refs::ref_get;
    "__Ref_set__"          => "prim_Ref_set", refs::ref_set;
    "__PDict_put__"        => "prim_PDict_put", refs::pdict_put;
    "__PDict_lookup_or__"  => "prim_PDict_lookup_or", refs::pdict_lookup_or;
    "__MSeq_new__"         => "prim_MSeq_new", collections::mseq_new;
    "__MSeq_is_empty__"    => "prim_MSeq_is_empty", collections::mseq_is_empty;
    "__MSeq_uncons__"      => "prim_MSeq_uncons", collections::mseq_uncons;
    "__MSeq_set_head__"    => "prim_MSeq_set_head", collections::mseq_set_head;
    "__MSeq_append__"      => "prim_MSeq_append", collections::mseq_append;
    "__Dict_new__"         => "prim_Dict_new", collections::dict_new;
    "__Dict_put__"         => "prim_Dict_put", collections::dict_put;
    "__Dict_lookup_or__"   => "prim_Dict_lookup_or", collections::dict_lookup_or;
    "__Dict_remove__"      => "prim_Dict_remove", collections::dict_remove;
    "__Dict_keys__"        => "prim_Dict_keys", collections::dict_keys;
    "__Dict_copy__"        => "prim_Dict_copy", collections::dict_copy;
    "__LList_append__"     => "prim_LList_append", llist::append;
    "__LList_length__"     => "prim_LList_length", llist::length;
    "__String_find_any__"  => "prim_String_find_any", string::find_any;
    "__String_strip_suffix__" => "prim_String_strip_suffix", string::strip_suffix;
    "__String_length__"    => "prim_String_length", string::length;
    "__String_substring__" => "prim_String_substring", string::substring;
    "__String_find__"      => "prim_String_find", string::find;
    "__Sexp_read__"        => "prim_Sexp_read", string::sexp_read;
    "__String_concat__"    => "prim_String_concat", string::concat;
    "__String_toCode__"    => "prim_String_toCode", string::to_code;
    "__String_fromCode__"  => "prim_String_fromCode", string::from_code;
    "__String_equal__"     => "prim_String_equal", string::equal;
    "__VProc_current__"    => "prim_VProc_current", vprocs::current_vproc;
    "__VProc_suspend__"    => "prim_VProc_suspend", vprocs::suspend;
    "__VProc_resume__"     => "prim_VProc_resume", vprocs::resume;
    "__VProc_wait__"       => "prim_VProc_wait", vprocs::wait;
    "__VProc_id__"         => "prim_VProc_id", vprocs::id;
    "__VProc_kill__"       => "prim_VProc_kill", vprocs::kill;
    "__VProc_spawn__"      => "prim_VProc_spawn", vprocs::spawn;
    "__VProc_start__"      => "prim_VProc_start", vprocs::start;
    "__LazyList_claim__"   => "prim_LazyList_claim", lazy::claim;
    "__LazyList_hold__"    => "prim_LazyList_hold", lazy::hold;
    "__LazyList_publish__" => "prim_LazyList_publish", lazy::publish;
    "__Ref_wait_change__"  => "prim_Ref_wait_change", lazy::ref_wait_change;
    "__OS_get_stdin__"     => "prim_OS_get_stdin", stream::get_stdin;
    "__OS_get_stdout__"    => "prim_OS_get_stdout", stream::get_stdout;
    "__OS_get_stderr__"    => "prim_OS_get_stderr", stream::get_stderr;
    "__OS_read__"          => "prim_OS_read", stream::read;
    "__OS_write__"         => "prim_OS_write", stream::write;
    "__OS_close__"         => "prim_OS_close", stream::close;
    "__OS_dup__"           => "prim_OS_dup", stream::dup;
    "__OS_pipe__"          => "prim_OS_pipe", stream::pipe;
    "__OS_wait_readable__" => "prim_OS_wait_readable", stream::wait_readable;
    "__OS_wait_writable__" => "prim_OS_wait_writable", stream::wait_writable;
    "__OS_get_String__"    => "prim_OS_get_String", stream::get_string;
    "__OS_open__"          => "prim_OS_open", stream::open;
    "__OS_open_tracked__"  => "prim_OS_open_tracked", stream::open_tracked;
    "__OS_chdir__"         => "prim_OS_chdir", stream::chdir;
    "__OS_getcwd__"        => "prim_OS_getcwd", stream::getcwd;
    "__OS_realpath__"      => "prim_OS_realpath", stream::realpath;
    "__OS_listdir__"       => "prim_OS_listdir", stream::listdir;
    "__OS_get_envDict__"   => "prim_OS_get_envDict", stream::get_env_dict;
    "__OS_getpid__"        => "prim_OS_getpid", stream::getpid;
    "__OS_sysconf__"       => "prim_OS_sysconf", stream::sysconf;
    "__OS_spawn__"         => "prim_OS_spawn", process::spawn;
    "__OS_spawn_detached__" => "prim_OS_spawn_detached", process::spawn_detached;
    "__OS_poll__"          => "prim_OS_poll", process::poll;
    "__OS_wait__"          => "prim_OS_wait", process::wait;
    "__OS_kill__"          => "prim_OS_kill", process::kill;
    "__OS_trap_interrupt__" => "prim_OS_trap_interrupt", process::trap_interrupt;
    "__JS_call__"          => "prim_JS_call", js::call;
    "__JS_value__"         => "prim_JS_value", js::value;
    "__JS_fn_compile__"    => "prim_JS_fn_compile", jsfn::compile;
    "__JS_fn_call__"       => "prim_JS_fn_call", jsfn::call;
    "__JS_fn_resume__"     => "prim_JS_fn_resume", jsfn::resume;
    "__Module_load__"      => "prim_Module_load", load::load;
    "__Feature_available__" => "prim_Feature_available", js::feature_available;
    "__Host_call__"        => "prim_Host_call", host::call;
    "__Host_start__"       => "prim_Host_start", host::start;
    "__Host_start_tracked__" => "prim_Host_start_tracked", host::start_tracked;
    "__Host_result__"      => "prim_Host_result", host::result;
    "__Wasm_compile__"     => "prim_Wasm_compile", wasm::compile;
    "__Wasm_call__"        => "prim_Wasm_call", wasm::call;
    "__Wasm_call_memory__" => "prim_Wasm_call_memory", wasm::call_memory;
    "__Chan_new__"         => "prim_Chan_new", chan::chan_new;
    "__Chan_writer__"      => "prim_Chan_writer", chan::chan_writer;
    "__Chan_of__"          => "prim_Chan_of", chan::chan_of;
    "__Chan_put__"         => "prim_Chan_put", chan::chan_put;
    "__Chan_close__"       => "prim_Chan_close", chan::chan_close;
    "__Chan_cancel__"      => "prim_Chan_cancel", chan::chan_cancel;
    "__Chan_reader__"      => "prim_Chan_reader", chan::chan_reader;
    "__Chan_take__"        => "prim_Chan_take", chan::chan_take;
    "__Dict_numbers__"     => "prim_Dict_numbers", collections::dict_numbers;
    "__Array_new__"        => "prim_Array_new", array::new;
    "__Array_length__"     => "prim_Array_length", array::length;
    "__Array_get__"        => "prim_Array_get", array::get;
    "__Array_set__"        => "prim_Array_set", array::set;
    "__Array_push__"       => "prim_Array_push", array::push;
    "__Array_pop__"        => "prim_Array_pop", array::pop;
    "__Dict_put_numbers__" => "prim_Dict_put_numbers", collections::dict_put_numbers;
}

pub fn lookup(name: &str) -> Option<&'static PrimDef> {
    PRIMS.iter().find(|p| p.name == name)
}

pub fn lookup_pyname(pyname: &str) -> Option<&'static PrimDef> {
    PRIMS.iter().find(|p| p.pyname == pyname)
}

/// Take the first n operands, or fail with "<name>: missing argument(s)".
pub fn take_n(vp: &mut VProc, name: &str, n: usize) -> Result<Vec<crate::value::Value>, VmError> {
    if vp.olist.len() < n {
        return err(format!("{}: missing argument(s)", name));
    }
    Ok(vp.olist.drain(..n).collect())
}

/// Check that there are n operands, to read them in place from vp.olist, with
/// the error of take_args. A primitive that reads them so returns with
/// VProc::prim_return1, and drops them (in_place_failed) before it fails, as
/// take_args would have taken them.
pub fn check_args(vp: &VProc, name: &str, n: usize) -> Result<(), VmError> {
    if vp.olist.len() < n {
        return if n == 1 {
            err(format!("{}: missing argument", name))
        } else {
            err(format!("{}: missing argument(s)", name))
        };
    }
    Ok(())
}

/// check_args with the error of take_n ("missing argument(s)" for any n).
pub fn check_n(vp: &VProc, name: &str, n: usize) -> Result<(), VmError> {
    if vp.olist.len() < n {
        return err(format!("{}: missing argument(s)", name));
    }
    Ok(())
}

/// The operand at i, read in place and left as null in the OList (for a
/// primitive that keeps it).
pub fn take_at(vp: &mut VProc, i: usize) -> crate::value::Value {
    std::mem::replace(&mut vp.olist[i], crate::value::Value::Null)
}

/// Drop the n operands read in place and pass on the error e.
pub fn in_place_failed<T>(vp: &mut VProc, n: usize, e: VmError) -> Result<T, VmError> {
    vp.olist.drain(..n);
    Err(e)
}

/// Take the first n operands, or fail with "<name>: missing argument(s)"
/// ("missing argument" for one).
pub fn take_args(vp: &mut VProc, name: &str, n: usize) -> Result<Vec<crate::value::Value>, VmError> {
    if vp.olist.len() < n {
        return if n == 1 {
            err(format!("{}: missing argument", name))
        } else {
            err(format!("{}: missing argument(s)", name))
        };
    }
    Ok(vp.olist.drain(..n).collect())
}
