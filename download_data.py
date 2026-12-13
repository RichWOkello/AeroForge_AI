"""Acquire the pinned publisher archives and verify their contents before extraction."""
import argparse
import hashlib
import json
import shutil
import stat
from pathlib import Path
from urllib.request import Request, urlopen
from zipfile import ZipFile

RAW = Path(__file__).resolve().parent / "data" / "raw"
ARCHIVES = {
    "uiuc": (
        "https://m-selig.ae.illinois.edu/props/download/UIUC-propDB.zip",
        "md5", "a41e484f1fd0fb6ff80b76e27410808b",
    ),
    "apc": (
        "https://www.apcprop.com/wp-content/uploads/2026/02/PE0-FILES_WEB-202602.zipx",
        "sha256", "85a97375dd9ffaeb38022cef1b5d79ac86c56f2960e9917369ad0e55ce37df38",
    ),
}


def digest(path, algorithm):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()


def acquire(key):
    url, algorithm, expected = ARCHIVES[key]
    archive = RAW / url.rsplit("/", 1)[-1]
    pending = archive.with_name(archive.name + ".part")
    if not archive.exists():
        if not pending.exists() or digest(pending, algorithm) != expected:
            with urlopen(Request(url, headers={"User-Agent": "AeroForge research"}), timeout=120) as response:
                with pending.open("wb") as stream:
                    shutil.copyfileobj(response, stream)
        if digest(pending, algorithm) != expected:
            raise ValueError(f"Unexpected {algorithm} for {url}")
        pending.replace(archive)
    if digest(archive, algorithm) != expected:
        raise ValueError(f"Unexpected {algorithm} for {archive}")
    target = (RAW / key).resolve()
    with ZipFile(archive) as source:
        members = source.infolist()
        for member in members:
            if (not (target / member.filename).resolve().is_relative_to(target)
                    or stat.S_ISLNK(member.external_attr >> 16)):
                raise ValueError(f"Unsafe archive member {member.filename}")
        invalid = source.testzip()
        if invalid:
            raise ValueError(f"Damaged archive member {invalid}")
        source.extractall(target)
    provenance = {
        "archive": archive.name, "url": url, "sha256": digest(archive, "sha256"),
        "verification": "publisher MD5" if key == "uiuc" else "pinned SHA-256 of official download",
        "files": sum(not member.is_dir() for member in members),
    }
    (RAW / f"{key}_archive.json").write_text(json.dumps(provenance, indent=2), encoding="utf-8")
    return provenance


def acquire_airfoils():
    base = "https://m-selig.ae.illinois.edu/ads/coord/"
    sources = {
        "e63.dat": "eb90138d5e0b2476c99e431651475e3a6b058872b368e0793e3b5e0383988f9d",
        "naca4412.dat": "5c86886f667266f29a5f3a0a48505b9b25ea10539d8a112486c62bf3a5bbd6ad",
    }
    for name, expected in sources.items():
        path = RAW / name
        if not path.exists():
            pending = path.with_suffix(".part")
            with urlopen(base + name, timeout=45) as response, pending.open("wb") as stream:
                shutil.copyfileobj(response, stream)
            if digest(pending, "sha256") != expected:
                raise ValueError(f"Reference airfoil file changed: {name}")
            pending.replace(path)
        if digest(path, "sha256") != expected:
            raise ValueError(f"Reference airfoil file changed: {name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=ARCHIVES, help="Default downloads both sources")
    args = parser.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    for key in ([args.source] if args.source else ARCHIVES):
        print(json.dumps(acquire(key), indent=2))
    if not args.source or args.source == "uiuc":
        acquire_airfoils()
