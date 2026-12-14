"""Jaarwissel: het jaartal in de titels van de gidsen ophogen, bijvoorbeeld "(2026)" -> "(2027)".

Veel gidsen hebben het jaartal tussen haakjes in de titel ("De 10 beste bakkers in Nijmegen (2026): ..."), zodat
zoekers zien dat de lijst actueel is. Rond de jaarwisseling moet dat het nieuwe jaar worden. Dit script past
alleen het jaartal tussen haakjes aan in:

- <title>, og:title en twitter:title van elke pagina (de kop en de tekst blijven ongemoeid),
- de bronnen waaruit pagina's opnieuw gemaakt worden: data/seo-artikelen.csv (seo_titel),
  data/gidsen.json (seo_titel), tools/paginas.py en llms.txt.

Pagina's waar het jaartal over de inhoud gaat (zoals "Nieuwe restaurants in Nijmegen (2026)": de zaken die in 2026
opengingen) staan in UITZONDERINGEN en worden overgeslagen; die gaan mee in de seizoenskalender.
Seizoenspagina's met een jaartal zonder haakjes ("Kermis Nijmegen 2027") vallen er ook buiten.

Het doeljaar: in december het volgende jaar, anders het huidige jaar. De workflow jaarwissel.yml draait dit
op 27 december. Daarna: python tools/build.py

Gebruik:
  python tools/jaarwissel.py              doorvoeren
  python tools/jaarwissel.py --proef      alleen laten zien wat er zou veranderen
  python tools/jaarwissel.py --jaar 2027  een bepaald doeljaar
"""
import csv
import datetime
import io
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
UITZONDERINGEN = {"nieuwe-restaurants-in-nijmegen"}
OVERSLAAN_MAPPEN = {".git", "nieuwsberichten", "nieuwsoverzicht", "docs", "assets", "pagefind", "node_modules"}
TAGS = [
    re.compile(r"(<title>)([^<]*)(</title>)"),
    re.compile(r'(<meta property="og:title" content=")([^"]*)(")'),
    re.compile(r'(<meta name="twitter:title" content=")([^"]*)(")'),
]


def doeljaar(vandaag=None):
    vandaag = vandaag or datetime.date.today()
    return vandaag.year + 1 if vandaag.month == 12 else vandaag.year


def ophogen(tekst, jaar):
    return tekst.replace("(%d)" % (jaar - 1), "(%d)" % jaar)


def paginas(jaar, proef):
    aantal = 0
    for pad in sorted(ROOT.rglob("index.html")):
        delen = pad.relative_to(ROOT).parts
        if set(delen[:-1]) & OVERSLAAN_MAPPEN or (len(delen) > 1 and delen[-2] in UITZONDERINGEN):
            continue
        oud = pad.read_text(encoding="utf-8")
        nieuw = oud
        for tag in TAGS:
            nieuw = tag.sub(lambda m: m.group(1) + ophogen(m.group(2), jaar) + m.group(3), nieuw)
        if nieuw != oud:
            aantal += 1
            print("  %s" % pad.relative_to(ROOT).parent)
            if not proef:
                pad.write_text(nieuw, encoding="utf-8")
    return aantal


def seo_artikelen(jaar, proef):
    pad = ROOT / "data" / "seo-artikelen.csv"
    oud = pad.read_text(encoding="utf-8")
    regels = list(csv.reader(io.StringIO(oud), delimiter=";"))
    kop = regels[0]
    i = kop.index("seo_titel")
    aantal = 0
    for r in regels[1:]:
        if len(r) > i and r[0].strip("/") not in UITZONDERINGEN and ophogen(r[i], jaar) != r[i]:
            r[i] = ophogen(r[i], jaar)
            aantal += 1
    if aantal and not proef:
        uit = io.StringIO()
        csv.writer(uit, delimiter=";", lineterminator="\n").writerows(regels)
        pad.write_text(uit.getvalue(), encoding="utf-8")
    return aantal


def gidsen(jaar, proef):
    pad = ROOT / "data" / "gidsen.json"
    oud = pad.read_text(encoding="utf-8")
    # alleen de regels met "seo_titel", zodat de opmaak van het bestand gelijk blijft
    nieuw = re.sub(r'("seo_titel": ")([^"]*)(")', lambda m: m.group(1) + ophogen(m.group(2), jaar) + m.group(3), oud)
    json.loads(nieuw)
    if nieuw != oud and not proef:
        pad.write_text(nieuw, encoding="utf-8")
    return oud.count("(%d)" % (jaar - 1)) - nieuw.count("(%d)" % (jaar - 1))


def los_bestand(naam, jaar, proef):
    pad = ROOT / naam
    oud = pad.read_text(encoding="utf-8")
    regels = []
    for regel in oud.splitlines(keepends=True):
        if any(u in regel for u in UITZONDERINGEN):
            pass
        elif regel.startswith("- ["):  # llms.txt: alleen de linktekst, niet de omschrijving erachter
            regel = re.sub(r"^- \[[^\]]*\]", lambda m: ophogen(m.group(0), jaar), regel)
        elif "pagina(" in regel:
            regel = ophogen(regel, jaar)
        regels.append(regel)
    nieuw = "".join(regels)
    if nieuw != oud and not proef:
        pad.write_text(nieuw, encoding="utf-8")
    return oud.count("(%d)" % (jaar - 1)) - nieuw.count("(%d)" % (jaar - 1))


def main():
    proef = "--proef" in sys.argv
    jaar = int(sys.argv[sys.argv.index("--jaar") + 1]) if "--jaar" in sys.argv else doeljaar()
    print("Jaartal in titels: (%d) -> (%d)%s" % (jaar - 1, jaar, " (proef)" if proef else ""))
    n = paginas(jaar, proef)
    print("%d pagina's" % n)
    print("seo-artikelen.csv: %d" % seo_artikelen(jaar, proef))
    print("gidsen.json: %d" % gidsen(jaar, proef))
    for naam in ("tools/paginas.py", "llms.txt"):
        print("%s: %d" % (naam, los_bestand(naam, jaar, proef)))


if __name__ == "__main__":
    main()
