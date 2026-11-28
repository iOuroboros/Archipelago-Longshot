"""Compile and test a candidate with Longshot's versioned Windows build tools."""
from pathlib import Path
import os
import subprocess
import sys

def main(source, candidate, romfs, exefs):
    os.chdir(source)
    sys.path.insert(0,str(source/'scripts'))
    os.environ['LONGSHOT_DEV_HOME']=str(candidate.parents[1]/'development')
    from devtools import build
    py,env=build.environment()
    build.windows_prebuilt(str(source))
    tools=Path(env['LONGSHOT_MINGW'])/'bin'
    env['PATH']=str(tools)+os.pathsep+env.get('PATH','')
    def run(args):
        subprocess.run([py,'-I','-u',*map(str,args)],env=env,cwd=source,check=True)
    for test,option,compiler in [('event_delivery','--cc','clang.exe'),
                                ('snapshot_transport','--cc','clang.exe'),
                                ('connection_preferences','--cxx','clang++.exe')]:
        run(['tests/test_ap_'+test+'.py',option,tools/compiler])
    run(['nx2/make_game.py','--check','--exefs',exefs,'--work',candidate/'work'])
    run(['nx2/make_game.py','--romfs',romfs,'--exefs',exefs,'--romfs-in-place',
         '--out',candidate/'Game','--work',candidate/'work','--no-prepare-shaders'])
if __name__=='__main__':
    main(*map(Path,sys.argv[1:]))
