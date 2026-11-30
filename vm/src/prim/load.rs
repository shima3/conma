//! __Module_load__: load a module into the running program (R1 of docs/dev/CONJS-REPL-PLAN.md, for
//! the interactive mode of ConJS).

use super::{take_n, PResult};
use crate::sched::Machine;
use crate::value::*;
use crate::vproc::VProc;

/// __Module_load__ onError text ,(main): load the module text (as `conma build` writes it of a
/// source without include lines) into the program that runs this VProc, and pass the value of its
/// global `main`. The names it uses without defining refer to the globals of the program (or to
/// primitives); the names it defines are its own (crate::module::load_into).
pub fn load(_m: &mut Machine, vp: &mut VProc) -> PResult {
    let prim = "__Module_load__";
    let mut a = take_n(vp, prim, 2)?;
    let text = a.pop().unwrap();
    let on_error = a.pop().unwrap();
    let text = match string_cow(&text) {
        Some(Ok(s)) => s.into_owned(),
        _ => {
            vp.prim_error(on_error, &format!("{}: expected String text, got {}", prim, value_type_name(&text)));
            return Ok(());
        }
    };
    let gvenv = vp.gvenv.clone();
    match crate::module::load_into(&gvenv, &text) {
        Ok(main) => vp.prim_return1(main),
        Err(e) => vp.prim_error(on_error, &format!("{}: {}", prim, e)),
    }
    Ok(())
}
