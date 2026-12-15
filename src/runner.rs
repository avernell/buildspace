use crate::{aggregate::Aggregate,cli::Config,fs::{ns,View},report::{ChildStatus,Report,NOTES},scheduler::Schedule};
use std::{io::{self,IsTerminal},mem::MaybeUninit,os::unix::process::CommandExt,process::{Command,Stdio,Child,ExitStatus},time::Instant};

const MANAGED:[libc::c_int;4]=[libc::SIGINT,libc::SIGTERM,libc::SIGHUP,libc::SIGCHLD];
struct Signals { set:libc::sigset_t, original:libc::sigset_t }
impl Signals {
    // Single-threaded executable. Block before spawning; synchronously consume signals.
    // The mask is intentionally left installed until process exit (including reporting).
    fn block()->io::Result<Self> {
        unsafe {
            let mut set=MaybeUninit::<libc::sigset_t>::uninit();
            if libc::sigemptyset(set.as_mut_ptr())!=0 {return Err(io::Error::last_os_error());}
            let mut set=set.assume_init();
            for signal in MANAGED {if libc::sigaddset(&mut set,signal)!=0 {return Err(io::Error::last_os_error());}}
            let mut original=MaybeUninit::<libc::sigset_t>::uninit();
            let rc=libc::pthread_sigmask(libc::SIG_BLOCK,&set,original.as_mut_ptr());
            if rc!=0 {return Err(io::Error::from_raw_os_error(rc));}
            Ok(Self{set,original:original.assume_init()})
        }
    }
    fn wait(&self,timeout_ns:u64)->io::Result<Option<i32>> {
        let ts=libc::timespec{tv_sec:(timeout_ns/1_000_000_000) as libc::time_t,tv_nsec:(timeout_ns%1_000_000_000) as libc::c_long};
        let rc=unsafe{libc::sigtimedwait(&self.set,std::ptr::null_mut(),&ts)};
        if rc>=0{return Ok(Some(rc));}
        let e=io::Error::last_os_error();
        match e.raw_os_error(){Some(libc::EAGAIN)|Some(libc::EINTR)=>Ok(None),_=>Err(e)}
    }
}
fn cpu_ns()->Option<u64>{
    let mut ts=MaybeUninit::<libc::timespec>::uninit();
    if unsafe{libc::clock_gettime(libc::CLOCK_PROCESS_CPUTIME_ID,ts.as_mut_ptr())}!=0{return None;}
    let ts=unsafe{ts.assume_init()};
    u64::try_from(ts.tv_sec).ok()?.checked_mul(1_000_000_000)?.checked_add(u64::try_from(ts.tv_nsec).ok()?)
}
fn group_signal(child:&Child,signal:i32)->io::Result<()> {
    // Only call after try_wait returned None, before any reap. An exited but
    // unreaped leader retains its PID. Never send to a previously reaped group.
    let pid=i32::try_from(child.id()).map_err(|_|io::Error::new(io::ErrorKind::InvalidData,"invalid child PID"))?;
    if pid<=0{return Err(io::Error::new(io::ErrorKind::InvalidData,"invalid child PID"));}
    if unsafe{libc::kill(-pid,signal)}==0{return Ok(());}
    let e=io::Error::last_os_error();
    if e.raw_os_error()==Some(libc::ESRCH){Ok(())}else{Err(e)}
}
#[derive(Debug)]
pub struct RunError {pub code:i32,pub message:String}
fn failure(code:i32,e:impl std::fmt::Display)->RunError{RunError{code,message:e.to_string()}}

/// Owns the child until reap. This entry point is intended only for the
/// single-threaded CLI, not an embedding application.
pub fn run(c:&Config,views:Vec<View>)->Result<Report,RunError>{
    let signals=Signals::block().map_err(|e|failure(125,e))?;
    let cpu_start=cpu_ns(); let origin=Instant::now();
    let mut aggregates=Vec::with_capacity(views.len());
    for v in &views {
        let baseline=v.sample(origin).map_err(|(e,_)|failure(125,format!("baseline for {:?}: {e}",v.path)))?;
        aggregates.push(Aggregate::new(v.path.clone(),baseline));
    }
    let mut command=Command::new(&c.command[0]);
    command.args(&c.command[1..]).process_group(0).stdout(Stdio::inherit()).stderr(Stdio::inherit());
    if io::stdin().is_terminal(){command.stdin(Stdio::null());}else{command.stdin(Stdio::inherit());}
    let original=signals.original;
    // SAFETY: after fork, only async-signal-safe sigprocmask is called; error
    // construction reads errno. No allocation or locks on the successful path.
    unsafe {command.pre_exec(move||{
        if libc::sigprocmask(libc::SIG_SETMASK,&original,std::ptr::null_mut())==0{Ok(())}else{Err(io::Error::last_os_error())}
    });}
    let spawn_start=Instant::now();
    let mut child=command.spawn().map_err(|e|failure(if e.kind()==io::ErrorKind::NotFound{127}else{126},e))?;
    let epoch=Instant::now();let mut schedule=Schedule::new(c.interval_ms*1_000_000);
    let mut monitor_error=None;
    let status:ExitStatus=loop{
        match child.try_wait(){
            Ok(Some(s))=>break s,
            Ok(None)=>{},
            // On a wait error, don't signal a possibly reaped/reused identity.
            Err(e)=>return Err(failure(125,format!("child wait failed: {e}"))),
        }
        let now=ns(epoch,Instant::now());
        if now>=schedule.next(){
            schedule.begin(now);
            for (v,a) in views.iter().zip(aggregates.iter_mut()){a.periodic(v.sample(origin));}
            schedule.finish(ns(epoch,Instant::now()));
        }
        // Drain/wait for signals, including SIGCHLD, without busy polling.
        let remain=schedule.next().saturating_sub(ns(epoch,Instant::now()));
        match signals.wait(remain){
            Ok(Some(sig)) if sig!=libc::SIGCHLD=>{
                match child.try_wait(){Ok(Some(s))=>break s,Ok(None)=>{},Err(e)=>return Err(failure(125,e))}
                if let Err(e)=group_signal(&child,sig){monitor_error=Some(format!("signal forwarding: {e}"));}
            },
            Ok(_)=>{},
            Err(e)=>{
                monitor_error=Some(format!("signal wait: {e}"));
                match child.try_wait(){Ok(Some(s))=>break s,Ok(None)=>{},Err(e)=>return Err(failure(125,e))}
                // Ordinary internal failure: stop the owned group and reap.
                if group_signal(&child,libc::SIGKILL).is_err(){let _=child.kill();}
                break child.wait().map_err(|e|failure(125,e))?;
            }
        }
    };
    let duration=ns(spawn_start,Instant::now());
    let views:Vec<_>=views.iter().zip(aggregates.into_iter()).map(|(v,a)|a.finish(v.sample(origin),schedule.skipped)).collect();
    let partial=monitor_error.is_some()||views.iter().any(|v|v.coverage=="partial");
    let cpu=cpu_start.zip(cpu_ns()).and_then(|(a,b)|b.checked_sub(a));
    Ok(Report{schema_version:1,scope:"filesystem_view",monitor_status:if partial{"partial"}else{"complete"},requested_interval_ms:c.interval_ms,command_duration_ns:duration,child:ChildStatus::from_status(status),views,monitor_cpu_ns:cpu,monitor_error,notes:NOTES})
}
