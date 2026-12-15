use std::{ffi::OsString, path::PathBuf};

pub const HELP: &str = "Usage: buildspace [--path DIR ...] [--interval-ms N] [--json] [--report NEW_FILE] -- PROGRAM [ARG ...]\nObserves filesystem-wide available capacity during a noninteractive command.\nDefault: current directory, 10 ms. Report on stderr unless --report is used.\n";
#[derive(Debug, PartialEq, Eq)]
pub struct Config {
    pub paths: Vec<PathBuf>,
    pub interval_ms: u64,
    pub json: bool,
    pub report: Option<PathBuf>,
    pub command: Vec<OsString>,
}
#[derive(Debug, PartialEq, Eq)]
pub enum Action { Help, Version, Run(Config) }

pub fn parse(args: Vec<OsString>) -> Result<Action, &'static str> {
    if args.len() == 1 && args[0] == "--help" { return Ok(Action::Help); }
    if args.len() == 1 && args[0] == "--version" { return Ok(Action::Version); }
    let mut paths = Vec::new();
    let mut interval = None;
    let mut json = false;
    let mut report = None;
    let mut it = args.into_iter();
    while let Some(arg) = it.next() {
        match arg.to_str() {
            Some("--") => {
                let command: Vec<_> = it.collect();
                if command.first().map_or(true, |s| s.is_empty()) { return Err("missing program"); }
                if paths.is_empty() { paths.push(PathBuf::from(".")); }
                return Ok(Action::Run(Config { paths, interval_ms: interval.unwrap_or(10), json, report, command }));
            }
            Some("--path") => {
                let p = it.next().ok_or("missing path")?;
                if p.is_empty() || p == "--" || p.to_str().is_none() { return Err("invalid observation path (UTF-8 required)"); }
                paths.push(PathBuf::from(p));
                if paths.len() > 16 { return Err("at most 16 observation paths"); }
            }
            Some("--interval-ms") => {
                if interval.is_some() { return Err("duplicate interval"); }
                let n = it.next().ok_or("missing interval")?;
                let s = n.to_str().ok_or("invalid interval")?;
                if s.is_empty() || !s.bytes().all(|b| b.is_ascii_digit()) { return Err("invalid interval"); }
                let n: u64 = s.parse().map_err(|_| "invalid interval")?;
                if !(1..=60000).contains(&n) { return Err("interval outside 1..60000 ms"); }
                interval = Some(n);
            }
            Some("--report") => {
                if report.is_some() { return Err("duplicate report option"); }
                let p = it.next().ok_or("missing report path")?;
                if p.is_empty() || p == "--" { return Err("invalid report path"); }
                report = Some(PathBuf::from(p));
            }
            Some("--json") if !json => json = true,
            _ => return Err("unknown or duplicate option; use --help"),
        }
    }
    Err("missing -- PROGRAM delimiter")
}
