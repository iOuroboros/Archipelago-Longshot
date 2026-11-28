"""Restore the pinned native source snapshot for builds made from a Git checkout."""
import argparse
from pathlib import Path
import subprocess
import tempfile

from update_runtime import BASE, UPSTREAM


def prepare(repository=None):
    source = Path(__file__).resolve().parent / "source"
    target = source / "upstream.zip"
    with tempfile.TemporaryDirectory(dir=source) as temp:
        stage = Path(temp)
        if repository is None:
            repository = stage / "repo"
            subprocess.run(["git", "init", "-q", str(repository)], check=True)
            subprocess.run(["git", "-C", str(repository), "fetch", "--depth=1", UPSTREAM, BASE], check=True)
        archive = stage / "upstream.zip"
        subprocess.run(["git", "-C", str(repository), "archive", "--format=zip", "-o", str(archive),
                        BASE, "--", ".", ":(exclude)assets/saves", ":(exclude)docs/user/screenshots"], check=True)
        archive.replace(target)
    print("Native source prepared. Run Setup.cmd in clients/longshot.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-repo", type=Path, help="Existing Longshot Git checkout containing the pinned revision")
    prepare(parser.parse_args().local_repo)
