from pathlib import Path
import importlib.util,json,subprocess,tempfile,zipfile
d=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('updater',d/'update_runtime.py')
u=importlib.util.module_from_spec(spec);spec.loader.exec_module(u)
def git(root,*args):
    return subprocess.check_output(['git','-C',str(root),*args],text=True).strip()
with tempfile.TemporaryDirectory() as tmp:
    r=Path(tmp);repo=r/'upstream';home=r/'home';pkg=r/'pkg'
    for folder in (repo,home,pkg/'source'):folder.mkdir(parents=True)
    u.HERE=pkg;git(repo,'init','-q','-b','main')
    git(repo,'config','user.name','local');git(repo,'config','user.email','test@example.invalid')
    def commit():
        git(repo,'add','.');git(repo,'commit','-qm','test');return git(repo,'rev-parse','HEAD')
    f=repo/'native';f.write_text('baseline\n');base=commit()
    with zipfile.ZipFile(pkg/'source/upstream.zip','w') as z:z.write(f,'native')
    def patch(kind,text):
        f.write_text(text);(pkg/'source'/kind).write_text(git(repo,'diff')+'\n');git(repo,'restore','native')
    patch('longshot-ap.patch','legacy AP\n')
    def runbuild(source,candidate,state):
        expected='modern AP\n' if (source/'builder').exists() else 'legacy AP\n'
        assert (source/'native').read_text()==expected
        g=candidate/'Game';g.mkdir()
        for fname in ('longshot.exe','longshot_vk.dll'):(g/fname).write_bytes(b'test only')
        if (source/'badbuild').exists():raise RuntimeError('injected compile failure')
    def update(url=None,force=False):
        return u.update(home,state,upstream=str(repo if url is None else url),base=base,build=runbuild,force=force)
    saved=home/'profiles/test/save';saved.parent.mkdir(parents=True);saved.write_bytes(b'kept')
    # Simulate an existing 0.1.43 installation and a previously rejected upstream SHA.
    state={'active':base,'incompatible':'old','parent':{base:None}}
    old=home/'builds'/base;old.mkdir(parents=True)
    for fname in ('longshot.exe','longshot_vk.dll'):(old/fname).write_bytes(b'old')
    a=update(r/'offline');assert a!=old and a.name.startswith(base) and state['previous']==base
    manifest=repo/'builder/crates/longshot-builder/Cargo.toml';manifest.parent.mkdir(parents=True);manifest.touch()
    f.write_text('upstream Rust\n');head=commit();patch('longshot-ap-modern.patch','modern AP\n')
    b=update();assert b.name.startswith(head) and b!=a and update()==b and update(r/'offline')==b
    (repo/'badbuild').touch();commit();assert update()==b
    (repo/'badbuild').unlink();f.write_text('breaking change\n');commit();assert update()==b and state['incompatible']
    u.rollback(home,state);assert state['auto'] is False and update()==a
    assert saved.read_bytes()==b'kept' and json.loads((home/'settings.json').read_text())==state
    fresh=r/'new';fresh.mkdir();clean={}
    assert u.update(fresh,clean,upstream=str(r/'absent'),base=base,build=runbuild).name.startswith(base)
print('PASS upgrade existing kit, modern builder selection, offline first install, compile/patch failure, rollback and save preservation')
