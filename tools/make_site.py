"""Verkkosivusto: tools/site/index.src.html -> site/index.html (aja: python tools/make_site.py). {{suomi||English}} = tekstipari, [[kuva|alt fi||alt en|w|h|eager?]] = kuvapari."""
import re, pathlib, html
root = pathlib.Path(__file__).resolve().parent.parent
src = root / "tools/site/index.src.html"
out = root / "site/index.html"
t = src.read_text(encoding="utf-8")
t = re.sub(r'aria-label="\{\{(.*?)\|\|(.*?)\}\}"', r'aria-label="\1" data-aria-fi="\1" data-aria-en="\2"', t)


def img(m):
    n, fi, en, w, h, e = m.groups()
    return "".join(f'<img lang="{l}" src="img/{n}-{l}.webp" width="{w}" height="{h}" alt="{html.escape(a)}"'
                   f'{"" if e else " loading=lazy"}>' for l, a in (("fi", fi), ("en", en)))


t = re.sub(r"\[\[(\w+)\|(.*?)\|\|(.*?)\|(\d+)\|(\d+)(\|eager)?\]\]", img, t)
t = re.sub(r"\{\{(.*?)\|\|(.*?)\}\}", r'<span lang="fi">\1</span><span lang="en">\2</span>', t, flags=re.S)
assert "{{" not in t and not re.search(r"\[\[\w", t)
out.write_text(t, encoding="utf-8")
print(len(t))
