"""Stage a new native build beside the current one. The game never runs from a staging directory."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
UPSTREAM = 'https://git.magicbean.dev/MagicBeanDev/Longshot.git'
BASE = '1dbf91508e9c4d0b24c2c6c28b7dc7415d37606f'


def git(*args, cwd=None, timeout=None):
    result = subprocess.run(['git', *map(str,args)], cwd=cwd, check=True, capture_output=True,
                            text=True, timeout=timeout, env=dict(os.environ, GIT_TERMINAL_PROMPT='0'))
    return result.stdout.strip()


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False) as f:
        json.dump(data, f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


@contextmanager
def exclusive(home):
    home.mkdir(parents=True, exist_ok=True)
    with (home/'session.lock').open('a+b') as handle:
        handle.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as err:
            raise RuntimeError('Close the other Longshot AP launcher or game and retry.') from err
        yield


class IncompatiblePatch(RuntimeError):
    pass

def stage(home, config, revision, previous, build, *, url=UPSTREAM, base=BASE):
    if not re.fullmatch('[a-f0-9]{40}', revision):
        raise ValueError('Invalid upstream commit')
    builds = home/'builds'
    builds.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='candidate-', dir=builds) as temp:
        candidate = Path(temp)
        source = candidate/'source'
        source.mkdir()
        if revision == base:
            with ZipFile(HERE/'source/upstream.zip') as archive:
                archive.extractall(source)
        else:
            git('init','--quiet',source)
            git('fetch','--no-tags',url,'refs/heads/main',cwd=source,timeout=300)
            git('merge-base','--is-ancestor',previous,revision,cwd=source)
            git('checkout','--quiet','--detach',revision,cwd=source)
        patch = HERE/'source/longshot-ap.patch'
        try:
            git('apply','--whitespace=nowarn','--check',patch,cwd=source)
        except subprocess.CalledProcessError as error:
            raise IncompatiblePatch(error.stderr.strip()) from error
        git('apply','--whitespace=nowarn','--apply',patch,cwd=source)
        build(source,candidate,config)
        for filename in ('longshot.exe','longshot_vk.dll'):
            f=candidate/'Game'/filename
            if not f.is_file() or f.stat().st_size==0:
                raise RuntimeError('Incomplete candidate build: '+filename)
        installed = builds/revision
        if installed.exists():
            raise ValueError('An inactive build already exists at '+str(installed))
        # Only the runtime is promoted. Rehydrate sources from the release or upstream when rebuilding.
        (candidate/'Game').rename(installed)


def native_build(source, candidate, config):
    if os.name != 'nt':
        raise RuntimeError('The public game build targets Windows x64.')
    log = candidate.parent.parent/'last-build.log'
    with log.open('w',encoding='utf-8') as output:
        subprocess.run([sys.executable,'-I',str(HERE/'build_windows.py'),str(source),str(candidate),
                        config['romfs'],config['exefs']],stdout=output,stderr=subprocess.STDOUT,check=True)


def update(home, state, *, force=False, upstream=UPSTREAM, base=BASE, build=native_build):
    current=state.get('active')
    def select(revision):
        if revision != current:
            history=state.setdefault('parent',{})
            if not (home/'builds'/revision).is_dir():
                stage(home,state,revision,current or base,build,url=upstream,base=base)
                history[revision]=current
            else:
                ancestor=history.get(revision)
                while ancestor is not None and ancestor!=current:
                    ancestor=history.get(ancestor)
                if revision not in history or ancestor!=current:
                    raise ValueError('Previously built revision is not a recorded descendant of the active runtime')
                for f in ('longshot.exe','longshot_vk.dll'):
                    if not (home/'builds'/revision/f).is_file():
                        raise ValueError('Previously built runtime is incomplete')
            state.pop('incompatible',None)
            state.update(active=revision,previous=current)
            write(home/'settings.json',state)
        return home/'builds'/revision
    if not current:
        return select(base)
    if state.get('auto',True) or force:
        try:
            revision=git('ls-remote','--exit-code',upstream,'refs/heads/main',timeout=10).split()[0]
            if not re.fullmatch('[0-9a-f]{40}',revision):
                raise ValueError('Invalid upstream revision')
            if revision==state.get('incompatible') and not force:
                return home/'builds'/current
            if revision!=current:
                print('Building the upstream update. Progress is in last-build.log.',flush=True)
                return select(revision)
        except IncompatiblePatch as err:
            state['incompatible']=revision
            write(home/'settings.json',state)
            print('Upstream needs an AP port. Keeping the current build.',err,flush=True)
        except (OSError,RuntimeError,ValueError,subprocess.SubprocessError) as err:
            print('Update deferred. Using the current build.',getattr(err,'stderr',None) or str(err),flush=True)
    return home/'builds'/current


def rollback(home,state):
    previous=state.get('previous')
    if not previous or not all((home/'builds'/previous/f).is_file() for f in ('longshot.exe','longshot_vk.dll')):
        raise ValueError('There is no previous complete build.')
    state.update(active=previous,previous=state['active'],auto=False)
    write(home/'settings.json',state)
