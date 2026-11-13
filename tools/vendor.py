"""Copy the art98 library from a 98artware checkout into vendor/, at a named commit.

    python3 tools/vendor.py /path/to/98artware            # the checkout's HEAD
    python3 tools/vendor.py /path/to/98artware 94f0fd3    # a given commit

The same copy as 98artware's own tools/vendor_to_hermes.py makes for the Hermes plugin: only
core/art98's .py files (no tests, no caches, not the VM image's entrypoint, nothing from guest/:
the guest programs are binaries and stay a folder the user points at). The files are read from
git's objects at that commit, never from the working tree, so uncommitted changes can't slip in
and the checkout is only read. vendor/VENDORED.md records the commit.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
LIBRARY = "core/art98"
# Runs only inside the VM image (as its entrypoint), never by a client; vendor_to_hermes.py
# leaves it out too.
SKIP = {"container/entry.py"}


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                          text=True).stdout


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("repo", type=Path, help="a 98artware checkout")
    parser.add_argument("commit", nargs="?", default="HEAD", help="commit to copy (default HEAD)")
    args = parser.parse_args(argv)
    repo = args.repo.resolve()
    try:
        commit = _git(repo, "rev-parse", "--verify", f"{args.commit}^{{commit}}").strip()
    except subprocess.CalledProcessError:
        print(f"error: {args.commit!r} is not a commit in {repo}", file=sys.stderr)
        return 2
    names = [n for n in _git(repo, "ls-tree", "-r", "--name-only", commit, LIBRARY).splitlines()
             if n.endswith(".py") and n.removeprefix(LIBRARY + "/") not in SKIP]
    if not names:
        print(f"error: no {LIBRARY} at {commit[:7]}", file=sys.stderr)
        return 2
    pyproject = _git(repo, "show", f"{commit}:pyproject.toml")
    version = next(line.split('"')[1] for line in pyproject.splitlines() if line.startswith("version"))

    vendor = PLUGIN / "vendor"
    target = vendor / "art98"
    if target.exists():
        shutil.rmtree(target)
    for name in names:
        dst = target / name.removeprefix(LIBRARY + "/")
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(subprocess.run(["git", "-C", str(repo), "show", f"{commit}:{name}"],
                                       check=True, capture_output=True).stdout)
    (vendor / "LICENSE").write_bytes(subprocess.run(["git", "-C", str(repo), "show", f"{commit}:LICENSE"],
                                                    check=True, capture_output=True).stdout)
    (vendor / "VENDORED.md").write_text(
        "# Vendored: art98\n\n"
        "`art98/` is the art98 library, copied unchanged from\n"
        f"https://github.com/StanLukuvka/98artware/tree/{commit}/core/art98\n"
        "by `tools/vendor.py` in this plugin (without the VM image's entrypoint).\n"
        "Don't edit it here: change art98 and copy it again. Licence: MIT, see `LICENSE`.\n\n"
        f"version: {version}\n"
        f"commit: {commit}\n",
        encoding="utf-8",
    )
    print(f"copied {len(names)} files from {commit[:7]} into {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
