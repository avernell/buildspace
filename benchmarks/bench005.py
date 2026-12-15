#!/usr/bin/env python3
"""BUILD-005: clock-bracketed pulses and balanced paired workload measurements."""
import argparse, hashlib, json, os, pathlib, platform, random, statistics, subprocess, sys, tempfile, time
import bench004 as old
MIB=1024**2
CLOCK=time.CLOCK_MONOTONIC
now=lambda: time.clock_gettime_ns(CLOCK)
# Explicitly use the same clock as the Rust implementation.
PULSE=old.PULSE.replace('time.monotonic_ns()', 'time.clock_gettime_ns(time.CLOCK_MONOTONIC)')
CPU='''import hashlib,sys,time,json
start=time.process_time_ns(); digest=hashlib.pbkdf2_hmac("sha256",b"buildspace",b"benchmark",int(sys.argv[1])); end=time.process_time_ns()
print(json.dumps(dict(digest=digest.hex(),cpu_ns=end-start)))'''
def classify(ref,v,size):
 drop=ref['before']-ref['after']; end_drop=ref['before']-ref['end_available']
 valid=abs(drop-size)<=size*.1 and abs(end_drop-drop)<=size*.1 and abs(ref['recovered']-ref['before'])<=size*.1
 window=v.get('peak_monotonic_window_ns')
 assert window is None or (isinstance(window,list) and len(window)==2 and all(type(t)==int and t>=0 for t in window) and window[0]<=window[1]),window
 amplitude=valid and v['peak_available_drop_bytes']>=.9*drop
 certified=amplitude and window is not None and ref['start']<=window[0]<=window[1]<=ref['end']
 return dict(valid_reference=valid,amplitude_detected=amplitude,certified_detection=certified,peak_window_ns=window,verified_drop_bytes=drop)
def procstat():
 with open('/proc/stat') as f: a=list(map(int,f.readline().split()[1:9]))
 return a
def busy(a,b):
 d=[y-x for x,y in zip(a,b)]; total=sum(d)
 return 100*(total-d[3]-d[4])/total if total>0 and min(d)>=0 else None
def run_mode(b,path,cmd,mode):
 a=procstat()
 if mode=='monitored':
  r,stdout=old.observe(b,[path],cmd,90); v=r['report']['views'][0]
  assert 'peak_monotonic_window_ns' in v,'BUILD-005 patch missing'
 else:
  p,t,e=old.invoke(cmd,90);stdout=p.stdout;r={'wall_ns':e-t}
 r['system_busy_percent']=busy(a,procstat());r['child_result']=json.loads(stdout) if stdout.strip() else None
 return r
def paired(b,path,cmd,order,kind,trial):
 r={'kind':kind,'trial':trial,'order':order}
 for mode in order:r[mode]=run_mode(b,path,cmd,mode)
 m,d=r['monitored'],r['direct'];j=m['report'];r['monitor_cpu_percent_one_core']=100*j['monitor_cpu_ns']/j['command_duration_ns'] if j['monitor_cpu_ns'] is not None and j['command_duration_ns'] else None
 r['wall_overhead_percent']=100*(m['wall_ns']/d['wall_ns']-1)
 if kind=='cpu':
  assert m['child_result']['digest']==d['child_result']['digest'],'Workload differs'
  r['child_cpu_overhead_percent']=100*(m['child_result']['cpu_ns']/d['child_result']['cpu_ns']-1)
 return r
def summarize(data):
 perf={}
 for kind in ('idle','cpu'):
  rows=[r for r in data['performance'] if r['kind']==kind]; vals=[r['wall_overhead_percent'] for r in rows]; cp=[r['monitor_cpu_percent_one_core'] for r in rows if r['monitor_cpu_percent_one_core'] is not None]
  p={'wall_overhead_percent':old.summary(vals),'monitor_cpu_percent_one_core':old.summary(cp),'order_medians':{mode:old.med([r['wall_overhead_percent'] for r in rows if r['order'][0]==mode]) for mode in ('direct','monitored')},'system_busy_percent':{mode:old.summary([r[mode]['system_busy_percent'] for r in rows if r[mode]['system_busy_percent'] is not None]) for mode in ('direct','monitored')}}
  if kind=='cpu':p['child_cpu_overhead_percent']=old.summary([r['child_cpu_overhead_percent'] for r in rows])
  if len(vals)>1:
   rng=random.Random(125); bs=sorted(statistics.median(rng.choices(vals,k=len(vals))) for _ in range(2000));p['descriptive_bootstrap_median_95pct']=[bs[50],bs[1949]]
  perf[kind]=p
 pulses={}
 for interval in (10,50):
  for dwell in (20,50,100):
   rows=[r for r in data['pulses'] if (r['interval_ms'],r['dwell_ms'])==(interval,dwell)];valid=[r for r in rows if r['valid_reference']]
   pulses[f'{interval}/{dwell}']={'attempted':len(rows),'valid_reference':len(valid),'amplitude':sum(r['amplitude_detected'] for r in valid),'certified':sum(r['certified_detection'] for r in valid)}
 gates={}
 if not data['quick']:
  for kind,n in [('idle',10),('cpu',12)]:
   rows=[r for r in data['performance'] if r['kind']==kind];p=perf[kind];m=p['wall_overhead_percent']['median'];cpu=p['monitor_cpu_percent_one_core']
   gates[kind+'_wall_le_2pct']='pass' if len(rows)==n and m<=2 and all(r['direct']['wall_ns']>= (1e9 if kind=='idle' else 3e9) for r in rows) else 'not_demonstrated'
   gates[kind+'_monitor_cpu_lt_1pct']='pass' if cpu['n']==n and cpu['median']<1 else 'not_demonstrated'
  for dwell in (50,100):
   p=pulses[f'10/{dwell}'];gates[f'10ms_{dwell}ms_pulse']='pass' if p['valid_reference']>=30 and p['certified']/p['valid_reference']>=.95 else 'not_demonstrated'
 return dict(performance=perf,pulses=pulses,gates=gates)
def main():
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('binary',type=pathlib.Path);ap.add_argument('output',type=pathlib.Path);ap.add_argument('--directory',type=pathlib.Path,default=pathlib.Path.home());ap.add_argument('--quick',action='store_true');a=ap.parse_args()
 if os.geteuid()==0:ap.error('run as ordinary user')
 b=a.binary.resolve(strict=True);root=a.directory.resolve(strict=True);out=a.output.resolve()
 if not root.is_dir() or old.available(root)<256*MIB:ap.error('need 256 MiB available')
 data=dict(schema=2,version=old.invoke([str(b),'--version'],5)[0].stdout.decode().strip(),binary_sha256=hashlib.sha256(b.read_bytes()).hexdigest(),environment=dict(kernel=platform.release(),architecture=platform.machine(),logical_cpus=os.cpu_count(),filesystem=old.fsinfo(root),python=platform.python_version()),quick=a.quick,seed=20261215,performance=[],pulses=[],status='running');rng=random.Random(data['seed'])
 with out.open('x') as f:
  def save():
   data['summary']=summarize(data);f.seek(0);json.dump(data,f,indent=2);f.truncate();f.flush()
  save()
  try:
   with tempfile.TemporaryDirectory(prefix='buildspace-b005-',dir=root) as tmp:
    p=pathlib.Path(tmp); iterations=10000 if a.quick else 4_000_000
    if not a.quick:
     for _ in range(4):
      _,t,e=old.invoke([sys.executable,'-c',CPU,str(iterations)],90)
      if 4e9<=e-t<=7e9:break
      iterations=min(100_000_000,max(1,int(iterations*5e9/max(1,e-t))))
    data['cpu_workload_iterations']=iterations
    for kind,n,cmd in [('idle',10,[sys.executable,'-c',f'import time; time.sleep({.1 if a.quick else 3})']),('cpu',12,[sys.executable,'-c',CPU,str(iterations)])]:
     orders=[['direct','monitored'],['monitored','direct']]*(1 if a.quick else n//2);rng.shuffle(orders)
     for i,order in enumerate(orders):
      r=paired(b,p,cmd,order,kind,i+1);data['performance'].append(r);save();print(kind,i+1,round(r['wall_overhead_percent'],3),flush=True)
    jobs=[(i,d) for i,n in [(10,30),(50,10)] for d in (20,50,100) for _ in range(1 if a.quick else n)];rng.shuffle(jobs)
    for k,(interval,dwell) in enumerate(jobs):
     if old.available(p)<128*MIB:raise RuntimeError('free-space threshold')
     phase=rng.randrange(25,76);size=16*MIB
     m,stdout=old.observe(b,[p],[sys.executable,'-c',PULSE,str(p/'pulse'),str(dwell),str(phase),str(size)],15,interval);ref=json.loads(stdout);v=m['report']['views'][0];assert 'peak_monotonic_window_ns' in v,'BUILD-005 patch missing'
     row=classify(ref,v,size);row.update(interval_ms=interval,dwell_ms=dwell,phase_ms=phase,reference=ref,measurement=m);data['pulses'].append(row);save()
     if (k+1)%10==0 or a.quick:print('pulses',k+1,'/',len(jobs),flush=True)
   data['status']='completed'
  except (Exception,KeyboardInterrupt) as e:data['status']='interrupted_or_failed';data['error']=repr(e);raise
  finally:save()
 print(json.dumps(data['summary'],indent=2));print('Results:',out)
if __name__=='__main__':main()
