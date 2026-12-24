# Sivuston videot

Tulokset: `site/video/` (mp4 + WebVTT fi/sv/en). Työkansio on `/tmp/v`; ohjelma ajetaan demotilassa portissa 9000 (ohjattu käyttöönotto: puhdas asennus portissa 9001).

1. `cap.py wiz main`, `cap2.py`, `cap3.py` – kuvakaappaukset (Playwright)
2. `script.py` – puhe, tekstitykset ja kuvien järjestys (muokkaa tätä)
3. `tts.py` – puhe (Kokoro, Apache-2.0, ääni af_heart)
4. `bg.py` – taustat ja otsikkokortit
5. `render.py intro|guide`, `mux.py` – kuva, ääni ja tekstitykset
