use crate::aggregate::ViewReport;
use serde::Serialize;
use std::{io::{self,Write},os::unix::process::ExitStatusExt,process::ExitStatus};
#[derive(Debug,Serialize)]
pub struct ChildStatus {pub kind:&'static str,pub code:Option<i32>,pub signal:Option<i32>}
impl ChildStatus {
    pub fn from_status(s:ExitStatus)->Self {Self{kind:if s.code().is_some(){"exited"}else{"signaled"},code:s.code(),signal:s.signal()}}
    pub fn shell_code(&self)->i32 {self.code.unwrap_or_else(||128+self.signal.unwrap_or(0))}
}
#[derive(Debug,Serialize)]
pub struct Report {
    pub schema_version:u32,pub scope:&'static str,pub monitor_status:&'static str,
    pub requested_interval_ms:u64,pub command_duration_ns:u64,pub child:ChildStatus,pub views:Vec<ViewReport>,
    pub monitor_cpu_ns:Option<u64>,pub monitor_error:Option<String>,pub notes:[&'static str;3],
}
pub const NOTES:[&str;3]=["Filesystem-wide sampled observations; not command attribution.","Observed peaks may miss short changes; complete means all attempts succeeded.","Views may alias; do not sum them. Baselines and finals are sequential."];
pub fn write_report(mut out:impl Write,r:&Report,json:bool)->io::Result<()> {
    if json {
        serde_json::to_writer_pretty(&mut out,r).map_err(|e|io::Error::new(io::ErrorKind::Other,e))?;
        writeln!(out)?;
    } else {
        writeln!(out,"BuildSpace / {} / child {} ({}), duration {:.3} s",r.monitor_status,r.child.kind,r.child.shell_code(),r.command_duration_ns as f64/1e9)?;
        for note in r.notes {writeln!(out,"{note}")?;}
        if let Some(e)=&r.monitor_error {writeln!(out,"Monitor error: {e}")?;}
        for v in &r.views {
            writeln!(out,"\nView {:?} ({})",v.path,v.coverage)?;
            writeln!(out,"  Initial available: {} B\n  Minimum available: {} B\n  Peak available drop: {} B",v.baseline_available_bytes,v.minimum_available_bytes,v.peak_available_drop_bytes)?;
            writeln!(out,"  Final available: {}\n  Final available drop: {}\n  Rebound from minimum: {}",v.final_available_bytes.map(|x|format!("{x} B")).unwrap_or_else(||"unavailable".into()),v.final_available_drop_bytes.map(|x|format!("{x} B")).unwrap_or_else(||"unavailable".into()),v.available_rebound_from_min_bytes.map(|x|format!("{x} B")).unwrap_or_else(||"unavailable".into()))?;
            writeln!(out,"  Periodic attempts: {}, failures: {}, skipped: {}\n  Max successful sample gap: {:.3} ms; max query: {:.3} ms",v.periodic_attempts,v.periodic_failures,v.skipped_deadlines,v.max_success_gap_ns as f64/1e6,v.max_query_duration_ns as f64/1e6)?;
            if let Some(e)=&v.first_error {writeln!(out,"  First sample error: {e:?}")?;}
        }
    }
    out.flush()
}
