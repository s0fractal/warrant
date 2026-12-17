#!/usr/bin/env python3
"""Does the published package hold the tag's files? Build the tag again and compare, member by member.

    python3 tools/rebuild_release.py 3.0.0a10

Takes the sdist and the wheel of `warrant-graph` VERSION from PyPI, checks them against the digests PyPI names,
builds the tag `vVERSION` of this clone with the frontend and the backend the tag pins by hash
(.github/release-requirements.txt, as release.yml does), and compares the two pairs: the same members, the same
contents, the same modes. The archives' own digests differ, and are printed as such: a file's time in them is the
time of the checkout, and the sdist names the builder's user. Nothing from PyPI is run or installed but the pinned
build tools; nothing is written outside a temporary directory.

Exit 0: the same members. 1: they differ, each difference on a line of its own. 2: the question was not answered; also
for an archive that holds more than regular files and directories."""
import argparse
import hashlib
import io
import json
import os
import re
import stat
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME, REQUIREMENTS, MOST = "warrant-graph", ".github/release-requirements.txt", 64 * 1024 * 1024


class NotAnswered(Exception):
    """The comparison was not made: no verdict on the package."""


def members(name, data):
    """{member: (kind, permissions, SHA-256 of its contents)} of a wheel or an sdist. A package is regular files and
    directories; one that holds anything else (a link, a device, a pipe) is not answered, so nothing the two sides say
    of such a member can pass for the same (Codex: 1c2c3002 on #706, 9b007eba on #712). The permissions are all twelve bits,
    a directory's too: 0600 or a set-id bit is another release. A sdist's owner is its builder's, and is not compared."""
    out = {}

    def add(member, kind, mode, body):
        if member in out:
            raise NotAnswered(f"{name} holds {member} twice")
        if kind is None:
            raise NotAnswered(f"{name} holds {member}, which is neither a regular file nor a directory")
        out[member] = kind, f"{mode & 0o7777:04o}", hashlib.sha256(body).hexdigest()
    if name.endswith(".whl"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for i in z.infolist():
                mode = i.external_attr >> 16
                kind = {(stat.S_IFREG, False): "file", (stat.S_IFDIR, True): "dir"}.get((stat.S_IFMT(mode), i.is_dir()))
                add(i.filename, kind, mode, z.read(i))
    else:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as t:
            for i in t:
                kind = {tarfile.REGTYPE: "file", tarfile.AREGTYPE: "file", tarfile.DIRTYPE: None if i.size else "dir"}.get(i.type)
                add(i.name, kind, i.mode, t.extractfile(i).read() if kind == "file" else b"")
    if not out:
        raise NotAnswered(f"{name} is empty")
    return out


def differences(published, rebuilt):
    """What is not the same, one sentence each; empty when every member is in both with one content and mode."""
    out = [f"only in the published package: {m}" for m in sorted(set(published) - set(rebuilt))]
    out += [f"only in the rebuilt one: {m}" for m in sorted(set(rebuilt) - set(published))]
    for m in sorted(set(published) & set(rebuilt)):
        if published[m] != rebuilt[m]:
            (kind, mode, body), (kind_, mode_, body_) = published[m], rebuilt[m]
            out.append(f"contents differ: {m}" if body != body_ else f"kind or mode differs: {m} ({kind} {mode}, rebuilt {kind_} {mode_})")
    return out


def fetch(url):
    if not url.startswith("https://"):
        raise NotAnswered(f"not an https address: {url}")
    with urllib.request.urlopen(url, timeout=60) as r:
        data = r.read(MOST + 1)
    if len(data) > MOST:
        raise NotAnswered(f"{url} is over {MOST} bytes")
    return data


def published(version, get=fetch):
    """{file name: bytes} of the release on PyPI, each held to the digest PyPI names for it."""
    out = {}
    for u in json.loads(get(f"https://pypi.org/pypi/{NAME}/{version}/json"))["urls"]:
        data = get(u["url"])
        if hashlib.sha256(data).hexdigest() != u["digests"]["sha256"]:
            raise NotAnswered(f"{u['filename']} is not the file PyPI's digest names")
        out[u["filename"]] = data
    return out


def run(argv, **more):
    p = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **more)
    if p.returncode:
        raise NotAnswered(f"{' '.join(map(str, argv[:6]))}: {p.stderr.decode(errors='replace').strip()[-600:]}")
    return p.stdout


def rebuilt(version, root, work):
    """{file name: bytes} built from the tag's tree, with the build tools that tree pins, under the release runner's
    umask: an sdist holds the modes of the files it was built from, which are this user's umask otherwise."""
    old = os.umask(0o022)
    try:
        return _build(version, root, work)
    finally:
        os.umask(old)


def _build(version, root, work):
    src, out, env = work / "src", work / "out", work / "env"
    src.mkdir()
    tree = run(["git", "-C", str(root), "archive", "--format=tar", f"refs/tags/v{version}"])
    with tarfile.open(fileobj=io.BytesIO(tree)) as t:
        t.extractall(src, filter="data")
    run([sys.executable, "-m", "venv", str(env)])
    python = str(env / "bin/python")
    run([python, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--require-hashes",
         "--only-binary=:all:", "-r", str(src / REQUIREMENTS)])
    run([python, "-m", "build", "--no-isolation", "--sdist", "--wheel", "--outdir", str(out), str(src)], cwd=str(work),
        env={k: v for k, v in os.environ.items() if not k.startswith("PYTHON")})
    return {p.name: p.read_bytes() for p in out.iterdir()}


def compare(theirs, ours):
    """(lines to print, how many differences) over two releases, each {file name: bytes}."""
    if not theirs or not ours:
        raise NotAnswered("a release without files")
    lines, n = [], 0
    for name in sorted(set(theirs) | set(ours)):
        if name not in theirs or name not in ours:
            found = [f"{'published' if name in theirs else 'rebuilt'} only: the whole file"]
            count = 0
        else:
            a = members(name, theirs[name])
            found, count = differences(a, members(name, ours[name])), len(a)
        n += len(found)
        lines.append(f"{'DIFFERS' if found else 'same'}  {name}" + (f"  ({count} members)" if count else ""))
        lines += [f"    {f}" for f in found]
        if name in theirs:
            lines.append(f"    sha256 published {hashlib.sha256(theirs[name]).hexdigest()}")
        if name in ours:
            lines.append(f"    sha256 rebuilt   {hashlib.sha256(ours[name]).hexdigest()}")
    return lines, n


def main(argv=None, get=fetch, build=rebuilt):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("version", help="a released version, e.g. 3.0.0a10")
    ap.add_argument("--root", type=Path, default=ROOT, help="the clone whose tag is built (default: this one)")
    a = ap.parse_args(argv)
    try:
        if not re.fullmatch(r"[0-9]+(\.[0-9]+)*((a|b|rc)[0-9]+)?", a.version):
            raise NotAnswered(f"not a version: {a.version!r}")
        with tempfile.TemporaryDirectory() as t:
            lines, n = compare(published(a.version, get), build(a.version, a.root, Path(t)))
    except (NotAnswered, OSError, ValueError, KeyError, tarfile.TarError, zipfile.BadZipFile) as e:
        print(f"NOT ANSWERED: {e}", file=sys.stderr)
        return 2
    print("\n".join(lines))
    print(f"{NAME} {a.version}: " + (f"{n} difference(s) from the tag v{a.version}" if n else
                                     f"PyPI's files hold what the tag v{a.version} builds"))
    return 1 if n else 0


if __name__ == "__main__":
    raise SystemExit(main())
