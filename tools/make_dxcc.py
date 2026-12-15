"""Tekee static/dxcc.json ARRL:n DXCC-maista k0swe/dxcc-json -aineistosta (Apache-2.0).

Käyttö: python tools/make_dxcc.py dxcc.json bmmonitor/static/dxcc.json
Rivit: [numero, nimi, mantere, lippu, poistettu (0/1), etuliitteen alkuosa (säännöllinen lauseke ilman loppua)].
Lisenssi kopioidaan tiedostoon static/dxcc.LICENSE.txt.
"""
import json
import sys

TAIL = "[A-Z0-9/]*$"


def main(src: str, dst: str):
    d = json.load(open(src, encoding="utf-8"))["dxcc"]
    out = []
    for e in sorted(d, key=lambda x: x["entityCode"]):
        rx = e.get("prefixRegex") or ""
        if rx and not rx.endswith(TAIL):
            raise SystemExit(f"odottamaton lauseke: {e['name']} {rx}")
        out.append([e["entityCode"], e["name"], (e.get("continent") or [""])[0], e.get("flag") or "",
                    1 if e.get("deleted") else 0, rx[:-len(TAIL)] if rx else ""])
    with open(dst, "w", encoding="utf-8") as f:
        f.write("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False) for r in out) + "\n]\n")
    print(len(out), "maata")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
