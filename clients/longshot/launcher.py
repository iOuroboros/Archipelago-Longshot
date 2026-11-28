"""Prepare, select and play an isolated generated Longshot world."""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE),str(HERE/'client/integration'),str(HERE/'client/scripts')]
from update_runtime import exclusive, rollback, update, write

MOD='Archipelago'
def choose(title, *, folder=False):
    from tkinter import Tk, filedialog
    window=Tk()
    window.withdraw()
    try:
        pick=filedialog.askdirectory if folder else filedialog.askopenfilename
        value=pick(title=title)
        return Path(value).resolve() if value else None
    finally:
        window.destroy()

def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))

def prepare(home, state, path):
    from hookshot_ap.access_contract import digest, validate_plan
    from hookshot_ap.full_plan_bridge import runtime_manifest
    from hookshot_ap.incoming_events import programs, pocket_program
    from hookshot_ap.victory_client import hashes, marker_names
    from stage_ocarina_test import prepare as compile_profile
    plan=read(path)
    validate_plan(plan)
    key=digest(plan)
    profile=home/'profiles'/key
    if state.get('soh'):
        os.environ['LONGSHOT_AP_SOH_O2R']=state['soh']
    if not profile.exists():
        profile.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=profile.parent) as temp:
            new=Path(temp)/'profile'
            compile_profile(Path(state['romfs']),path,new,MOD,preview_multiworld=True,public_seed=True)
            report=read(new/'mods'/MOD/'reward-report.json')
            manifest=runtime_manifest(plan,report['compiled'])
            rows,unknown=programs(plan)
            if report['pending'] or manifest['pending'] or unknown:
                raise ValueError('Incomplete native coverage for this seed: '+str(unknown or manifest['pending'] or report['pending'])[:400])
            names=[n for r in manifest['receipts'] for n in (r.get('intent'),r['flag']) if n]
            names.extend(n for r in rows for n in (r['intent'],r['flag'],r['permit']))
            if any(r['name']=="Link's Pocket" for r in manifest['receipts']):
                names.append(pocket_program(plan)['permit'])
            if len(hashes([marker_names(plan)[0],*names]))>4096:
                raise ValueError('This seed exceeds the native snapshot limit.')
            write(new/'slot.aplongshotplan',plan)
            write(new/'release-files.json',{p.relative_to(new).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                       for p in (new/'mods').rglob('*') if p.is_file()})
            new.rename(profile)
    if digest(read(profile/'slot.aplongshotplan')) != key:
        raise ValueError('Saved profile identity differs from the selected plan.')
    state['profile']=key
    write(home/'settings.json',state)
    print('Selected',plan['slot_name'],'in seed',plan['seed'],flush=True)
    return profile

def play(home,state,game):
    revision = game.name.split('.')[0]
    nightly = ' (nightly-895-22d0d200)' if revision == '22d0d20098d6acaf16761ec18cc7b80059b19e46' else ''
    print('Launching Longshot ' + revision[:12] + nightly, flush=True)
    from longshot_ap import launch
    from hookshot_ap.access_contract import digest
    p=home/'profiles'/state['profile']
    plan=read(p/'slot.aplongshotplan')
    if digest(plan)!=state['profile']:
        raise ValueError('Prepared slot identity changed.')
    expected=read(p/'release-files.json')
    actual={f.relative_to(p).as_posix():hashlib.sha256(f.read_bytes()).hexdigest() for f in (p/'mods').rglob('*') if f.is_file()}
    if expected!=actual:
        raise ValueError('Prepared mod files changed. Keep the profile for diagnosis.')
    mod_state=read(p/'user/mods.json')
    if not any(m.get('id')=='local/'+MOD and m.get('enabled') is True for m in mod_state['mods']):
        raise ValueError('Enable the Archipelago mod in the Mods tab before using this profile. Run the selected build with this profile to change it, then restart.')
    report=read(p/'mods'/MOD/'reward-report.json')
    asyncio.run(launch(game,p,romfs=Path(state['romfs']),full_world=(plan,report['compiled'])))

def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('action',choices=['setup','open','play','rollback','resume','prepare'])
    a.add_argument('--home',type=Path,default=Path(os.environ.get('LOCALAPPDATA',Path.home()))/'LongshotAP-Public')
    for name in ('romfs','exefs','soh','plan'):
        a.add_argument('--'+name,type=Path)
    args=a.parse_args()
    home=args.home.resolve()
    with exclusive(home):
        settings=home/'settings.json'
        state=read(settings) if settings.is_file() else {}
        if args.action=='setup':
            romfs=args.romfs or choose('Select your extracted romfs folder',folder=True)
            exefs=args.exefs or choose('Select the extracted ExeFS folder containing main',folder=True)
            if not romfs or not (romfs/'ZsDic.pack.zs').is_file() or not exefs or not (exefs/'main').is_file():
                raise ValueError('Select romfs containing ZsDic.pack.zs and the ExeFS folder containing main.')
            with (exefs/'main').open('rb') as stream:
                head=stream.read(96)
            from hookshot_ap.core import BUILD
            if head[:4]!=b'NSO0' or not head[64:96].hex().startswith(BUILD):
                raise ValueError('Unsupported executable build. See docs/guide_en.md.')
            soh=args.soh or choose('Select Archipelago-SoH 1.4.2 soh.o2r for multiworld emblems, or Cancel for solo')
            state.update(romfs=str(romfs.resolve()),exefs=str(exefs.resolve()),soh=str(soh.resolve()) if soh else None)
            write(settings,state)
            update(home,state)
            return
        if 'romfs' not in state:
            raise ValueError('Run Setup first.')
        if args.action=='rollback':
            rollback(home,state)
            print('Previous build selected. Use Resume-Updates to check upstream again.')
            return
        if args.action=='resume':
            state['auto']=True
            write(settings,state)
            update(home,state,force=True)
            return
        if args.action in ('prepare','open') or not state.get('profile'):
            path=args.plan or choose('Select your extracted .aplongshotplan slot file')
            if path is None:
                return
            prepare(home,state,path.resolve())
        if args.action!='prepare':
            play(home,state,update(home,state))

if __name__=='__main__':
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, KeyError) as e:
        print('Longshot AP stopped:',e,file=sys.stderr)
        sys.exit(1)
