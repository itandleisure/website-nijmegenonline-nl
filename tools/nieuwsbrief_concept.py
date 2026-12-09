"""Zet elke week de inhoud voor de nieuwsbrief klaar (data/nieuwsbrief-week.json) met foto's voor e-mail.

De nieuwsbrief gaat op donderdag om 07.00 uur naar de groep Wekelijkse Nieuwsbrief in MailerLite. Op woensdag
draait dit script (.github/workflows/nieuwsbrief-concept.yml) en daarna bouwt Claude er in MailerLite een concept
van, in de opmaak van week 48 (eenvoudige editor, eigen HTML kan niet op het abonnement). Frans kijkt het concept na.

Wat erin komt (afspraken met Frans, 13 en 26 november 2026):
- uitgelicht       alleen de betaalde uitlichtingen (e["uitgelicht"]), van de verzenddag tot 30 dagen verder, op datum
- dit_weekend      overige evenementen op vrijdag t/m zondag na de verzenddag, op datum
- volgende_week    overige evenementen van maandag t/m zondag daarna (lang lopende alleen als ze dan beginnen)
- nieuws           nieuwsberichten van de afgelopen 7 dagen, nieuwste eerst
- nieuwe_artikelen artikelen die de afgelopen 7 dagen nieuw op de site kwamen (data/nieuwe-artikelen/)
- vacatures        open vacatures, Uitgelicht eerst
- partner          de partner voor "Partner in de spotlight": elke week een andere, niet een van de vorige
                   (data/nieuwsbrief-geschiedenis.json), met zijn komende evenementen en nieuws als aanknopingspunt
- bedrijvengids    nieuw aangemelde bedrijven (data/bedrijven-aangemeld.json) en bedrijven die hun vermelding
                   bijwerkten (data/bedrijvengids-wijzigingen.json) van de afgelopen 30 dagen, nieuwste eerst, hooguit 3,
                   alleen met een foto, als hun pagina al bestaat en ze nog niet in een eerdere nieuwsbrief stonden
                   (afspraak met Frans, 9 december). De foto's staan naast elkaar in b1.jpg, met de namen als links
                   eronder. Dit blok komt helemaal onderaan, net boven de voettekst.

Foto's: jpg in assets/nieuwsbrief/<jaar>-<week>/ (u1, z1, v1, n1, a1, p1 ...): 1080x720 voor evenementen en
nieuws, 1120x560 voor brede foto's. Deze map wordt niet opgeruimd, zodat oude nieuwsbrieven hun foto's houden.

Gebruik: python tools/nieuwsbrief_concept.py [--verzenddag 2026-12-03] [--droog]
  --droog: geen foto's maken en de geschiedenis niet bijwerken (alleen kijken)
"""
import datetime
import json
import pathlib
import re
import sys
import zoneinfo

from PIL import Image

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from agenda import dag, lokaal, tijd  # noqa: E402
from import_wordpress import ROOT, SITE, samenvatting  # noqa: E402
import nieuws  # noqa: E402
import vacatures  # noqa: E402

AMSTERDAM = zoneinfo.ZoneInfo("Europe/Amsterdam")
UIT = ROOT / "data" / "nieuwsbrief-week.json"
GESCHIEDENIS = ROOT / "data" / "nieuwsbrief-geschiedenis.json"
INSTELLINGEN = ROOT / "data" / "nieuwsbrief-instellingen.json"   # evenementen die Frans niet (uitgelicht) wil
DAGEN = ["Ma", "Di", "Wo", "Do", "Vr", "Za", "Zo"]
MAANDEN = ["jan", "feb", "mrt", "apr", "mei", "jun", "jul", "aug", "sep", "okt", "nov", "dec"]
MAX = {"uitgelicht": 6, "dit_weekend": 8, "volgende_week": 6, "nieuws": 5, "nieuwe_artikelen": 3, "vacatures": 5, "bedrijvengids": 3}

# Profiel op de site van elke partner (partners/partners.json heeft alleen de eigen website)
PARTNERPROFIEL = {
    "haantje": "/bedrijvengids/cafe-t-haantje/",
    "de-brauerij": "/bedrijvengids/de-brauerij/",
    "de-opstap": "/bedrijvengids/de-opstap-het-cursuscentrum-in-nijmegen/",
    "de-bruijn": "/bedrijvengids/de-bruijn-lunchen-op-de-markt/",
    "fietsen-op-het-spoor": "/bedrijvengids/fietsen-op-het-spoor/",
    "kleve-toerisme": "/bestemmingen/kleve/",
    "phion": "/bedrijvengids/phion-orkest-van-gelderland-overijssel/",
    "tcn-taxi": "/bedrijvengids/tcn-taxicentrale-nijmegen/",
    "vrijheidsmuseum": "/bedrijvengids/vrijheidsmuseum/",
}
# Woorden waaraan je evenementen en nieuws van een partner herkent (aanbieder, locatie, titel)
PARTNERWOORDEN = {
    "haantje": ["haantje"], "de-brauerij": ["brauerij"], "de-opstap": ["opstap"], "de-bruijn": ["bruijn"],
    "fietsen-op-het-spoor": ["fietsen op het spoor"], "kleve-toerisme": ["kleve", "kleef", "klever"],
    "phion": ["phion"], "tcn-taxi": ["tcn"], "vrijheidsmuseum": ["vrijheidsmuseum"],
}


def datumregel(e):
    """'Za 28 nov · 20.30 uur · Café 't Haantje' of 'Vr 27 nov t/m zo 6 dec · Goch', zoals in week 48."""
    s, t = dag(e, "start"), dag(e, "eind")
    if s == t:
        d = "%s %d %s" % (DAGEN[s.weekday()], s.day, MAANDEN[s.month - 1])
        if tijd(e["start"]):
            d += " · %s uur" % tijd(e["start"])
    elif (t - s).days == 1:
        d = "%s %d en %s %d %s" % (DAGEN[s.weekday()], s.day, DAGEN[t.weekday()].lower(), t.day, MAANDEN[t.month - 1])
    else:
        d = "%s %d %s t/m %s %d %s" % (DAGEN[s.weekday()], s.day, MAANDEN[s.month - 1],
                                       DAGEN[t.weekday()].lower(), t.day, MAANDEN[t.month - 1])
    return "%s · %s" % (d, e["locatie"]) if e.get("locatie") else d


def foto(bron, map_, naam, maat, droog):
    """Snijdt bron (pad in de repo) bij tot maat en bewaart als jpg; geeft het pad in de repo of None."""
    if not bron or not (ROOT / bron).is_file():
        return None
    doel = map_ / (naam + ".jpg")
    if not droog:
        img = Image.open(ROOT / bron).convert("RGB")
        w, h = maat
        schaal = max(w / img.width, h / img.height)
        img = img.resize((max(w, round(img.width * schaal)), max(h, round(img.height * schaal))), Image.LANCZOS)
        links, boven = (img.width - w) // 2, (img.height - h) // 3   # iets boven het midden: hoofden blijven heel
        img.crop((links, boven, links + w, boven + h)).save(doel, "JPEG", quality=82, optimize=True)
    return str(doel.relative_to(ROOT))


def evenement(e):
    return {"titel": e["titel"], "url": "%s/events/%s/" % (SITE, e["slug"]), "datumregel": datumregel(e),
            "start": e["start"], "eind": e["eind"], "locatie": e.get("locatie", ""), "plaats": e.get("plaats", ""),
            "toegang": e.get("toegang", ""), "prijs": e.get("prijs", ""), "soort": e.get("soort", ""),
            "aanbieder": e.get("aanbieder", ""), "tekst": samenvatting(e.get("tekst", ""), 400),
            "_bron": lokaal(e.get("afbeelding"))}


def nieuwe_artikelen(van, tot):
    lijst = []
    for p in sorted((ROOT / "data" / "nieuwe-artikelen").glob("*.json")):
        a = json.load(open(p, encoding="utf-8"))
        if a.get("taal") or not (van <= datetime.date.fromisoformat(a["date"][:10]) <= tot):
            continue
        if not (ROOT / a["slug"] / "index.html").is_file():
            continue   # nog niet gebouwd
        html_ = a["content"]["rendered"]
        src = (a.get("uitgelicht") or {}).get("src") or (re.findall(r'<img[^>]+src="([^"]+)"', html_) or [None])[0]
        lijst.append({"titel": a["title"]["rendered"], "url": "%s/%s/" % (SITE, a["slug"]), "datum": a["date"][:10],
                      "tekst": samenvatting(html_, 300), "_bron": lokaal(src)})
    return sorted(lijst, key=lambda a: a["datum"], reverse=True)


def gidsslug(tekst):
    import unicodedata
    tekst = unicodedata.normalize("NFKD", tekst).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", tekst).strip("-")


def bedrijvengids(van, tot, al_geweest):
    """Nieuwe en bijgewerkte vermeldingen in de bedrijvengids (zie de uitleg bovenaan)."""
    def lees(naam, leeg):
        pad = ROOT / "data" / naam
        return json.load(open(pad, encoding="utf-8")) if pad.exists() else leeg
    kandidaten = []
    for a in lees("bedrijven-aangemeld.json", []):
        if not a.get("bedrijf") or not a.get("ontvangen"):
            continue
        s = a.get("slug") or gidsslug(a["bedrijf"])
        opties = [s, "%s-%s" % (s, gidsslug(a.get("adres") or a.get("id", "")))]
        s = next((o for o in opties if (ROOT / "bedrijvengids" / o / "index.html").is_file()), None)
        kandidaten.append((a["ontvangen"][:10], "nieuw", s, a))
    for s, a in lees("bedrijvengids-wijzigingen.json", {}).items():
        if a.get("goedgekeurd") and (ROOT / "bedrijvengids" / s / "index.html").is_file():
            kandidaten.append((a["goedgekeurd"], "bijgewerkt", s, a))
    uit = []
    for datum, soort, s, a in sorted(kandidaten, key=lambda k: k[0], reverse=True):
        if not s or s in al_geweest or not (van <= datetime.date.fromisoformat(datum) <= tot):
            continue
        if any(x["slug"] == s for x in uit):
            continue
        bron = a.get("foto")
        if not bron or not (ROOT / bron).is_file():
            m = re.search(r'(assets/uploads/[^"\']+\.(?:webp|jpg|png))',
                          (ROOT / "bedrijvengids" / s / "index.html").read_text(encoding="utf-8"))
            bron = m.group(1) if m and (ROOT / m.group(1)).is_file() else None
        if not bron:
            continue   # zonder foto past hij niet in de rij
        soort_bedrijf = a.get("categorie", "")
        if soort_bedrijf.startswith("Staat er niet tussen"):
            soort_bedrijf = ""
        uit.append({"slug": s, "naam": (a.get("bedrijf") or s).strip(), "url": "%s/bedrijvengids/%s/" % (SITE, s),
                    "soort": soort, "categorie": soort_bedrijf, "plaats": a.get("plaats", ""), "datum": datum,
                    "tekst": samenvatting(a.get("omschrijving") or "", 200), "_bron": bron})
    return uit


def logo(img):
    """Waar: een plaatje met een (bijna) witte rand, zoals een logo, dat je beter niet bijsnijdt."""
    klein = img.convert("L").resize((60, 40))
    rand = [klein.getpixel((x, y)) for x in range(60) for y in (0, 39)] + \
           [klein.getpixel((x, y)) for y in range(40) for x in (0, 59)]
    return sum(p > 235 for p in rand) > 0.8 * len(rand)


def fotorij(bronnen, doel, droog):
    """Zet de foto's van de bedrijvengids naast elkaar (elk 384x256, 24 pixels ertussen) in één jpg."""
    if not bronnen:
        return None
    w, h, tussen = 384, 256, 24
    if not droog:
        rij = Image.new("RGB", (len(bronnen) * w + (len(bronnen) - 1) * tussen, h), "white")
        for i, bron in enumerate(bronnen):
            img = Image.open(ROOT / bron).convert("RGBA")
            vlak = Image.new("RGBA", img.size, "white")
            vlak.alpha_composite(img)
            img = vlak.convert("RGB")
            if logo(img):   # een logo heel laten, op wit met wat ruimte eromheen
                schaal = min((w - 40) / img.width, (h - 40) / img.height)
                img = img.resize((round(img.width * schaal), round(img.height * schaal)), Image.LANCZOS)
                rij.paste(img, (i * (w + tussen) + (w - img.width) // 2, (h - img.height) // 2))
                continue
            schaal = max(w / img.width, h / img.height)
            img = img.resize((max(w, round(img.width * schaal)), max(h, round(img.height * schaal))), Image.LANCZOS)
            links, boven = (img.width - w) // 2, (img.height - h) // 3
            rij.paste(img.crop((links, boven, links + w, boven + h)), (i * (w + tussen), 0))
        rij.save(doel, "JPEG", quality=82, optimize=True)
    return str(doel.relative_to(ROOT))


def kies_partner(geschiedenis, evenementen, berichten, vandaag):
    partners = [p for p in json.load(open(ROOT / "partners" / "partners.json", encoding="utf-8"))["partners"]
                if p["id"] in PARTNERPROFIEL and (not p.get("eind") or p["eind"] >= vandaag.isoformat())]
    geweest = [w.get("partner") for w in geschiedenis]
    # Nog nooit in de spotlight eerst, daarnaast het langst geleden; bij gelijke stand de volgorde van partners.json
    def laatst(p):
        return max((i for i, g in enumerate(geweest) if g == p["id"]), default=-1)
    p = min(partners, key=lambda p: (laatst(p), partners.index(p)))
    woorden = PARTNERWOORDEN.get(p["id"], [])
    def van_partner(*velden):
        return any(w in " ".join(velden).lower() for w in woorden)
    komend = [evenement(e) for e in evenementen if dag(e, "eind") >= vandaag
              and van_partner(e.get("aanbieder", ""), e.get("bedrijf", ""), e.get("locatie", ""), e["titel"])]
    komend.sort(key=lambda e: e["start"])
    recent = [{"titel": b["titel"], "url": "%s/nieuwsoverzicht/%s/" % (SITE, b["slug"]), "datum": b["datum"][:10]}
              for b in berichten if van_partner(b["titel"], b.get("tekst", "")[:600])][:3]
    for e in komend:
        e.pop("_bron")
    return {"id": p["id"], "naam": p["naam"], "website": p["url"], "profiel": SITE + PARTNERPROFIEL[p["id"]],
            "komende_evenementen": komend[:5], "recent_nieuws": recent,
            "vorige_spotlights": [g for g in geweest if g][-4:]}


def main(verzenddag, droog):
    week = "%d-%02d" % verzenddag.isocalendar()[:2]
    map_ = ROOT / "assets" / "nieuwsbrief" / week
    if not droog:
        map_.mkdir(parents=True, exist_ok=True)
    vrijdag = verzenddag + datetime.timedelta(days=(4 - verzenddag.weekday()) % 7)
    zondag = vrijdag + datetime.timedelta(days=2)
    maandag, zondag2 = zondag + datetime.timedelta(days=1), zondag + datetime.timedelta(days=7)
    sinds = verzenddag - datetime.timedelta(days=7)

    instellingen = json.load(open(INSTELLINGEN, encoding="utf-8")) if INSTELLINGEN.exists() else {}
    weg = set(instellingen.get("niet_in_nieuwsbrief", []))
    evenementen = [e for e in json.load(open(ROOT / "data" / "evenementen.json", encoding="utf-8")) if e["slug"] not in weg]
    def loopt(e, van, tot):
        return dag(e, "eind") >= van and dag(e, "start") <= tot
    def lang(e):
        return (dag(e, "eind") - dag(e, "start")).days > 14
    volgorde = lambda e: (e["start"], e["slug"])  # noqa: E731

    niet_uit = set(instellingen.get("niet_in_uitgelicht", []))
    uitgelicht = sorted((e for e in evenementen if e["uitgelicht"] and e["slug"] not in niet_uit
                         and loopt(e, verzenddag, verzenddag + datetime.timedelta(days=30))), key=volgorde)
    gratis = [e for e in evenementen if not e["uitgelicht"] or e["slug"] in niet_uit]
    weekend = sorted((e for e in gratis if loopt(e, vrijdag, zondag) and (not lang(e) or dag(e, "start") >= sinds)),
                     key=volgorde)
    volgende = sorted((e for e in gratis if loopt(e, maandag, zondag2) and e not in weekend
                       and (not lang(e) or dag(e, "start") >= maandag)), key=volgorde)

    berichten = sorted(nieuws.laad(), key=lambda b: (b["datum"], b["slug"]), reverse=True)
    recent = [b for b in berichten if sinds <= datetime.date.fromisoformat(b["datum"][:10]) <= verzenddag]

    geschiedenis = json.load(open(GESCHIEDENIS, encoding="utf-8")) if GESCHIEDENIS.exists() else []
    geschiedenis = [g for g in geschiedenis if g["week"] != week]   # opnieuw draaien in dezelfde week

    uit = {
        "week": week, "weeknummer": verzenddag.isocalendar()[1], "verzenddag": verzenddag.isoformat(),
        "gemaakt": datetime.datetime.now(AMSTERDAM).isoformat(timespec="minutes"),
        "weekend": [vrijdag.isoformat(), zondag.isoformat()], "volgende_week": [maandag.isoformat(), zondag2.isoformat()],
        "foto_basis": SITE + "/",
        "uitgelicht": [evenement(e) for e in uitgelicht[:MAX["uitgelicht"]]],
        "dit_weekend": [evenement(e) for e in weekend[:MAX["dit_weekend"]]],
        "volgende_week_lijst": [evenement(e) for e in volgende[:MAX["volgende_week"]]],
        "meer_in_agenda": max(0, len(weekend) - MAX["dit_weekend"]) + max(0, len(volgende) - MAX["volgende_week"]),
        "nieuws": [{"titel": b["titel"], "url": "%s/nieuwsoverzicht/%s/" % (SITE, b["slug"]), "datum": b["datum"][:10],
                    "tekst": b.get("beschrijving") or samenvatting(b["tekst"], 300), "_bron": lokaal(b.get("foto"))}
                   for b in recent[:MAX["nieuws"]]],
        "nieuwe_artikelen": nieuwe_artikelen(sinds, verzenddag)[:MAX["nieuwe_artikelen"]],
        "vacatures": [{"functie": v["functie"], "werkgever": v["werkgever"], "url": "%s/vacatures/%s/" % (SITE, v["slug"]),
                       "uitgelicht": bool(v.get("uitgelicht")), "kenmerken": vacatures.kenmerken(v),
                       "tekst": v.get("kort") or samenvatting(v.get("tekst", ""), 250)}
                      for v in vacatures.open_vacatures(verzenddag)[:MAX["vacatures"]]],
        "partner": kies_partner(geschiedenis, evenementen, berichten, verzenddag),
        "bedrijvengids": bedrijvengids(verzenddag - datetime.timedelta(days=30), verzenddag,
                                       {s for g in geschiedenis for s in g.get("bedrijven", [])})[:MAX["bedrijvengids"]],
    }

    # Foto's: evenementen en nieuws 3:2, brede foto's 2:1
    for sleutel, letter, maat in (("uitgelicht", "u", (1080, 720)), ("dit_weekend", "z", (1080, 720)),
                                  ("volgende_week_lijst", "v", (1080, 720)), ("nieuws", "n", (1080, 720)),
                                  ("nieuwe_artikelen", "a", (1120, 560))):
        for i, x in enumerate(uit[sleutel], 1):
            x["foto"] = foto(x.pop("_bron"), map_, "%s%d" % (letter, i), maat, droog)

    # Bedrijvengids: de foto's naast elkaar in één rij
    uit["bedrijvengids_foto"] = fotorij([b.pop("_bron") for b in uit["bedrijvengids"]], map_ / "b1.jpg", droog)

    # Spotlight: de hoofdfoto van het profiel van de partner op de site, breed
    pagina = ROOT / PARTNERPROFIEL[uit["partner"]["id"]].strip("/") / "index.html"
    bron = None
    if pagina.is_file():
        m = re.search(r'(assets/uploads/[^"\']+\.(?:webp|jpg|png))', pagina.read_text(encoding="utf-8"))
        bron = m.group(1) if m else None
    uit["partner"]["foto"] = foto(bron, map_, "p1", (1120, 560), droog)

    if not droog:
        UIT.write_text(json.dumps(uit, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        geschiedenis.append({"week": week, "verzenddag": verzenddag.isoformat(), "partner": uit["partner"]["id"],
                             "bedrijven": [b["slug"] for b in uit["bedrijvengids"]]})
        GESCHIEDENIS.write_text(json.dumps(sorted(geschiedenis, key=lambda g: g["week"]), ensure_ascii=False, indent=1) + "\n",
                                encoding="utf-8")
    print("nieuwsbrief %s (verzenden %s): %d uitgelicht, %d dit weekend, %d volgende week, %d nieuws, %d artikelen, "
          "%d vacatures, %d in de bedrijvengids, partner %s" % (week, verzenddag, len(uit["uitgelicht"]), len(uit["dit_weekend"]),
                                        len(uit["volgende_week_lijst"]), len(uit["nieuws"]), len(uit["nieuwe_artikelen"]),
                                        len(uit["vacatures"]), len(uit["bedrijvengids"]), uit["partner"]["naam"]))


if __name__ == "__main__":
    if "--verzenddag" in sys.argv:
        d = datetime.date.fromisoformat(sys.argv[sys.argv.index("--verzenddag") + 1])
    else:   # de eerstvolgende donderdag (op donderdag zelf: vandaag)
        vandaag = datetime.datetime.now(AMSTERDAM).date()
        d = vandaag + datetime.timedelta(days=(3 - vandaag.weekday()) % 7)
    main(d, "--droog" in sys.argv)
