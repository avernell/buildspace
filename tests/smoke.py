"""Small opt-in local smoke tests, no system configuration changes."""
import json, os, pathlib, subprocess, tempfile, sys, signal, time
binary = pathlib.Path(sys.argv[1]).resolve(strict=True)
with tempfile.TemporaryDirectory(prefix='buildspace-smoke-') as temp:
    d=pathlib.Path(temp)
    def run(*args, expected=0):
        p=subprocess.run([str(binary),*args],capture_output=True,timeout=15)
        assert p.returncode==expected,(args,p.returncode,p.stderr)
        return p
    r=d/'ok.json'
    p=run('--path',str(d),'--path',str(d),'--json','--report',str(r),'--',sys.executable,'-c','print("child stdout")')
    assert p.stdout==b'child stdout\n' and p.stderr==b''
    j=json.loads(r.read_text()); assert j['monitor_status']=='complete' and len(j['views'])==2 and j['child']['code']==0
    assert r.stat().st_mode & 0o077 == 0
    old=r.read_bytes(); run('--report',str(r),'--','true',expected=125);assert r.read_bytes()==old
    run('--path',str(d/'missing'),'--','true',expected=125)
    run('--',str(d/'nonexistent'),expected=127)
    run('--',sys.executable,'-c','raise SystemExit(42)',expected=42)
    run('--',sys.executable,'-c','import os,signal; os.kill(os.getpid(),signal.SIGTERM)',expected=143)
    marker=d/'ready'; sr=d/'signal.json'
    p=subprocess.Popen([str(binary),'--json','--report',str(sr),'--',sys.executable,'-c','import pathlib,sys,time; pathlib.Path(sys.argv[1]).touch(); time.sleep(10)',str(marker)],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    try:
        deadline=time.monotonic()+5
        while not marker.exists() and time.monotonic()<deadline and p.poll() is None: time.sleep(.01)
        assert marker.exists(),'child did not start'
        p.send_signal(signal.SIGTERM);p.communicate(timeout=5);assert p.returncode==143,p.returncode
        assert json.loads(sr.read_text())['child']['signal']==15
    finally:
        if p.poll() is None: p.kill();p.communicate()
print('Smoke checks passed (basic cases only).')
