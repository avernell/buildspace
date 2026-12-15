#!/usr/bin/env python3
"""Native integration tests, Linux; no sudo or configuration changes."""
import json, os, pathlib, signal, subprocess, sys, tempfile, time, traceback
B = os.fsencode(pathlib.Path(sys.argv[1]).resolve(strict=True))
PYTHON = os.fsencode(sys.executable)
OUT = pathlib.Path(sys.argv[2]).resolve() if len(sys.argv)>2 else pathlib.Path('build003-results.json').resolve()
results=[]

def run(*args, expected=0, **kw):
    p=subprocess.run([B,*args],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=15,**kw)
    assert p.returncode==expected, (p.returncode,expected,p.stderr[:500])
    return p

def check_report(p, code=0, sig=None):
    j=json.loads(p.read_text())
    assert j['schema_version']==1 and j['scope']=='filesystem_view'
    assert j['monitor_status']=='complete',j['monitor_status']
    assert j['child']==dict(kind='signaled' if sig else 'exited',code=None if sig else code,signal=sig),j['child']
    assert j['command_duration_ns']>=0 and j['requested_interval_ms']>=1
    assert p.stat().st_mode & 0o077 == 0
    for v in j['views']:
        a,m,f=(v[k] for k in ('baseline_available_bytes','minimum_available_bytes','final_available_bytes'))
        assert m<=min(a,f) and v['peak_available_drop_bytes']==a-m
        assert v['final_available_drop_bytes']==a-f and v['available_rebound_from_min_bytes']==f-m
        assert v['periodic_failures']==v['error_count']==0 and v['coverage']=='complete'
        assert v['max_success_gap_ns']>=0 and v['max_query_duration_ns']>=0
    return j

def case(name, fn):
    start=time.monotonic()
    try:
        details=fn() or {}
        row=dict(name=name,status='pass',details=details)
    except Exception as e:
        row=dict(name=name,status='fail',error=str(e),traceback=traceback.format_exc(limit=3))
    row['duration_s']=round(time.monotonic()-start,4)
    results.append(row)
    print(name, row['status'], row.get('error',''),flush=True)

def skip(reason):
    # Optional measurement cases use a separate status rather than false success.
    return {'skipped':reason}

with tempfile.TemporaryDirectory(prefix='buildspace-integration-') as td:
    d=pathlib.Path(td)
    def report(name): return d/(name+'.json')
    def invoke(name, *child, expected=0, sig=None, options=()):
        r=report(name); p=run('--json','--report',str(r),*options,'--',*child,expected=expected)
        return p,check_report(r,expected,sig)
    def io_test():
        r=report('io');p=run('--json','--report',str(r),'--',PYTHON,'-c','import sys; sys.stdout.buffer.write(sys.stdin.buffer.read()); sys.stderr.write("child stderr")',input=b'abc\x00\xff')
        assert p.stdout==b'abc\x00\xff' and p.stderr==b'child stderr'
        check_report(r)
    case('inherited stdin stdout stderr',io_test)
    def paths():
        opts=('--path',str(d),'--path',str(d),'--path','/dev/shm') if os.path.isdir('/dev/shm') and os.access('/dev/shm',os.R_OK|os.X_OK) else ('--path',str(d),'--path',str(d),'--path','/')
        _,j=invoke('paths',PYTHON,'-c','import time; time.sleep(.12)',options=opts)
        assert [v['path'] for v in j['views']]==list(opts[1::2]);assert all(v['periodic_attempts']>0 for v in j['views'])
        return {'views':len(j['views'])}
    case('ordered and duplicate views',paths)
    def max_paths():
        _,j=invoke('maxpaths','true',options=('--path',str(d))*16)
        assert len(j['views'])==16
        run(*('--path',str(d))*17,'--','true',expected=125)
    case('16 view limit',max_paths)
    def preflight():
        marker=d/'must-not-run'; child=(PYTHON,'-c','import pathlib,sys;pathlib.Path(sys.argv[1]).touch()',str(marker))
        existing=d/'existing';existing.write_bytes(b'keep'); sym=d/'symlink';sym.symlink_to(existing)
        for opts in [('--path',str(d/'missing')),('--path',str(existing)),('--report',str(existing)),('--report',str(sym)),('--interval-ms','60001'),('--interval-ms','0'),('--json','--json')]:
            run(*opts,'--',*child,expected=125);assert not marker.exists()
        assert existing.read_bytes()==b'keep' and sym.is_symlink()
    case('preflight prevents command and overwrite',preflight)
    def launch_errors():
        run('--',str(d/'missing-executable'),expected=127)
        f=d/'not-executable'; f.write_text('#!/bin/sh\nexit 0\n');f.chmod(0o600)
        run('--',str(f),expected=126)
    case('launch status 126 and 127',launch_errors)
    def statuses():
        for n in (0,1,42,125,126,127,255):invoke(f'exit{n}',PYTHON,'-c',f'raise SystemExit({n})',expected=n)
    case('preserves child exit codes',statuses)
    def nonutf():
        raw=b'\xff; echo not-a-shell';p,_=invoke('rawarg',PYTHON,'-c','import os,sys;print(os.fsencode(sys.argv[1]).hex())',raw)
        assert p.stdout.strip()==raw.hex().encode()
        pth=os.fsencode(td)+b'/\xff';os.mkdir(pth)
        run('--path',pth,'--','true',expected=125)
    case('byte-safe argv and path rejection',nonutf)
    def early():
        _,j=invoke('early','true',options=('--interval-ms','60000'))
        assert j['views'][0]['periodic_attempts']==0
    case('short command endpoint-only report',early)
    def full():
        with open('/dev/full','wb',buffering=0) as f:
            for child,expected in [(0,125),(42,42)]:
                p=subprocess.run([B,b'--json',b'--',PYTHON,b'-c',f'raise SystemExit({child})'.encode()],stdout=subprocess.PIPE,stderr=f,timeout=10)
                assert p.returncode==expected,(p.returncode,expected)
            p=subprocess.run([B,b'--path',os.fsencode(d/'missing'),b'--',b'true'],stderr=f,timeout=10)
            assert p.returncode==125,p.returncode
    case('broken stderr preserves status',full)
    def alloc():
        # Use the observed directory's filesystem. Other activity may distort net changes.
        st=os.statvfs(d)
        if st.f_bavail*st.f_frsize<64*1024**2:return skip('less than 64 MiB available')
        f=d/'allocated'; n=16*1024**2
        script='''import os,sys,time
p=sys.argv[1]; n=int(sys.argv[2]); time.sleep(.08)
with open(p,'wb') as f:
    for _ in range(n//1048576): f.write(b'x'*1048576)
    f.flush(); os.fsync(f.fileno()); print(os.fstat(f.fileno()).st_blocks*512,flush=True);time.sleep(.25)
os.unlink(p); time.sleep(.08)
'''
        p,j=invoke('alloc',PYTHON,'-c',script,str(f),str(n),options=('--path',str(d),'--interval-ms','10'))
        blocks=int(p.stdout);v=j['views'][0]
        assert not f.exists() and v['periodic_attempts']>0
        # Not a guaranteed assertion on shared/compressed filesystems; record observed effect.
        return {'file_allocated_bytes':blocks,'observed_peak_drop_bytes':v['peak_available_drop_bytes'],'observed_final_drop_bytes':v['final_available_drop_bytes'],'max_gap_ns':v['max_success_gap_ns'],'detected_90_percent':blocks>0 and v['peak_available_drop_bytes']>=.9*blocks}
    case('controlled temporary allocation observation',alloc)
    def forwards(sig):
        name='sig'+str(sig);r=report(name);marker=d/(name+'.ready')
        script='import pathlib,sys,time,signal;signal.signal(signal.SIGINT,signal.SIG_DFL);signal.signal(signal.SIGTERM,signal.SIG_DFL);signal.signal(signal.SIGHUP,signal.SIG_DFL);pathlib.Path(sys.argv[1]).touch();time.sleep(20)'
        p=subprocess.Popen([B,'--json','--report',str(r),'--',PYTHON,'-c',script,str(marker)],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        try:
            end=time.monotonic()+5
            while not marker.exists() and p.poll() is None and time.monotonic()<end:time.sleep(.01)
            assert marker.exists(),'child not ready'
            p.send_signal(sig);p.communicate(timeout=5);assert p.returncode==128+sig,p.returncode
            check_report(r,sig=sig)
        finally:
            if p.poll() is None:
                p.terminate()
                try:p.communicate(timeout=2)
                except subprocess.TimeoutExpired:p.kill();p.communicate(timeout=25)
    for sig in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP):
        case('forward '+sig.name,lambda sig=sig:forwards(sig))
    def descendants():
        r=report('group'); ready=d/'group.ready'; seen=d/'group.seen'
        grand='''import pathlib,signal,sys,time
ready,seen=map(pathlib.Path,sys.argv[1:]);
def stop(sig,frame):
    seen.write_text(str(sig)); raise SystemExit(0)
signal.signal(signal.SIGTERM,stop);ready.touch();time.sleep(15)
'''
        leader='''import signal,subprocess,sys
signal.signal(signal.SIGTERM,lambda s,f:None)
p=subprocess.Popen([sys.executable,'-c',sys.argv[1],*sys.argv[2:]])
raise SystemExit(p.wait())
'''
        p=subprocess.Popen([B,'--json','--report',str(r),'--',PYTHON,'-c',leader,grand,str(ready),str(seen)],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        try:
            end=time.monotonic()+5
            while not ready.exists() and p.poll() is None and time.monotonic()<end:time.sleep(.01)
            assert ready.exists(),'descendant not ready'
            p.terminate();p.communicate(timeout=5)
            received = int(seen.read_text())
            assert received == int(signal.SIGTERM), received
            assert p.returncode == 0, p.returncode
            check_report(r)
        finally:
            if p.poll() is None:
                p.terminate()
                try:p.communicate(timeout=2)
                except subprocess.TimeoutExpired:p.kill();p.communicate(timeout=20)
    case('signal reaches descendant while leader lives',descendants)
for row in results:
    if row.get('details',{}).get('skipped'):row['status']='skip'
summary={k:sum(r['status']==k for r in results) for k in ('pass','fail','skip')}
with OUT.open('x') as f:json.dump({'summary':summary,'cases':results},f,indent=2);f.write('\n')
print(summary, 'report:',OUT)
raise SystemExit(1 if summary['fail'] else 0)
