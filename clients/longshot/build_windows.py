"""Compile and test a candidate with Longshot's versioned Windows build tools."""
from pathlib import Path
import os
import shutil
import subprocess
import sys

def main(source, candidate, romfs, exefs):
    os.chdir(source)
    sys.path.insert(0,str(source/'scripts'))
    os.environ['LONGSHOT_DEV_HOME']=str(candidate.parents[1]/'development')
    from devtools import build
    modern = (source/'builder/crates/longshot-builder/Cargo.toml').is_file()
    if modern:
        if not os.environ.get('LONGSHOT_CARGO') and not shutil.which('cargo'):
            raise RuntimeError("The updated Longshot builder needs Rust and Cargo. See docs/guide_en.md, Updates and saves.")
        py, env = sys.executable, build.environment(tree=str(source))
    else:
        py, env = build.environment()
        build.windows_prebuilt(str(source))
    tools=Path(env['LONGSHOT_MINGW'])/'bin'
    env['PATH']=str(tools)+os.pathsep+env.get('PATH','')
    def run(args):
        subprocess.run([py,'-I','-u',*map(str,args)],env=env,cwd=source,check=True)
    for test,option,compiler in [('event_delivery','--cc','clang.exe'),
                                ('snapshot_transport','--cc','clang.exe'),
                                ('deathlink','--cc','clang.exe'),
                                ('connection_preferences','--cxx','clang++.exe')]:
        run(['tests/test_ap_'+test+'.py',option,tools/compiler])
    if modern:
        # The Windows builder accepts a single dump root. Junctions give it a
        # temporary view when the player's two folders live on different drives.
        import _winapi
        dump = candidate/'dump'
        dump.mkdir()
        _winapi.CreateJunction(str(romfs.resolve()), str(dump/'romfs'))
        _winapi.CreateJunction(str(exefs.resolve()), str(dump/'exefs'))
        cmd = build.packs_cmd(str(source), 'run', '--') + [
            'build', '--game', str(dump), '--out', str(candidate/'Game'),
            '--work', str(candidate/'work'), '--language', 'en-US',
            '--upscaler', build.upscalers(env), '--no-prepare-shaders']
        subprocess.run(cmd, env=env, cwd=source, check=True)
        return
    run(['nx2/make_game.py','--check','--exefs',exefs,'--work',candidate/'work'])
    run(['nx2/make_game.py','--romfs',romfs,'--exefs',exefs,'--romfs-in-place',
         '--out',candidate/'Game','--work',candidate/'work','--no-prepare-shaders'])
if __name__=='__main__':
    main(*map(Path,sys.argv[1:]))
