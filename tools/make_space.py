"""Package the committed repository as a Hugging Face Docker Space (the judges' version).

usage: python tools/make_space.py HF_USER SPACE_NAME OUT_DIR

Exports HEAD with `git archive` (so only committed files go out), adds the Space
header to README.md, and sets in the Dockerfile the one Host name the Space is
served under and the origin allowed to frame it. Upload OUT_DIR with:

    hf upload HF_USER/SPACE_NAME OUT_DIR . --repo-type space
"""

import io
import re
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

HEADER = """---
title: Format Necromancer
emoji: 🪦
colorFrom: gray
colorTo: green
sdk: docker
app_port: 8080
pinned: false
license: mit
short_description: Judges' version of a verification gate for binary file schemas
---

"""


def main(argv):
    if len(argv) != 3:
        raise SystemExit(__doc__)
    user, space, out = argv
    if not re.fullmatch(r"[A-Za-z0-9-]+", user) or not re.fullmatch(r"[A-Za-z0-9-]+", space):
        raise SystemExit("user and space names may hold letters, digits and hyphens only")
    out = Path(out)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} is not empty")
    archive = subprocess.run(["git", "archive", "--format=tar", "HEAD"], cwd=ROOT, capture_output=True, check=True)
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
        tar.extractall(out, filter="data")
    readme = out / "README.md"
    readme.write_text(HEADER + readme.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    host = f"{user}-{space}".lower() + ".hf.space"
    dockerfile = out / "Dockerfile"
    text = dockerfile.read_text(encoding="utf-8")
    marker = 'ENV PYTHONDONTWRITEBYTECODE=1 NECRO_ALLOWED_HOSTS=""'
    if marker not in text:
        raise SystemExit("the Dockerfile no longer has the expected ENV line")
    text = text.replace(marker, f'ENV PYTHONDONTWRITEBYTECODE=1 NECRO_ALLOWED_HOSTS="{host}" '
                                'NECRO_EMBED_ORIGIN="https://huggingface.co"')
    dockerfile.write_text(text, encoding="utf-8", newline="\n")
    print(f"Space files in {out}; served as https://{host}")


if __name__ == "__main__":
    main(sys.argv[1:])
