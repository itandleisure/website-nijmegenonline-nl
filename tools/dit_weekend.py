"""Bouwt /dit-weekend/ "Wat te doen in Nijmegen dit weekend": een vaste pagina die elke week vanzelf over het komende
weekend gaat. Draait elke nacht mee met .github/workflows/agenda.yml, direct na tools/agenda.py.

Afgesproken met Frans (29-11-2026): geen handwerk. Wat er op de pagina staat:
- Het weekend: vrijdag t/m zondag van deze week. Van maandag tot en met donderdag is dat het komende weekend, op
  vrijdag tot en met zondag wat er van het weekend nog over is (zelfde keuze als de Reel van tools/video.py).
- De evenementen uit data/evenementen.json die in dat weekend vallen, per dag; meerdaagse evenementen en exposities
  apart. Een afgelopen dag valt er 's nachts vanzelf af.
- Bovenaan "Onze tips": dezelfde vijf als in de weekendcarrousel en de Reel (social.carrousel), uitgelicht eerst.
  Die staan daarna niet nog een keer bij hun dag.
- Een korte inleiding die elke week anders is. Op donderdag (of de eerste nacht daarna dat het lukt) schrijft Claude
  die uit de evenementen van dat weekend en bewaart hem in data/dit-weekend.json. Zonder ANTHROPIC_API_KEY, als Claude
  een fout geeft of als de tekst de controle niet haalt, en van maandag tot woensdag: een vaste tekst die per week wisselt.
- Vaste weekendinformatie (markt op zaterdag, koopzondag) als veelgestelde vragen, seizoenspagina's
  (data/social-instellingen.json, "seizoen") en de link om zelf een evenement aan te melden.
- Schema: WebPage met dateModified, ItemList met de evenementpagina's (die zelf het Event-schema hebben), FAQPage en
  BreadcrumbList. dateModified (en dus lastmod in sitemap.xml) verandert alleen als de lijst verandert.

Gebruik: python tools/dit_weekend.py [--datum 2026-12-03] [--geen-claude]
Daarna: python tools/build.py (header, footer, zijbalk).
"""
import datetime
import hashlib
import json
import os
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import agenda  # noqa: E402
from agenda import AANMELDEN, DAGEN, MAANDEN, OVERZICHT, dag, eventkaart  # noqa: E402
from import_wordpress import SITE, VOET, esc, kop, samenvatting  # noqa: E402
import bezoekers  # noqa: E402
import koppeling  # noqa: E402

SLUG = "dit-weekend"
DATA = ROOT / "data" / "dit-weekend.json"
MODEL = os.environ.get("MODEL_SOCIAL") or "claude-sonnet-5-5"
LANG = 14   # dagen; wat langer loopt is een expositie en staat onder "Het hele weekend te zien"

SYSTEEM = """Je schrijft voor NijmegenOnline, de stadsgids van Nijmegen, de inleiding van de pagina "Wat te doen in
Nijmegen dit weekend". Je krijgt de datum van het weekend en de evenementen uit de agenda.

Regels:
- 2 of 3 zinnen, samen 45 tot 75 woorden. Nederlands op B1-niveau, vriendelijk en concreet, je spreekt de lezer aan met je.
- Noem 2 of 3 evenementen bij naam, met de dag en de plek. Kies wat de meeste mensen leuk vinden; evenementen met
  "uitgelicht": true gaan voor.
- Gebruik alleen wat in de gegevens staat. Verzin geen tijden, prijzen, weer, sfeer of andere feiten.
- Geen links, hashtags, emoji, uitroeptekens, gedachtestreepjes of aanhalingstekens. Geen "t/m", schrijf "tot en met".
- Begin niet met "Dit weekend" of "Ben je", en niet met de vorige inleiding.
Geef alleen de tekst."""


# ---------------------------------------------------------------- het weekend en de evenementen

def weekend(vandaag):
    """(eerste dag op de pagina, vrijdag, zondag). Ma-do: het komende weekend; vr-zo: vanaf vandaag."""
    vrijdag = vandaag + datetime.timedelta(days=4 - vandaag.weekday())
    return max(vandaag, vrijdag), vrijdag, vrijdag + datetime.timedelta(days=2)


def periode(van, tot):
    if van.month == tot.month:
        return "%d t/m %d %s" % (van.day, tot.day, MAANDEN[tot.month - 1])
    return "%d %s t/m %d %s" % (van.day, MAANDEN[van.month - 1], tot.day, MAANDEN[tot.month - 1])


def lang(e):
    return (dag(e, "eind") - dag(e, "start")).days > LANG


def in_weekend(evenementen, van, tot):
    lijst = [e for e in evenementen if dag(e, "start") <= tot and dag(e, "eind") >= van]
    return sorted(lijst, key=lambda e: (not e["uitgelicht"], e["start"], e["slug"]))


def indeling(lijst, van, tot):
    """[(kop, id, evenementen)]: eendaagse per dag, dan meerdaagse, dan exposities die langer lopen."""
    groepen = []
    d = van
    while d <= tot:
        op_dag = sorted((e for e in lijst if dag(e, "start") == dag(e, "eind") == d),
                        key=lambda e: (not e["uitgelicht"], e["start"], e["slug"]))
        if op_dag:
            groepen.append(("%s %d %s" % (DAGEN[d.weekday()].capitalize(), d.day, MAANDEN[d.month - 1]), DAGEN[d.weekday()], op_dag))
        d += datetime.timedelta(days=1)
    meer = [e for e in lijst if dag(e, "start") != dag(e, "eind") and not lang(e)]
    if meer:
        groepen.append(("Meerdere dagen", "meerdere-dagen", meer))
    expo = [e for e in lijst if lang(e)]
    if expo:
        groepen.append(("Het hele weekend te zien", "te-zien", expo))
    return groepen


def tips(van, tot, vandaag):
    """Dezelfde keuze als de weekendcarrousel en de Reel; None als er te weinig evenementen met een foto zijn."""
    try:
        import social
        k = social.carrousel("weekend", van, tot, vandaag, [], SITE)
    except Exception as fout:   # noqa: BLE001  tips zijn een extraatje, de pagina moet er altijd komen
        print("dit-weekend: geen tips (%s)" % fout)
        return []
    return [s.split(":", 1)[1] for s in k["sleutels"]] if k else []


# ---------------------------------------------------------------- de inleiding

def korte_dag(e, van):
    s, t = max(dag(e, "start"), van), dag(e, "eind")
    if s == t:
        return "op %s" % DAGEN[s.weekday()] + (" om %s uur" % agenda.tijd(e["start"]) if agenda.tijd(e["start"]) else "")
    return "het hele weekend" if lang(e) else "van %s tot en met %s" % (DAGEN[s.weekday()], DAGEN[t.weekday()])


def plek(e):
    return agenda.plek_tekst(e) or "Nijmegen"


OPENINGEN = [
    "Nog geen plannen voor het weekend van %s? In onze agenda staan %s.",
    "Wat ga je doen in het weekend van %s? We zetten %s voor je op een rij.",
    "Voor het weekend van %s vind je hieronder %s in Nijmegen en de regio.",
    "Zin om erop uit te gaan in het weekend van %s? Hieronder staan %s.",
]


def vaste_intro(lijst, uitgekozen, van, vrijdag, tot):
    """Inleiding zonder Claude: wisselt per week van opening en noemt de eerste twee tips."""
    if not lijst:
        return ("Voor het weekend van %s staan er nog geen evenementen in onze agenda. Hieronder vind je wat je in Nijmegen "
                "elk weekend kunt doen, van de markt op zaterdag tot een wandeling in de Ooijpolder." % periode(vrijdag, tot))
    aantal = "%d evenement%s" % (len(lijst), "" if len(lijst) == 1 else "en")
    tekst = OPENINGEN[vrijdag.isocalendar()[1] % len(OPENINGEN)] % (periode(vrijdag, tot), aantal)
    noem = [e for e in uitgekozen if not lang(e)][:2] or uitgekozen[:2]
    if noem:
        delen = ["%s (%s, %s)" % (e["titel"], korte_dag(e, van), plek(e)) for e in noem]
        tekst += " Onze tip%s: %s." % ("s" if len(delen) > 1 else "", " en ".join(delen))
    return tekst


def controleer(tekst, lijst):
    woorden = len(tekst.split())
    if not 30 <= woorden <= 95:
        return "%d woorden" % woorden
    if re.search(r"https?://|www\.|#|!|—|–|t/m", tekst):
        return "link, hashtag, uitroepteken, streepje of afkorting"
    if re.match(r"\s*(dit weekend|ben je)\b", tekst, re.I):
        return "begint met een verboden opening"
    # minstens één evenement moet herkenbaar genoemd worden (eerste woorden van de titel)
    def kern(t):
        return " ".join(re.findall(r"\w+", t.lower())[:2])
    if lijst and not any(kern(e["titel"]) in tekst.lower() for e in lijst):
        return "noemt geen evenement uit de lijst"
    return ""


def claude_intro(lijst, van, vrijdag, tot, vorige):
    if not os.environ.get("ANTHROPIC_API_KEY") or not lijst:
        return None
    try:
        import anthropic
    except ImportError:
        return None
    gegevens = {"weekend": "vrijdag %s" % periode(vrijdag, tot), "evenementen": [
        {"titel": e["titel"], "wanneer": korte_dag(e, van), "waar": plek(e), "soort": e.get("soort") or "",
         "toegang": e.get("toegang") or "", "uitgelicht": bool(e["uitgelicht"]), "omschrijving": samenvatting(e["tekst"], 200)}
        for e in lijst[:25]]}
    bericht = "Vorige inleiding (niet herhalen): %s\n\nGegevens:\n%s" % (vorige or "geen", json.dumps(gegevens, ensure_ascii=False, indent=1))
    client = anthropic.Anthropic()
    for poging in range(2):
        try:
            r = client.messages.create(model=MODEL, max_tokens=400, system=SYSTEEM,
                                       messages=[{"role": "user", "content": bericht}])
            tekst = re.sub(r"\s+", " ", next(b.text for b in r.content if b.type == "text")).strip()
        except Exception as fout:   # noqa: BLE001  zonder Claude komt de vaste tekst
            print("dit-weekend: Claude gaf een fout (%s), vaste tekst" % fout)
            return None
        reden = controleer(tekst, lijst)
        if not reden:
            return tekst
        print("dit-weekend: inleiding afgekeurd (%s)%s" % (reden, ", nog een keer" if poging == 0 else ", vaste tekst"))
        bericht += "\n\nJe vorige tekst werd afgekeurd: %s. Houd je aan de regels." % reden
    return None


# ---------------------------------------------------------------- vaste weekendinformatie

def faq(lijst, uitgekozen, van, vrijdag, tot):
    noem = uitgekozen[:3] or lijst[:3]
    if noem:
        wat = ("In het weekend van %s staan er %d evenementen in de agenda van NijmegenOnline, onder meer %s."
               % (periode(vrijdag, tot), len(lijst), ", ".join("%s (%s, %s)" % (e["titel"], korte_dag(e, van), plek(e)) for e in noem)))
    else:
        wat = ("Voor het weekend van %s staan er nog geen evenementen in de agenda. Elk weekend kun je naar de markt op "
               "zaterdag, op zondag winkelen in de binnenstad of wandelen in de Ooijpolder en Heumensoord." % periode(vrijdag, tot))
    return [
        ("Wat is er dit weekend te doen in Nijmegen?", wat),
        ("Is er dit weekend markt in Nijmegen?",
         "Ja, op zaterdag. Dan is de weekmarkt in de binnenstad, met de boerenmarkt op het Kelfkensbos en de boekenmarkt "
         "op het Mariënburgplein. Op zondag is er geen vaste weekmarkt. Rond feestdagen kan het anders zijn."),
        ("Zijn de winkels in Nijmegen op zondag open?",
         "Ja. In Nijmegen is het elke zondag koopzondag. De winkels in de binnenstad zijn dan meestal open van 12.00 tot 17.00 uur."),
        ("Wat kun je in Nijmegen doen als het regent?",
         "Ga naar een museum zoals het Valkhof of het Vrijheidsmuseum in Groesbeek, naar de film, zwemmen of uit eten. "
         "Meer tips staan op onze pagina Nijmegen bij regen."),
    ]


def meer_links(vrijdag, root):
    """Seizoenspagina's van deze maand (data/social-instellingen.json, "seizoen") en vaste weekendpagina's, als lijst."""
    try:
        inst = json.load(open(ROOT / "data" / "social-instellingen.json", encoding="utf-8"))
    except (OSError, ValueError):
        inst = {}
    paden = [p for p, maanden in inst.get("seizoen", {}).items() if vrijdag.month in maanden][:2]
    paden += ["/markten-nijmegen/", "/nijmegen-bij-regen/", "/weekend-nijmegen/", "/thema/uitgaan-nijmegen/"]
    regels = []
    for p in paden:
        info = bezoekers.eigen_pagina(p)
        if info:
            regels.append('            <li><a href="%s%s">%s</a>: %s</li>' % (root, p.lstrip("/"), esc(info["titel"]), esc(info["tekst"])))
    return regels


# ---------------------------------------------------------------- de pagina

def pagina(lijst, groepen, uitgekozen, intro, bijgewerkt, van, vrijdag, tot):
    root = "../"
    canonical = "%s/%s/" % (SITE, SLUG)
    wanneer = periode(vrijdag, tot)
    titel = "Wat te doen in Nijmegen dit weekend? (%s)" % wanneer
    beschrijving = samenvatting("<p>Wat te doen in Nijmegen dit weekend, %s? %s</p>" % (wanneer, intro), 158)
    vragen = faq(lijst, uitgekozen, van, vrijdag, tot)
    alle = uitgekozen + [e for g in groepen for e in g[2] if e not in uitgekozen]
    ld = [
        {"@context": "https://schema.org", "@type": "WebPage", "name": titel, "url": canonical, "description": beschrijving,
         "inLanguage": "nl", "dateModified": bijgewerkt.isoformat(),
         "about": {"@type": "City", "name": "Nijmegen"},
         "mainEntity": {"@type": "ItemList", "name": "Evenementen in Nijmegen in het weekend van %s" % wanneer,
                        "numberOfItems": len(alle),
                        "itemListElement": [{"@type": "ListItem", "position": n, "name": e["titel"],
                                             "url": "%s/events/%s/" % (SITE, e["slug"])} for n, e in enumerate(alle, 1)]}},
        {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": v, "acceptedAnswer": {"@type": "Answer", "text": a}} for v, a in vragen]},
        {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": SITE + "/"},
            {"@type": "ListItem", "position": 2, "name": "Agenda", "item": "%s/%s/" % (SITE, OVERZICHT)},
            {"@type": "ListItem", "position": 3, "name": "Dit weekend", "item": canonical}]},
    ]
    extra = "".join('\n  <script type="application/ld+json">%s</script>' % json.dumps(x, ensure_ascii=False) for x in ld)
    foto = next((e["afbeelding"] for e in alle if e["afbeelding"]), None)
    out = [kop(titel, beschrijving, canonical, root, foto, extra)]
    out.append('  <main class="artikel-wrap">\n    <div class="container">\n      <div class="artikel-layout">\n      <article class="artikel dit-weekend">')
    out.append('        <div class="kruimelpad"><a href="%s">Home</a> › <a href="%s%s/">Agenda</a> › Dit weekend</div>' % (root, root, OVERZICHT))
    out.append('        <p class="gidslabel">Weekendtips · elke week nieuw</p>')
    out.append("        <h1>Wat te doen in Nijmegen dit weekend</h1>")
    d = bijgewerkt
    out.append('        <p class="dit-weekend__wanneer"><strong>Vrijdag %s</strong> · bijgewerkt op %s %d %s</p>'
               % (esc(wanneer), DAGEN[d.weekday()], d.day, MAANDEN[d.month - 1]))
    out.append('        <div class="inhoud-tekst"><p class="pagina__intro">%s</p></div>' % esc(intro))
    if groepen:
        out.append('        <nav class="gidsen-filter" aria-label="Op deze pagina">%s</nav>'
                   % "".join('<a class="knop-link" href="#%s">%s</a>' % (i, esc(k.split(" ")[0] if i in DAGEN else k)) for k, i, _ in groepen))
    if uitgekozen:
        out.append('        <section class="gids-sectie" id="tips">\n          <h2>Onze tips voor dit weekend</h2>\n          <div class="eventlijst">')
        out.extend("            " + eventkaart(e, van, root) for e in uitgekozen)
        out.append("          </div>\n        </section>")
    for k, i, evenementen in groepen:
        out.append('        <section class="gids-sectie" id="%s">\n          <h2>%s</h2>\n          <div class="eventlijst">' % (i, esc(k)))
        out.extend("            " + eventkaart(e, van, root) for e in evenementen)
        out.append("          </div>\n        </section>")
    if not lijst:
        out.append('        <p>Er staan voor dit weekend nog geen evenementen in de agenda. Kijk in de <a href="%s%s/">hele agenda</a> '
                   'wat er binnenkort te doen is.</p>' % (root, OVERZICHT))
    out.append('        <p class="gids-cta"><a class="knop" href="%s">Evenement aanmelden</a> <a href="%s%s/?wanneer=weekend">'
               'Bekijk het weekend in de agenda</a></p>' % (AANMELDEN, root, OVERZICHT))
    out.append('        <p>Organiseer je dit weekend zelf iets in Nijmegen of de regio? <a href="%s">Meld je evenement aan</a>, '
               'dan staat het gratis in de agenda en maakt het kans op deze pagina.</p>' % AANMELDEN)
    links = meer_links(vrijdag, root)
    if links:
        out.append('        <section class="gids-sectie inhoud-tekst" id="meer">\n          <h2>Meer doen in het weekend</h2>\n          <ul>')
        out.extend(links)
        out.append("          </ul>\n        </section>")
    out.append('        <section class="faq" id="veelgestelde-vragen">\n          <h2>Veelgestelde vragen over het weekend in Nijmegen</h2>')
    out.extend("          <details><summary>%s</summary><p>%s</p></details>" % (esc(v), esc(a)) for v, a in vragen)
    out.append("        </section>")
    out.append('        <div class="partner-slider" data-plaatsing="blog"></div>')
    out.append("      </article>\n\n      <!-- zijbalk --><!-- /zijbalk -->\n      </div>\n    </div>\n  </main>")
    out.append(VOET)
    return "\n".join(out)


def main(vandaag, claude=True):
    evenementen = json.load(open(ROOT / "data" / "evenementen.json", encoding="utf-8"))
    aanbieders = json.load(open(ROOT / "data" / "aanbieders.json", encoding="utf-8"))
    agenda.verrijk(evenementen, aanbieders)
    van, vrijdag, tot = weekend(vandaag)
    lijst = in_weekend(evenementen, van, tot)
    per_slug = {e["slug"]: e for e in lijst}
    uitgekozen = [per_slug[s] for s in tips(van, tot, vandaag) if s in per_slug]
    groepen = indeling([e for e in lijst if e not in uitgekozen], van, tot)

    staat = json.load(open(DATA, encoding="utf-8")) if DATA.is_file() else {}
    sleutel = vrijdag.isoformat()
    intro = staat.get("intro") if staat.get("weekend") == sleutel else None
    # Op donderdag een nieuwe inleiding van Claude (lukt het niet, dan de volgende nacht nog een keer)
    if claude and vandaag.weekday() >= 3 and not (intro and staat.get("door") == "claude"):
        nieuw = claude_intro(uitgekozen + [e for e in lijst if e not in uitgekozen], van, vrijdag, tot, staat.get("intro"))
        if nieuw:
            intro, staat = nieuw, {**staat, "weekend": sleutel, "intro": nieuw, "door": "claude", "geschreven": vandaag.isoformat()}
    if not intro:
        intro = vaste_intro(lijst, uitgekozen, van, vrijdag, tot)

    # dateModified alleen verder als de lijst of de tekst echt verandert
    vingerafdruk = hashlib.sha1(json.dumps([sleutel, intro, [e["slug"] for e in uitgekozen],
                                            [(k, [e["slug"] for e in g]) for k, _, g in groepen]]).encode()).hexdigest()[:12]
    if staat.get("vingerafdruk") != vingerafdruk:
        staat.update({"vingerafdruk": vingerafdruk, "bijgewerkt": vandaag.isoformat()})
    bijgewerkt = datetime.date.fromisoformat(staat["bijgewerkt"])
    DATA.write_text(json.dumps(staat, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    (ROOT / SLUG).mkdir(exist_ok=True)
    (ROOT / SLUG / "index.html").write_text(pagina(lijst, groepen, uitgekozen, intro, bijgewerkt, van, vrijdag, tot), encoding="utf-8")
    door = staat.get("door") if staat.get("weekend") == sleutel and intro == staat.get("intro") else "sjabloon"
    print("Dit weekend %s: %d evenementen, %d tips, inleiding door %s" % (periode(vrijdag, tot), len(lijst), len(uitgekozen), door))


if __name__ == "__main__":
    datum = sys.argv[sys.argv.index("--datum") + 1] if "--datum" in sys.argv else None
    main(datetime.date.fromisoformat(datum) if datum else datetime.date.today(), claude="--geen-claude" not in sys.argv)
