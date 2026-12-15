#!/usr/bin/env python3
"""BuildSpace BUILD-004: native benchmark; standard library only, no sudo."""
import argparse, hashlib, json, math, os, pathlib, platform, random, shutil, statistics, subprocess, sys, tempfile, time

MIB=1024**2
PULSE = '''import time, os, sys, json
first=time.monotonic_ns()
p=sys.argv[1]; dwell=int(sys.argv[2]); phase=int(sys.argv[3]); size=int(sys.argv[4])
def available():
 s=os.statvfs(os.path.dirname(p)); return s.f_bavail*s.f_frsize
fd=os.open(p,os.O_CREAT|os.O_EXCL|os.O_RDWR,0o600)
try:
 time.sleep(phase/1000)
 before=available(); os.posix_fallocate(fd,0,size); after=available(); start=time.monotonic_ns()
 time.sleep(dwell/1000)
 end_available=available(); end=time.monotonic_ns()
finally:
 os.close(fd); os.unlink(p)
recovered=available()
print(json.dumps(dict(first=first,start=start,end=end,before=before,after=after,end_available=end_available,recovered=recovered)))
'''
CPU = 'import hashlib,sys; hashlib.pbkdf2_hmac("sha256",b"buildspace",b"benchmark",int(sys.argv[1]))'

def med(v): return statistics.median(v) if v else None
def p95(v): return sorted(v)[math.ceil(.95*len(v))-1] if v else None
def summary(v): return dict(n=len(v),median=med(v),p95=p95(v),maximum=max(v) if v else None,minimum=min(v) if v else None)
def available(p):
 s=os.statvfs(p); return s.f_bavail*s.f_frsize

def fsinfo(p):
 try:
  r=subprocess.run(['findmnt','-J','-T',str(p),'-o','FSTYPE'],capture_output=True,text=True,timeout=5,check=True)
  return json.loads(r.stdout)['filesystems'][0]['fstype']
 except (OSError,ValueError,KeyError,IndexError,subprocess.SubprocessError): return 'unknown'

def invoke(cmd, timeout):
 t=time.monotonic_ns(); p=subprocess.run(cmd,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout); end=time.monotonic_ns()
 if p.returncode: raise RuntimeError(f'command failed ({p.returncode}): {p.stderr.decode(errors="replace")[:500]}')
 return p,t,end

def observe(b, paths, cmd, timeout, interval=10):
 args=[str(b),'--json','--interval-ms',str(interval)]
 for p in paths: args.extend(['--path',str(p)])
 p,t,end=invoke(args+['--']+cmd,timeout)
 j=json.loads(p.stderr)
 assert j['schema_version']==1 and j['scope']=='filesystem_view' and j['monitor_status']=='complete', j
 assert j['child']==dict(kind='exited',code=0,signal=None) and j['requested_interval_ms']==interval
 assert [v['path'] for v in j['views']]==list(map(str,paths))
 for i,v in enumerate(j['views']):
  a,m,f=(v[k] for k in ('baseline_available_bytes','minimum_available_bytes','final_available_bytes'))
  assert m<=min(a,f) and a-m==v['peak_available_drop_bytes'] and a-f==v['final_available_drop_bytes'] and f-m==v['available_rebound_from_min_bytes']
  assert v['coverage']=='complete' and v['error_count']==0 and v['periodic_failures']==0
  v['path']=f'view-{i+1}'  # do not store absolute home paths in exported results
 return dict(wall_ns=end-t,report=j,launch_lower_ns=t,return_upper_ns=end),p.stdout

def perf_row(b,paths,cmd,rng,timeout):
 order=['direct','monitored'];rng.shuffle(order); row={'order':order}
 for mode in order:
  if mode=='direct':
   _,t,e=invoke(cmd,timeout); row['direct_wall_ns']=e-t
  else: row['monitored'],_=observe(b,paths,cmd,timeout)
 r=row['monitored']['report']; cpu=r['monitor_cpu_ns']; duration=r['command_duration_ns']
 row['cpu_percent_one_core']=100*cpu/duration if cpu is not None and duration else None
 row['wall_overhead_percent']=100*(row['monitored']['wall_ns']/row['direct_wall_ns']-1)
 return row

def pulse_row(b,p,dwell,interval,rng):
 phase=rng.randrange(25,76);size=16*MIB
 row,stdout=observe(b,[p.parent],[sys.executable,'-c',PULSE,str(p),str(dwell),str(phase),str(size)],15,interval)
 ref=json.loads(stdout); v=row['report']['views'][0]; drop=ref['before']-ref['after']; drop_end=ref['before']-ref['end_available']
 # Independent before/after readings establish a visible, stable allocation.
 valid=abs(drop-size)<=size*.1 and abs(drop_end-drop)<=size*.1 and abs(ref['recovered']-ref['before'])<=size*.1
 # Rust exposes relative peak time, not the origin. Bound origin between
 # parent launch and the first timestamp in the child; certify only if the
 # entire possible peak-time interval lies within the verified dwell.
 lower=row['launch_lower_ns']+v['peak_offset_ns']; upper=ref['first']+v['peak_offset_ns']
 amplitude=valid and v['peak_available_drop_bytes']>=.9*drop
 within=lower>=ref['start'] and upper<=ref['end']
 possible=upper>=ref['start'] and lower<=ref['end']
 return dict(interval_ms=interval,dwell_ms=dwell,phase_ms=phase,reference=ref,verified_drop_bytes=drop,valid_reference=valid,amplitude_detected=amplitude,certified_detection=amplitude and within,possible_detection=amplitude and possible,peak_time_bounds_ns=[lower,upper],measurement=row)

def describe(data,full):
 results={}
 for kind in ('idle-1','cpu-1','idle-2','idle-4'):
  rows=[r for r in data['performance'] if r['kind']==kind]; cp=[r['cpu_percent_one_core'] for r in rows if r['cpu_percent_one_core'] is not None]; wall=[r['wall_overhead_percent'] for r in rows]; gaps=[v['max_success_gap_ns']/1e6 for r in rows for v in r['monitored']['report']['views']]
  results[kind]={'cpu_percent_one_core':summary(cp),'wall_overhead_percent':summary(wall),'per_view_run_max_gap_ms':summary(gaps),'skipped_deadlines_total_per_view':sum(v['skipped_deadlines'] for r in rows for v in r['monitored']['report']['views'])}
 pulse={}
 for interval in (10,50):
  for dwell in (20,50,100):
   rows=[r for r in data['pulses'] if r['interval_ms']==interval and r['dwell_ms']==dwell]; valid=[r for r in rows if r['valid_reference']]; n=len(valid)
   pulse[f'{interval}/{dwell}']={'attempted':len(rows),'valid_reference':n,'amplitude_detected':sum(r['amplitude_detected'] for r in valid),'certified_detection':sum(r['certified_detection'] for r in valid),'possible_detection':sum(r['possible_detection'] for r in valid),'certified_rate':sum(r['certified_detection'] for r in valid)/n if n else None}
 gate={}
 if full:
  c=results['idle-1']['cpu_percent_one_core']; gate['idle_monitor_cpu_lt_1pct']='pass' if c['n']==10 and c['median']<1 else 'not_demonstrated'
  for kind in ('idle-1','cpu-1'):
   x=results[kind]['wall_overhead_percent']; rows=[r for r in data['performance'] if r['kind']==kind]; gate[kind+'_wall_median_le_2pct']='pass' if x['n']==10 and x['median']<=2 and all(r['direct_wall_ns']>=1e9 for r in rows) else 'not_demonstrated'
  for dwell in (50,100):
   x=pulse[f'10/{dwell}'];gate[f'10ms_{dwell}ms_pulse']='pass' if x['valid_reference']>=30 and x['certified_rate']>=.95 else 'not_demonstrated'
 return {'performance':results,'pulses':pulse,'gates':gate}

def main():
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('binary',type=pathlib.Path);ap.add_argument('output',type=pathlib.Path);ap.add_argument('--directory',type=pathlib.Path,default=pathlib.Path.home());ap.add_argument('--quick',action='store_true',help='plumbing only; never qualifies acceptance gates');a=ap.parse_args()
 if os.geteuid()==0: ap.error('run as ordinary user')
 b=a.binary.resolve(strict=True);out=a.output.resolve();root=a.directory.resolve(strict=True)
 if not root.is_dir() or available(root)<256*MIB: ap.error('choose local writable directory with >=256 MiB available')
 version=invoke([str(b),'--version'],5)[0].stdout.decode().strip();rng=random.Random(20261214)
 data={'schema':1,'version':version,'binary_sha256':hashlib.sha256(b.read_bytes()).hexdigest(),'environment':{'kernel':platform.release(),'architecture':platform.machine(),'logical_cpus':os.cpu_count(),'filesystem':fsinfo(root),'python':platform.python_version()},'seed':20261214,'quick':a.quick,'performance':[],'pulses':[],'status':'running'}
 # Exclusive creation; never overwrite existing result. Checkpoint via same file handle.
 with out.open('x',encoding='utf-8') as f:
  def save():
   data['summary']=describe(data,not a.quick);f.seek(0);json.dump(data,f,indent=2);f.truncate();f.flush()
  save()
  try:
   with tempfile.TemporaryDirectory(prefix='buildspace-bench-',dir=root) as tmp:
    p=pathlib.Path(tmp);paths=[p]
    for k in range(3): (p/str(k)).mkdir();paths.append(p/str(k))
    # Same filesystem alias views: measures scale with view count, not distinct devices.
    idle=[sys.executable,'-c',f'import time;time.sleep({.15 if a.quick else 10})']
    iterations=10000 if a.quick else 1000000
    if not a.quick:
     for _ in range(4):
      _,t,e=invoke([sys.executable,'-c',CPU,str(iterations)],60)
      if e-t>=1.3e9: break
      iterations=min(50_000_000,max(iterations+1,int(iterations*1.6e9/max(1,e-t))))
    data['cpu_workload_iterations']=iterations
    for kind,count,views,cmd in [('idle-1',10,1,idle),('cpu-1',10,1,[sys.executable,'-c',CPU,str(iterations)]),('idle-2',3,2,idle),('idle-4',3,4,idle)]:
     for i in range(1 if a.quick else count):
      r=perf_row(b,paths[:views],cmd,rng,60);r.update(kind=kind,trial=i+1);data['performance'].append(r);save();print(kind,i+1,'CPU %',r['cpu_percent_one_core'],'wall overhead %',round(r['wall_overhead_percent'],3),flush=True)
    jobs=[(i,d) for i,n in [(10,30),(50,10)] for d in (20,50,100) for _ in range(1 if a.quick else n)];rng.shuffle(jobs)
    for k,(interval,dwell) in enumerate(jobs):
     if available(p)<128*MIB: raise RuntimeError('free-space safety threshold reached')
     r=pulse_row(b,p/'pulse',dwell,interval,rng);data['pulses'].append(r);save()
     if (k+1)%10==0 or a.quick: print('pulses',k+1,'/',len(jobs),flush=True)
   data['status']='completed'
  except (Exception,KeyboardInterrupt) as e:
   data['status']='interrupted_or_failed';data['error']=repr(e);raise
  finally: save()
 print(json.dumps(data['summary'],indent=2));print('Results:',out)
if __name__=='__main__':main()
