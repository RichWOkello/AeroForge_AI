"""Stage the published AeroForge files and verify their local HTML references."""

import argparse
from html.parser import HTMLParser
from pathlib import Path
from shutil import copyfile
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
VIEWERS = {
    "publish_index.html": "index.html",
    "archive.html": "propeller.html",
    "index.html": "preview.html",
    "variable-pitch.html": "variable-pitch.html",
}
ATTACHMENTS = ("gear-detail.png", "labelled-cutaway.png", "variable-pitch-concept.f3d")


class References(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = set()

    def handle_starttag(self, tag, attrs):
        for attribute, value in attrs:
            if attribute not in {"href", "src"} or not value:
                continue
            url = urlsplit(value)
            if not url.scheme and not url.netloc and url.path:
                self.paths.add(unquote(url.path))


def verify_site(site):
    for page in site.glob("*.html"):
        references = References()
        references.feed(page.read_text(encoding="utf-8"))
        references.close()
        for path in sorted(references.paths):
            target = (page.parent / path).resolve()
            if target.is_dir():
                target /= "index.html"
            if not target.is_relative_to(site) or not target.is_file() or not target.stat().st_size:
                raise ValueError(f"{page.name} links to a missing or invalid local file: {path}")


def stage_site(destination):
    destination = destination.resolve()
    destination.mkdir(parents=True, exist_ok=False)
    for source, target in VIEWERS.items():
        copyfile(ROOT / "web" / source, destination / target)
    for filename in ATTACHMENTS:
        copyfile(ROOT / "outputs" / "variable_pitch" / filename, destination / filename)
    (destination / ".nojekyll").touch()
    verify_site(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="A new directory for the staged site")
    args = parser.parse_args()
    try:
        stage_site(args.destination)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Pages staging failed: {error}\n")
    print(f"Staged and verified AeroForge Pages files in {args.destination}")
