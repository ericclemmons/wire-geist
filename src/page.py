"""Puts the page and the fonts together in public/, with the names from names.py filled in."""

import shutil
from pathlib import Path

from names import MONO, SANS, stem

HERE = Path(__file__).resolve().parent.parent
FILL = {"{{SANS}}": SANS, "{{MONO}}": MONO, "{{SANS_FILE}}": stem(SANS), "{{MONO_FILE}}": stem(MONO)}

if __name__ == "__main__":
    out = HERE / "public"
    shutil.rmtree(out, ignore_errors=True)
    (out / "fonts").mkdir(parents=True)
    for page in (HERE / "site").iterdir():
        text = page.read_text()
        for name, value in FILL.items():
            text = text.replace(name, value)
        (out / page.name).write_text(text)
    for family in (SANS, MONO):
        for kind in ("ttf", "woff2"):
            shutil.copy(HERE / "fonts" / f"{stem(family)}.{kind}", out / "fonts")
    shutil.copy(HERE / "OFL.txt", out)
    print(f"{out}: {sum(f.is_file() for f in out.rglob('*'))} files")
