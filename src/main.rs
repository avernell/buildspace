use buildspace::{cli::{self,Action},fs::View,report::write_report,runner};
use std::{fs::OpenOptions,io,os::unix::fs::OpenOptionsExt,process::ExitCode};
fn error(code:i32,message:impl std::fmt::Display)->i32{
    use std::io::Write;
    // Diagnostics are best effort: a broken stderr must not replace the exit code.
    let _ = writeln!(io::stderr().lock(), "buildspace: {message}");
    code
}
fn run()->i32 {
    let c=match cli::parse(std::env::args_os().skip(1).collect()){
        Ok(Action::Help)=>{print!("{}",cli::HELP);return 0},
        Ok(Action::Version)=>{println!("buildspace {}",env!("CARGO_PKG_VERSION"));return 0},
        Ok(Action::Run(c))=>c,Err(e)=>return error(125,e),
    };
    let mut views=Vec::with_capacity(c.paths.len());
    for p in &c.paths {match View::open(p){Ok(v)=>views.push(v),Err(e)=>return error(125,format!("path {p:?}: {e}"))}}
    let file=match &c.report{
        Some(p)=>match OpenOptions::new().write(true).create_new(true).mode(0o600).open(p){Ok(f)=>Some(f),Err(e)=>return error(125,format!("report destination: {e}"))},
        None=>None,
    };
    let r=match runner::run(&c,views){Ok(r)=>r,Err(e)=>return error(e.code,e.message)};
    let output=match file{Some(f)=>write_report(f,&r,c.json),None=>write_report(io::stderr().lock(),&r,c.json)};
    let child=r.child.shell_code();
    if let Err(e)=output {return error(if child!=0{child}else{125},format!("report output failed: {e}"));}
    if child!=0{child}else if r.monitor_status!="complete"{125}else{0}
}
fn main()->ExitCode{ExitCode::from(run() as u8)}
