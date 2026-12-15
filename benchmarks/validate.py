#!/usr/bin/env python3
"""Targeted BUILD-006 confirmation; no root, no source changes, no mounts."""
import argparse, hashlib, json, os, pathlib, platform, random, statistics, subprocess, sys, tempfile, time
import bench004 as old
import bench005 as prev
MIB=1024**2
PULSE='''import os, sys, json, time
p, dwell, phase, size=sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
now=lambda:time.clock_gettime_ns(time.CLOCK_MONOTONIC)
def available():
 s=os.statvfs(os.path.dirname(p)); return s.f_bavail*s.f_frsize
fd=os.open(p, os.O_CREAT|os.O_EXCL|os.O_RDWR,0o600)
try:
 time.sleep(phase/1000)
 before=available(); allocation_start=now(); os.posix_fallocate(fd,0,size); allocation_end=now()
 blocks=os.fstat(fd).st_blocks*512
 after=available(); verified_start=now(); time.sleep(dwell/1000)
 end_available=available(); verified_end=now(); release_start=now()
finally:
 os.close(fd); os.unlink(p)
release_end=now(); recovered=available()
print(json.dumps(dict(before=before,after=after,end_available=end_available,recovered=recovered,allocated_bytes=blocks,allocation_start=allocation_start,allocation_end=allocation_end,verified_start=verified_start,verified_end=verified_end,release_start=release_start,release_end=release_end)))'''

def classify(ref,v,size):
 times=[ref[k] for k in ('allocation_start','allocation_end','verified_start','verified_end','release_start','release_end')]
 assert times==sorted(times) and all(type(t)==int and t>=0 for t in times)
 drop=ref['before']-ref['after']; enddrop=ref['before']-ref['end_available']
 valid=(ref['allocated_bytes']>=size and abs(drop-size)<=size*.1 and abs(enddrop-drop)<=size*.1 and abs(ref['recovered']-ref['before'])<=size*.1)
 w=v['peak_monotonic_window_ns']; assert w is None or (len(w)==2 and all(type(t)==int and t>=0 for t in w) and w[0]<=w[1])
 amp=valid and v['peak_available_drop_bytes']>=.9*drop
 def inside(a,b): return bool(amp and w is not None and ref[a]<=w[0]<=w[1]<=ref[b])
 return dict(valid_reference=valid,amplitude_detected=amp,verified_dwell=inside('verified_start','verified_end'),allocated_dwell=inside('allocation_end','release_start'),allocation_event=inside('allocation_start','release_start'),peak_window_ns=w,verified_drop_bytes=drop)

def summary(rows):
 return {k:sum(bool(r[k]) for r in rows) for k in ('valid_reference','amplitude_detected','verified_dwell','allocated_dwell','allocation_event')}

def main():
 ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('binary',type=pathlib.Path); ap.add_argument('output',type=pathlib.Path); ap.add_argument('--directory',type=pathlib.Path,default=pathlib.Path.home()); ap.add_argument('--quick',action='store_true'); ap.add_argument('--skip-cpu',action='store_true'); a=ap.parse_args()
 if os.geteuid()==0: ap.error('run as ordinary user')
 b=a.binary.resolve(strict=True); root=a.directory.resolve(strict=True); out=a.output.resolve(); rng=random.Random(612006)
 digest=hashlib.sha256(b.read_bytes()).hexdigest()
 if not a.quick and digest!='66f97e054b8702270536676ceeb8157e0ec2114f7646630bf5758c95c0657184': ap.error('expected the exact BUILD-005 benchmark binary; do not rebuild')
 if old.available(root)<256*MIB: ap.error('need 256 MiB free in main test directory')
 data=dict(schema=3,quick=a.quick,binary_sha256=digest,version=old.invoke([str(b),'--version'],5)[0].stdout.decode().strip(),environment=dict(kernel=platform.release(),architecture=platform.machine(),logical_cpus=os.cpu_count()),filesystems=[],performance=[],status='running')
 with out.open('x') as f:
  def save():
   f.seek(0); json.dump(data,f,indent=2); f.truncate(); f.flush()
  save()
  try:
   candidates=[('primary',root),('tmpfs',pathlib.Path('/dev/shm'))]
   for label,directory in candidates:
    fs=old.fsinfo(directory); entry=dict(label=label,filesystem=fs,status='running',pulses=[],summary={}); data['filesystems'].append(entry)
    mem_available=next((int(line.split()[1])*1024 for line in pathlib.Path('/proc/meminfo').read_text().splitlines() if line.startswith('MemAvailable:')),0)
    if not directory.is_dir() or not os.access(directory,os.W_OK|os.X_OK) or old.available(directory)<48*MIB or (label=='tmpfs' and (fs!='tmpfs' or mem_available<256*MIB)):
     entry['status']='skipped_unavailable'; save(); continue
    with tempfile.TemporaryDirectory(prefix='buildspace-b006-',dir=directory) as tmp:
     p=pathlib.Path(tmp); jobs=[d for d in (50,100) for _ in range(1 if a.quick else 30)]; rng.shuffle(jobs)
     for i,dwell in enumerate(jobs):
      if old.available(p)<48*MIB: raise RuntimeError('free-space threshold reached')
      phase=rng.randrange(25,76); size=16*MIB
      m,stdout=old.observe(b,[p],[sys.executable,'-c',PULSE,str(p/'pulse'),str(dwell),str(phase),str(size)],15,10)
      ref=json.loads(stdout); v=m['report']['views'][0]; r=classify(ref,v,size); r.update(dwell_ms=dwell,phase_ms=phase,reference=ref,measurement=m); entry['pulses'].append(r)
      entry['summary']={str(d):dict(attempted=len(rows),**summary(rows)) for d in (50,100) if (rows:=[r for r in entry['pulses'] if r['dwell_ms']==d])}; save()
      if (i+1)%10==0 or a.quick: print(label,'pulses',i+1,'/',len(jobs),flush=True)
    entry['status']='completed'; save()
   if not a.skip_cpu:
    with tempfile.TemporaryDirectory(prefix='buildspace-b006-cpu-',dir=root) as tmp:
     p=pathlib.Path(tmp); iterations=10000 if a.quick else 4_000_000
     if not a.quick:
      for _ in range(4):
       _,t,e=old.invoke([sys.executable,'-c',prev.CPU,str(iterations)],90)
       if 10e9<=e-t<=14e9: break
       iterations=min(100_000_000,max(1,int(iterations*12e9/max(1,e-t))))
     data['cpu_workload_iterations']=iterations
     orders=[['direct','monitored'],['monitored','direct']]*(1 if a.quick else 6); rng.shuffle(orders)
     for i,order in enumerate(orders):
      r=prev.paired(b,p,[sys.executable,'-c',prev.CPU,str(iterations)],order,'cpu',i+1); data['performance'].append(r); save(); print('cpu pair',i+1,round(r['wall_overhead_percent'],3),flush=True)
    data['cpu_summary']=prev.summarize(dict(quick=True,performance=data['performance'],pulses=[]))['performance']['cpu']
   data['status']='completed'
  except (Exception,KeyboardInterrupt) as e: data['status']='interrupted_or_failed';data['error']=repr(e);raise
  finally: save()
 print(json.dumps(dict(filesystems=[{k:v for k,v in e.items() if k!='pulses'} for e in data['filesystems']],cpu=data.get('cpu_summary')),indent=2))
 print('Results:',out)
if __name__=='__main__': main()
