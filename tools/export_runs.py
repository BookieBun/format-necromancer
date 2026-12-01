"""Copy finished agent sessions into runs/ as publishable evidence.

usage: python tools/export_runs.py SESSION [SESSION ...]

Copies each session's record (manifest, tool-call log, every try and attempt with
its schema and report, the final judgement, the Kiro run transcript) but not the
sample files, which are already in tests/fixtures. Local paths, the user name
and e-mail addresses are replaced before anything is written. Existing exports
are never overwritten.
"""

import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SESSIONS = ROOT / "sessions"
RUNS = ROOT / "runs"
KEEP = ("manifest.json", "log.jsonl", "final.json", "kiro-run.txt", "kiro-stream.jsonl", "agent-prompt-used.md")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")


def scrubbers():
    home = Path.home()
    variants = set()
    for base, label in ((ROOT, "<repo>"), (home, "<home>")):
        text = str(base)
        forms = {text, text.replace("\\", "/"), text.replace("\\", "\\\\"),
                 "/" + text[0].lower() + text[2:].replace("\\", "/") if text[1:2] == ":" else text}
        for form in forms:
            variants.add((form, label))
    # longest first, so the repository path wins over the home folder that contains it
    ordered = sorted(variants, key=lambda pair: -len(pair[0]))
    user = home.name

    def scrub(text: str) -> str:
        for form, label in ordered:
            text = re.sub(re.escape(form), label, text, flags=re.IGNORECASE)
        text = EMAIL.sub("<email>", text)
        return re.sub(rf"\b{re.escape(user)}\b", "<user>", text, flags=re.IGNORECASE)

    return scrub


def export(name: str, scrub) -> Path:
    source = SESSIONS / name
    if not (source / "manifest.json").is_file():
        raise SystemExit(f"no session called {name}")
    target = RUNS / name
    if target.exists():
        raise SystemExit(f"{target} already exists; exports are never overwritten")
    files = [source / item for item in KEEP if (source / item).is_file()]
    for folder in ("attempts", "tries"):
        files += sorted(p for p in (source / folder).rglob("*") if p.is_file()) if (source / folder).is_dir() else []
    for path in files:
        out = target / path.relative_to(source)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(scrub(path.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
    leftovers = [p for p in target.rglob("*") if p.is_file()
                 and (Path.home().name.lower() in p.read_text(encoding="utf-8").lower()
                      or EMAIL.search(p.read_text(encoding="utf-8")))]
    if leftovers:
        shutil.rmtree(target)
        raise SystemExit(f"personal data still present in {leftovers[0].name}; nothing exported")
    return target


def main(argv):
    if not argv:
        raise SystemExit(__doc__)
    scrub = scrubbers()
    for name in argv:
        print("exported", export(name, scrub).relative_to(ROOT))


if __name__ == "__main__":
    main(sys.argv[1:])
