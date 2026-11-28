"""Stage a new native build beside the current one. The game never runs from a staging directory."""
from contextlib import contextmanager
import hashlib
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

def stage(home, config, revision, previous, build, *, url=UPSTREAM, base=BASE, install_key=None):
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
            git('remote','add','origin',url,cwd=source)
            git('fetch','--no-tags','--filter=blob:none','origin','refs/heads/main',cwd=source,timeout=300)
            git('merge-base','--is-ancestor',previous,revision,cwd=source)
            git('checkout','--quiet','--detach',revision,cwd=source)
        modern = (source/'builder/crates/longshot-builder/Cargo.toml').is_file()
        patch = HERE/'source'/('longshot-ap-modern.patch' if modern else 'longshot-ap.patch')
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
        installed = builds/(install_key or revision)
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
    current = state.get('active')
    def fingerprint():
        h = hashlib.sha256()
        for patch in sorted((HERE/'source').glob('longshot-ap*.patch')):
            h.update(patch.read_bytes())
        return h.hexdigest()[:16]
    variant = fingerprint()
    def select(revision):
        key = revision + '.' + variant
        if key == current:
            return home/'builds'/key
        runtime = home/'builds'/key
        history = state.setdefault('parent', {})
        if not runtime.exists():
            stage(home, state, revision, current.split('.')[0] if current else base, build,
                  url=upstream, base=base, install_key=key)
            history[key] = current
        else:
            ancestor = history.get(key)
            while ancestor is not None and ancestor != current:
                ancestor = history.get(ancestor)
            if key not in history or ancestor != current:
                raise ValueError('Cached runtime is outside the active update history')
            if not all((runtime/f).is_file() for f in ('longshot.exe','longshot_vk.dll')):
                raise ValueError('Cached runtime is incomplete')
        state.pop('incompatible', None)
        state.update(active=key, previous=current)
        write(home/'settings.json', state)
        return runtime
    if current and not state.get('auto', True) and not force:
        return home/'builds'/current
    rejected = None
    try:
        revision = git('ls-remote','--exit-code',upstream,'refs/heads/main',timeout=10).split()[0]
        if not re.fullmatch('[0-9a-f]{40}',revision):
            raise ValueError('Invalid upstream revision')
        candidate = revision + '.' + variant
        if force or candidate != state.get('incompatible'):
            if candidate != current:
                print('Building the Longshot update. See last-build.log.', flush=True)
            return select(revision)
    except IncompatiblePatch as err:
        rejected = candidate
        print('This upstream revision needs an AP port.', err, flush=True)
    except (OSError, RuntimeError, IndexError, ValueError, subprocess.SubprocessError) as err:
        print('Upstream update deferred.', getattr(err,'stderr',None) or str(err), flush=True)
    # Old installations still get the new AP hooks when upstream is unavailable.
    if not current or current.split('.')[0] == base and '.' not in current:
        try:
            runtime = select(base)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as err:
            if not current:
                raise
            print('AP runtime rebuild deferred. Keeping the installed build.', err, flush=True)
            runtime = home/'builds'/current
    else:
        runtime = home/'builds'/current
    if rejected:
        state['incompatible'] = rejected
        write(home/'settings.json',state)
    return runtime


def rollback(home,state):
    previous=state.get('previous')
    if not previous or not all((home/'builds'/previous/f).is_file() for f in ('longshot.exe','longshot_vk.dll')):
        raise ValueError('There is no previous complete build.')
    state.update(active=previous,previous=state['active'],auto=False)
    write(home/'settings.json',state)
