#!/usr/bin/env python3
"""Collect license metadata and upstream notices for all locked Cargo packages.
Conservative inventory, not a legal compliance determination. No network.
"""
import json, pathlib, re, subprocess, sys, shutil

def collect(metadata, dest):
    dest=pathlib.Path(dest)
    packages=sorted((p for p in metadata['packages'] if p['source'] is not None),key=lambda p:(p['name'],p['version']))
    if not packages: raise ValueError('no dependencies in cargo metadata')
    dest.mkdir()
    inventory=[]
    for p in packages:
        name,version=p['name'],p['version']
        if not re.fullmatch(r'[A-Za-z0-9_-]+',name) or not re.fullmatch(r'[A-Za-z0-9.+-]+',version): raise ValueError('unsafe package name/version')
        root=pathlib.Path(p['manifest_path']).resolve().parent
        target=dest/f'{name}-{version}'; target.mkdir()
        files={f.name:f for f in root.iterdir() if f.is_file() and re.match(r'^(LICENSE|LICENCE|COPYING|NOTICE|COPYRIGHT)([._-]|$)',f.name,re.I)}
        if p.get('license_file'):
            f=(root/p['license_file']).resolve(strict=True)
            if not f.is_relative_to(root) or not f.is_file(): raise ValueError(f'license outside package: {name}')
            if f.name in files and files[f.name].resolve()!=f: raise ValueError(f'license name collision: {name}')
            files[f.name]=f
        if not files: raise ValueError(f'no upstream notice files for {name}-{version}; manual review required')
        for n,f in sorted(files.items()):
            if not f.resolve().is_relative_to(root): raise ValueError(f'notice outside package: {name}')
            shutil.copyfile(f,target/n)
        inventory.append(dict(name=name,version=version,license=p.get('license'),files=sorted(files)))
    (dest/'inventory.json').write_text(json.dumps(inventory,indent=2)+'\n')
    return inventory

if __name__=='__main__':
    if len(sys.argv)!=2: raise SystemExit('usage: dependency_notices.py NEW_DIRECTORY')
    metadata=json.loads(subprocess.check_output(['cargo','metadata','--format-version','1','--locked','--offline']))
    print('Dependency notice inventory:',len(collect(metadata,sys.argv[1])),'packages')
