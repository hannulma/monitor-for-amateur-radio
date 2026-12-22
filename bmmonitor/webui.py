"""Käyttöliittymän lähteet: index.html, static/app.css ja pääskripti osina static/js/*.js.

Pääskripti on jaettu tiedostoihin ylläpidon helpottamiseksi, mutta selaimelle se tarjoillaan yhtenä tiedostona
(/static/app.js = osat nimijärjestyksessä peräkkäin). Näin funktioiden hoisting ja yhteinen näkyvyys toimivat kuten
ennenkin yhdessä <script>-lohkossa, eikä koostamisvaihetta (build) tarvita.
"""
from __future__ import annotations

from pathlib import Path

STATIC_DIR = Path(__file__).resolve().parent / "static"
JS_DIR = STATIC_DIR / "js"
APP_JS_TAG = '<script src="/static/app.js" onerror="bmmScriptFail(this)"></script>'
APP_CSS_TAG = '<link rel="stylesheet" href="/static/app.css">'
_cache: dict = {}


def js_parts(js_dir: Path = JS_DIR) -> list[Path]:
    return sorted(p for p in js_dir.glob("*.js") if p.is_file())


def app_js(js_dir: Path = JS_DIR) -> bytes:
    """Pääskripti yhtenä tiedostona; välimuistissa, kunnes jokin osa muuttuu."""
    parts = js_parts(js_dir)
    key = tuple((p.name, p.stat().st_mtime_ns, p.stat().st_size) for p in parts)
    if _cache.get("key") != key:
        out = []
        for p in parts:
            out.append(f"/* ---- js/{p.name} ---- */\n")
            txt = p.read_text(encoding="utf-8")
            out.append(txt if txt.endswith("\n") else txt + "\n")
        _cache.update(key=key, body="".join(out).encode("utf-8"))
    return _cache["body"]


def inline_html(static_dir: Path = STATIC_DIR) -> str:
    """Sivu yhtenä tekstinä (tyylit ja pääskripti paikoillaan) – testejä ja tarkistuksia varten."""
    html = (static_dir / "index.html").read_text(encoding="utf-8")
    css = (static_dir / "app.css").read_text(encoding="utf-8")
    js = app_js(static_dir / "js").decode("utf-8")
    assert APP_CSS_TAG in html and APP_JS_TAG in html
    return html.replace(APP_CSS_TAG, "<style>\n" + css + "</style>").replace(APP_JS_TAG, "<script>\n" + js + "</script>")
