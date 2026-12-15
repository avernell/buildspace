use buildspace::{aggregate::{Aggregate,Sample},cli::{parse,Action},fs::available_bytes,scheduler::Schedule};
use std::{ffi::OsString,os::unix::ffi::OsStringExt};
use serde::Deserialize;
#[derive(Deserialize)]struct Vector{name:String,baseline:u64,periodic:Vec<Option<u64>>,#[serde(rename="final")] final_value:Option<u64>,expected:Expected}
#[derive(Deserialize)]struct Expected{minimum:u64,peak:u64,final_drop:Option<i128>,rebound:Option<u64>,partial:bool}
fn sample(bytes:u64,t:u64)->Sample{Sample{bytes,offset_ns:t,query_ns:1,monotonic_window_ns:Some([100+t,101+t])}}
fn obs(n:Option<u64>,t:u64)->Result<Sample,(String,u64)>{n.map(|v|sample(v,t)).ok_or_else(||("injected error".into(),2))}
#[test]fn contract_vectors(){
    let vectors:Vec<Vector>=serde_json::from_str(include_str!("contract-vectors.json")).unwrap();
    assert_eq!(vectors.len(),10);
    for v in vectors{
        let mut a=Aggregate::new(v.name.clone(),sample(v.baseline,0));
        for (i,n) in v.periodic.iter().enumerate(){a.periodic(obs(*n,i as u64+1));}
        let r=a.finish(obs(v.final_value,v.periodic.len() as u64+1),0);
        assert_eq!(r.minimum_available_bytes,v.expected.minimum,"{}",v.name);
        assert_eq!(r.peak_available_drop_bytes,v.expected.peak);
        assert_eq!(r.final_available_drop_bytes,v.expected.final_drop);
        assert_eq!(r.available_rebound_from_min_bytes,v.expected.rebound);
        assert_eq!(r.coverage=="partial",v.expected.partial);
        let json=serde_json::to_string(&r).unwrap();
        let val:serde_json::Value=serde_json::from_str(&json).unwrap();
        let actual = match val.get("final_available_drop_bytes") {
            Some(serde_json::Value::Number(n)) => Some(n.as_i128().expect("Expected i128")),
            Some(serde_json::Value::Null) => None,
            _ => panic!("Missing or invalid final_available_drop_bytes"),
        };
        assert_eq!(actual, v.expected.final_drop);
    }
}
#[test]fn tie_and_gaps(){let mut a=Aggregate::new(".".into(),sample(100,0));a.periodic(obs(Some(50),4));a.periodic(obs(None,8));a.periodic(obs(Some(50),12));let r=a.finish(obs(Some(70),14),2);assert_eq!(r.peak_offset_ns,4);assert_eq!(r.peak_monotonic_window_ns,Some([104,105]));assert_eq!(r.max_success_gap_ns,8);assert_eq!(r.periodic_failures,1);assert_eq!(r.skipped_deadlines,2);assert_eq!(r.max_query_duration_ns,2);}
#[test]fn bytes_checked(){assert_eq!(available_bytes(17,4096).unwrap(),69632);assert!(available_bytes(1,0).is_err());assert!(available_bytes(u64::MAX,2).is_err());}
#[test]fn deadline_skips(){let mut s=Schedule::new(10);s.begin(35);assert_eq!(s.skipped,2);assert_eq!(s.next(),40);s.finish(64);assert_eq!(s.skipped,5);assert_eq!(s.next(),70);s.begin(70);s.finish(71);assert_eq!(s.next(),80);}
fn args(xs:&[&str])->Vec<OsString>{xs.iter().map(|s|OsString::from(*s)).collect()}
#[test]fn cli_contract(){let a=parse(args(&["--path","/tmp","--path",".","--json","--interval-ms","50","--","echo","--json"])).unwrap();match a{Action::Run(c)=>{assert_eq!(c.paths.len(),2);assert_eq!(c.interval_ms,50);assert_eq!(c.command,args(&["echo","--json"]));assert!(c.json)},_=>panic!()}}
#[test]fn cli_bad(){for x in [&[][..],&["echo"][..],&["--"][..],&["--interval-ms","0","--","true"][..],&["--json","--json","--","true"][..],&["--report","--","true"][..]]{assert!(parse(args(x)).is_err());}}
#[test]fn cli_preserves_child_bytes(){let raw=OsString::from_vec(vec![0xff]);let a=parse(vec!["--".into(),"echo".into(),raw.clone()]).unwrap();match a{Action::Run(c)=>assert_eq!(c.command[1],raw),_=>panic!()}}

#[test]fn peak_window_tracks_minimum_and_unavailable_clock(){
    let mut a=Aggregate::new(".".into(),sample(100,0));
    a.periodic(Ok(sample(80,1)));
    a.periodic(Ok(Sample{bytes:60,offset_ns:2,query_ns:1,monotonic_window_ns:None}));
    a.periodic(Ok(sample(60,3))); // ties retain the first observation
    let r=a.finish(Ok(sample(70,4)),0);
    assert_eq!(r.peak_monotonic_window_ns,None);
    assert_eq!(r.peak_offset_ns,2);
    let mut a=Aggregate::new(".".into(),sample(100,0));
    a.periodic(Ok(sample(80,1)));
    let r=a.finish(Ok(sample(50,2)),0);
    assert_eq!(r.peak_monotonic_window_ns,Some([102,103]));
}
