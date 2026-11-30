"""Bezoekers per bedrijvengids-categorie, voor adverteerders (besluit Frans 30-11-2026).

Per categorie tellen we de bezoekers (GA4, totalUsers per pagina) van:
  - de gidspagina /bedrijvengids-categorie/<slug>/ en de themagidsen die erbij horen,
  - de bedrijfspagina's in die categorie,
  - de artikelen over dat onderwerp ("artikelen" in CATEGORIEEN van bedrijvengids.py).
Iemand die drie pagina's bekijkt telt drie keer mee; daarom tonen we op de site een afgerond getal ("ruim 550").
Het getal komt alleen op de site als het minstens ONDERGRENS bezoekers per maand is.

Meetperiode: de laatste 30 dagen tot en met gisteren, maar niet van vóór LIVEGANG (toen de nieuwe site live ging en de
adressen veranderden). Een kortere periode wordt omgerekend naar 30 dagen.

Schrijft data/gidsbezoek.json. bedrijvengids.py zet het getal op de gidspagina's (blok "Voor ondernemers"), en dit
script vult het overzicht op /adverteren-bij-nijmegenonline/ (tussen <!-- gidsbezoek --> en <!-- /gidsbezoek -->).
Draait maandelijks via .github/workflows/gidsbezoek.yml.

Omgeving: GSC_SERVICE_ACCOUNT_JSON of GA_SERVICE_ACCOUNT_JSON (zelfde serviceaccount als tools/klantrapport.py).
Gebruik: python tools/gidsbezoek.py            # meten, json schrijven en adverteerpagina vullen
         python tools/gidsbezoek.py --invullen # alleen de adverteerpagina vullen uit de bestaande json
"""
import datetime
import html
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
BESTAND = ROOT / "data" / "gidsbezoek.json"
ADVERTEREN = ROOT / "adverteren-bij-nijmegenonline" / "index.html"
ONDERGRENS = 100
LIVEGANG = datetime.date(2026, 11, 10)
DAGEN = 30
MAANDEN = ["januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus", "september",
           "oktober", "november", "december"]


def afgerond(n):
    """Naar beneden afgerond, voor op de site: 108 -> 100, 145 -> 140, 572 -> 550, 1260 -> 1200."""
    stap = 10 if n < 200 else 50 if n < 1000 else 100
    return n // stap * stap


def tekst(n):
    """'ruim 550' (of '100' als het precies rond is); None onder de ondergrens."""
    if n is None or n < ONDERGRENS:
        return None
    r = afgerond(n)
    return "%s%s" % ("ruim " if r < n else "", "{:,}".format(r).replace(",", "."))


def laden():
    return json.loads(BESTAND.read_text(encoding="utf-8")) if BESTAND.exists() else {}


def bezoekers(slug, data=None):
    data = laden() if data is None else data
    return (data.get("gidsen", {}).get(slug) or {}).get("bezoekers")


def _paden():
    """{categorie: (naam, {groep: [paden]})} uit de gidsconfiguratie."""
    sys.path.insert(0, str(ROOT / "tools"))
    import bedrijvengids as bg  # noqa: E402
    gids = json.loads((ROOT / "data" / "bedrijvengids.json").read_text(encoding="utf-8"))
    thema = {}
    for x in json.loads((ROOT / "data" / "gidsen.json").read_text(encoding="utf-8")):
        b = x.get("bedrijvengids")
        for c in (b if isinstance(b, list) else [b] if b else []):
            m = re.search(r"bedrijvengids-categorie/([^/]+)", str(c))
            if m:
                thema.setdefault(m.group(1), set()).add(x["url"])
    for t, c in bg.THEMA.items():
        thema.setdefault(c, set()).add("/thema/%s/" % t)
    uit = {}
    for c in bg.CATEGORIEEN:
        v = gids.get(c["slug"], {})
        slugs = [b["slug"] for b in v.get("gids", []) + v.get("overig", [])]
        uit[c["slug"]] = (c["naam"], {
            "gidspagina": ["/bedrijvengids-categorie/%s/" % c["slug"]] + sorted(thema.get(c["slug"], [])),
            "bedrijfspaginas": ["/bedrijvengids/%s/" % s for s in slugs],
            "artikelen": ["/%s/" % a for a in c.get("artikelen", [])]})
    return uit


def meten():
    import requests
    import klantrapport as k  # token() en API voor GA4
    tot = datetime.date.today() - datetime.timedelta(days=1)
    van = max(tot - datetime.timedelta(days=DAGEN - 1), LIVEGANG)
    dagen = (tot - van).days + 1
    if dagen < 14:
        sys.exit("Te weinig dagen sinds de livegang (%d); niets gemeten." % dagen)
    body = {"dateRanges": [{"startDate": van.isoformat(), "endDate": tot.isoformat()}],
            "dimensions": [{"name": "pagePath"}], "metrics": [{"name": "totalUsers"}], "limit": 100000}
    r = requests.post(k.API, headers={"Authorization": "Bearer " + k.token()}, json=body, timeout=120)
    r.raise_for_status()
    per = {}
    for rij in r.json().get("rows", []):
        pad = re.sub(r"[?#].*", "", rij["dimensionValues"][0]["value"]).rstrip("/") + "/"
        per[pad] = per.get(pad, 0) + int(rij["metricValues"][0]["value"])
    factor = DAGEN / dagen
    gidsen = {}
    for slug, (naam, groepen) in _paden().items():
        gezien, delen = set(), {}
        for groep, paden in groepen.items():
            nieuw = [p for p in paden if p not in gezien]
            gezien.update(nieuw)
            delen[groep] = round(sum(per.get(p, 0) for p in nieuw) * factor)
        gidsen[slug] = {"naam": naam, "bezoekers": sum(delen.values()), **delen}
    data = {"_uitleg": "Bezoekers per maand per bedrijvengids-categorie (GA4, omgerekend naar 30 dagen). Gemaakt door "
                       "tools/gidsbezoek.py; op de site alleen vanaf %d, afgerond." % ONDERGRENS,
            "periode": {"van": van.isoformat(), "tot": tot.isoformat(), "dagen": dagen},
            "bijgewerkt": datetime.date.today().isoformat(),
            # De repo is openbaar: alleen de gidsen die ook op de site komen, de rest blijft binnen
            "gidsen": dict(sorted(((s, g) for s, g in gidsen.items() if g["bezoekers"] >= ONDERGRENS),
                                  key=lambda x: -x[1]["bezoekers"])),
            "onder_ondergrens": sum(1 for g in gidsen.values() if g["bezoekers"] < ONDERGRENS)}
    BESTAND.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    boven = sum(1 for g in gidsen.values() if g["bezoekers"] >= ONDERGRENS)
    print("Gidsbezoek %s t/m %s (%d dagen): %d van %d gidsen boven %d" % (van, tot, dagen, boven, len(gidsen), ONDERGRENS))
    return data


def blok(root="../", data=None):
    """Overzicht voor de adverteerpagina: de gidsen vanaf de ondergrens. Leeg als er (nog) geen zijn."""
    data = laden() if data is None else data
    rijen = [(s, g) for s, g in data.get("gidsen", {}).items() if tekst(g.get("bezoekers"))]
    if not rijen:
        return ""
    t = datetime.date.fromisoformat(data["periode"]["tot"])
    li = "\n".join('          <li><a href="%sbedrijvengids-categorie/%s/">%s</a>: <strong>%s</strong> bezoekers per maand</li>'
                   % (root, s, html.escape(g["naam"].replace(" in Nijmegen", "").replace(" bij Nijmegen", "")), tekst(g["bezoekers"]))
                   for s, g in rijen)
    return ("        <h2 id=\"bezoekers\">Zoveel mensen bekijken onze gidsen</h2>\n"
            "        <p>Dit zijn de gidsen met minstens %d bezoekers per maand. We tellen de gidspagina, de bedrijfspagina's "
            "en onze artikelen over dat onderwerp. Gemeten met Google Analytics, bijgewerkt in %s %d.</p>\n"
            "        <ul class=\"gidsbezoek\">\n%s\n        </ul>\n"
            "        <p>Staat jouw branche er niet tussen? Dan meten we daar nog minder dan %d bezoekers per maand. Dit zijn "
            "gemeten cijfers van de afgelopen maand, geen belofte voor de toekomst.</p>\n" % (ONDERGRENS, MAANDEN[t.month - 1], t.year, li, ONDERGRENS))


def invullen(data=None):
    if not ADVERTEREN.exists():
        return
    pagina = ADVERTEREN.read_text(encoding="utf-8")
    nieuw = re.sub(r"<!-- gidsbezoek -->.*?<!-- /gidsbezoek -->",
                   lambda m: "<!-- gidsbezoek -->\n%s        <!-- /gidsbezoek -->" % blok("../", data), pagina, flags=re.S)
    if nieuw == pagina and "<!-- gidsbezoek -->" not in pagina:
        print("Let op: geen <!-- gidsbezoek -->-plek op de adverteerpagina gevonden", file=sys.stderr)
    ADVERTEREN.write_text(nieuw, encoding="utf-8")


if __name__ == "__main__":
    invullen(None if "--invullen" in sys.argv else meten())
