"""Verkkosivusto: tools/site/index.src.html -> site/index.html (aja: python tools/make_site.py). {{suomi||English||svenska}} = teksti, [[kuva|alt fi||alt en||alt sv|w|h|eager?]] = kuva joka kielellä."""
import re, pathlib, html
root = pathlib.Path(__file__).resolve().parent.parent
src = root / "tools/site/index.src.html"
out = root / "site/index.html"
t = src.read_text(encoding="utf-8")
LANGS = ("fi", "en", "sv")


def split(s):
    parts = s.split("||")
    assert len(parts) == len(LANGS), f"kieliä {len(parts)}: {s}"
    return list(zip(LANGS, parts))


def aria(m):
    p = split(m[1])
    return f'aria-label="{p[0][1]}" ' + " ".join(f'data-aria-{l}="{v}"' for l, v in p)


def img(m):
    n, alts, w, h, e = m.groups()
    return "".join(f'<img lang="{l}" src="img/{n}-{l}.webp" width="{w}" height="{h}" alt="{html.escape(a)}"'
                   f'{"" if e else " loading=lazy"}>' for l, a in split(alts))


t = re.sub(r'aria-label="\{\{(.*?)\}\}"', aria, t)
t = re.sub(r"\[\[(\w+)\|(.*?)\|(\d+)\|(\d+)(\|eager)?\]\]", img, t)
t = re.sub(r"\{\{(.*?)\}\}", lambda m: "".join(f'<span lang="{l}">{v}</span>' for l, v in split(m[1])), t, flags=re.S)
assert "{{" not in t and not re.search(r"\[\[\w", t)
out.write_text(t, encoding="utf-8")
print(len(t))
