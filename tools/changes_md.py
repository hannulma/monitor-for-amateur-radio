"""Kirjoittaa version muutokset (bmmonitor/static/changes.json) Markdownina julkaisutekstin alkuun.

Käyttö: python tools/changes_md.py <versio> <pohja.md> > notes.md
Jos versiolle ei ole merkintää, tulostetaan pelkkä pohja.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def render(version: str, data: dict) -> str:
    e = next((x for x in data.get("versions", []) if x.get("v") == version), None)
    if not e:
        return ""
    out = []
    for lang, head in (("fi", {"new": "Uutta", "fixed": "Korjattu"}), ("en", {"new": "New", "fixed": "Fixed"})):
        for k in ("new", "fixed"):
            rows = [x.get(lang) or x.get("en") or x.get("fi") for x in e.get(k) or []]
            if rows:
                out.append(f"### {head[k]}" if lang == "fi" else f"### *{head[k]}*")
                out += [f"- {r}" if lang == "fi" else f"- *{r}*" for r in rows if r]
                out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    ver, base = sys.argv[1], Path(sys.argv[2])
    data = json.loads((ROOT / "bmmonitor/static/changes.json").read_text("utf-8"))
    head = render(ver, data)
    sys.stdout.write((head + "\n" if head else "") + base.read_text("utf-8"))
