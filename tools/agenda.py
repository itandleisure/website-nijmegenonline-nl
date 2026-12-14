"""Bouwt de agenda uit data/evenementen.json. Draait elke nacht (zie .github/workflows/agenda.yml).

- /nijmegen-evenementen-overzicht/   alle komende evenementen per maand (/agenda/ verwijst hierheen)
- /events/<slug>/                    een pagina per evenement
- /event-location/<aanbieder>/       alle evenementen van een aanbieder (EventOn-locatie, data/aanbieders.json)
- homepage en zijbalk                de eerstvolgende evenementen (tussen <!-- agenda --> en <!-- binnenkort -->)
- /bestemmingen/<plaats>/            de agenda van die plaats (tussen <!-- agenda-plaats --> en <!-- /agenda-plaats -->)

Bedrijf en plaats (besluit Frans, 2-11-2026, zie tools/koppeling.py): elk evenement hoort bij een plaats ("plaats", anders
uit het adres of van de aanbieder) en, als het kan, bij een bedrijf uit de gids ("bedrijf", anders "bedrijf" van de
aanbieder). De evenementpagina krijgt dan het kaartje "Over <bedrijf>", de bedrijfspagina de komende evenementen
(tools/bedrijvengids.py) en het overzicht een filter op plaats.

Afgesproken met Frans (22-10-2026):
- Een evenement verdwijnt de dag na afloop uit de agenda, de homepage en de zijbalk.
- De pagina blijft nog BEWAAR_DAGEN staan met "Dit evenement is afgelopen" en daarna verwijst hij met
  een 301 naar de agenda (_redirects, blok "# agenda", plus een noindex-pagina voor GitHub Pages).
  Hoort een afgelopen evenement bij een vaste pagina (bijv. de kerstmarkt in Kleve), zet het dan in
  data/evenementen-doorverwijzingen.json ({"slug": "/pad/"}); dan verwijst het daarheen in plaats van naar de agenda.
- Terugkerende evenementen ("terugkerend": true) houden altijd hun pagina; zet daar elk jaar de nieuwe
  datum in.

Een evenement toevoegen: een nieuw item in data/evenementen.json met slug, titel, start en eind
("2026-11-28T20:30" of alleen "2026-11-28" voor de hele dag), locatie, adres, afbeelding, alt, tekst (HTML),
uitgelicht (klanten: groen, bovenaan en met een link naar hun site in "link"; de rest is een gewone,
gratis vermelding). Daarna: python tools/agenda.py && python tools/build.py
Evenementen uit een mail (tools/aanmeldingen.py) hebben ook bijschrift (fotograaf of bron) en fotos: de andere
foto's uit de mail, elk met een eigen bijschrift, onder de tekst.

Gebruik: python tools/agenda.py [--datum 2026-10-22]
"""
import datetime
import html
import json
import pathlib
import re
import shutil
import sys
import urllib.parse
import zoneinfo

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from import_wordpress import DOORVERWIJZING, SITE, VOET, datum_nl, esc, kop, samenvatting  # noqa: E402
import evenement_indeling  # noqa: E402
import koppeling  # noqa: E402
import nieuws  # noqa: E402

BEWAAR_DAGEN = 92
OVERZICHT = "nijmegen-evenementen-overzicht"
AANBIEDERS = "event-location"
AANMELDEN = SITE + "/evenement-aanmelden/"
MAANDEN = ["januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus", "september",
           "oktober", "november", "december"]
DAGEN = ["maandag", "dinsdag", "woensdag", "donderdag", "vrijdag", "zaterdag", "zondag"]


def dag(e, veld):
    return datetime.date.fromisoformat(e[veld][:10])


def tijd(waarde):
    return waarde[11:16].replace(":", ".") if "T" in waarde else ""


def korte_datum(d):
    return "%d %s" % (d.day, MAANDEN[d.month - 1][:3])


def wanneer(e):
    """'zaterdag 28 november 2026, 20.30 uur' of 'vrijdag 30 oktober t/m maandag 2 november 2026'."""
    s, t = dag(e, "start"), dag(e, "eind")
    if s == t:
        tekst = "%s %d %s %d" % (DAGEN[s.weekday()], s.day, MAANDEN[s.month - 1], s.year)
        if tijd(e["start"]):
            tekst += ", %s" % tijd(e["start"])
            tekst += " tot %s uur" % tijd(e["eind"]) if tijd(e["eind"]) and e["eind"] != e["start"] else " uur"
        return tekst
    begin = "%s %d %s" % (DAGEN[s.weekday()], s.day, MAANDEN[s.month - 1]) + (" %d" % s.year if s.year != t.year else "")
    return "%s t/m %s %d %s %d" % (begin, DAGEN[t.weekday()], t.day, MAANDEN[t.month - 1], t.year)


def kort_wanneer(e, vandaag):
    s, t = dag(e, "start"), dag(e, "eind")
    if t < vandaag:
        return "%s %d" % (korte_datum(s), s.year)
    if s < vandaag:
        return "Nu, t/m %s" % korte_datum(t)
    if s == t:
        return korte_datum(s) + (", %s uur" % tijd(e["start"]) if tijd(e["start"]) else "")
    return "%s – %s" % (korte_datum(s), korte_datum(t))


def lokaal(url):
    """Afbeelding van wp-content/uploads naar de eigen webp (die maakt tools/afbeeldingen.py)."""
    m = re.match(r"https?://(?:www\.)?nijmegenonline\.nl/wp-content/uploads/(.+)\.(?:png|jpe?g|gif|webp)$", url or "", re.I)
    if m:
        return "assets/uploads/%s.webp" % m.group(1) if (ROOT / ("assets/uploads/%s.webp" % m.group(1))).is_file() else None
    # Foto's die al op de nieuwe site staan (aanmeldingen via het formulier)
    m = re.match(r"https?://(?:www\.)?nijmegenonline\.nl/(assets/.+)$", url or "", re.I)
    return m.group(1) if m and (ROOT / m.group(1)).is_file() else None


# Kaartfoto voor evenementen zonder eigen foto: een andere foto van dezelfde aanbieder (vult main() in)
VERVANGFOTO = {}


def kaartfoto(e, root, klasse):
    """<img> voor een kaart. Logo's en banners (heel breed of staand) worden heel getoond in plaats van bijgesneden."""
    foto = lokaal(e["afbeelding"]) or VERVANGFOTO.get(e.get("aanbieder")) or nieuws.standaardfoto(e["slug"])
    if not foto:
        return ""
    try:
        from PIL import Image
        b, h = Image.open(ROOT / foto).size
        heel = b / h > 2 or b / h < 0.9
    except Exception:
        heel = False
    return '<img src="%s%s" alt="" loading="lazy"%s>' % (root, foto, ' class="%s"' % klasse if heel else "")


def verrijk(evenementen, aanbieders):
    """Zet bij elk evenement (alleen in het geheugen) de plaats en het bedrijf, zie tools/koppeling.py."""
    for e in evenementen:
        e["_plaats"] = koppeling.plaats_van_evenement(e, aanbieders)
        e["_bedrijf"] = koppeling.bedrijf_van_evenement(e, aanbieders)
    return evenementen


def plek_tekst(e):
    """Locatie, met de plaats erachter als die buiten Nijmegen ligt en nog niet in de naam staat."""
    plaats = e.get("_plaats") or ""
    if plaats and plaats != "Nijmegen" and koppeling.plaats_van(e["locatie"]) != plaats:
        return ", ".join(x for x in (e["locatie"], plaats) if x)
    return e["locatie"]


def eventkaart(e, vandaag, root):
    s = max(dag(e, "start"), vandaag) if dag(e, "eind") >= vandaag else dag(e, "start")
    img = kaartfoto(e, root, "eventkaart__heel")
    plek = plek_tekst(e)
    plaats = '<span class="eventkaart__plaats">%s</span>' % esc(plek) if plek else ""
    label = '<span class="eventkaart__label">Uitgelicht</span>' if e["uitgelicht"] else ""
    prijs = evenement_indeling.prijslabel(e)
    prijs = '<span class="eventkaart__prijs"> · %s</span>' % esc(prijs) if prijs else ""
    return ('<a class="eventkaart%s" href="%sevents/%s/" data-van="%s" data-tot="%s"%s%s><span class="eventkaart__datum"><b>%d</b>%s</span>%s'
            '<span class="eventkaart__tekst">%s<strong>%s</strong><span class="eventkaart__wanneer">%s%s</span>%s</span></a>'
            % (" eventkaart--uitgelicht" if e["uitgelicht"] else "", root, e["slug"], e["start"][:10], e["eind"][:10],
               ' data-plaats="%s"' % esc(e["_plaats"]) if e.get("_plaats") else "", filterdata(e), s.day, MAANDEN[s.month - 1][:3],
               img, label, esc(e["titel"]), esc(kort_wanneer(e, vandaag)), prijs, plaats))


def filterdata(e):
    """data-attributen voor het filter op soort, gratis en kinderen (assets/js/agendafilter.js)."""
    return ' data-soort="%s"%s%s' % (esc(e.get("soort") or "Overig"),
                                     ' data-gratis="1"' if e.get("toegang") in ("gratis", "vrije gift") else "",
                                     ' data-kinderen="1"' if "kinderen" in e.get("kenmerken", []) else "")


def uitgelichtkaart(e, vandaag, root):
    """Grote groene kaart voor evenementen van klanten, bovenaan de agenda en op de homepage."""
    img = kaartfoto(e, root, "uitgelicht__heel") or '<span class="uitgelicht__geenfoto">%s</span>' % esc(e["locatie"] or "NijmegenOnline")
    plaats = '<span class="uitgelicht__plaats">%s</span>' % esc(plek_tekst(e)) if e["locatie"] else ""
    return ('<a class="uitgelicht" href="%sevents/%s/"%s%s>%s<span class="uitgelicht__tekst"><span class="uitgelicht__wanneer">%s</span>'
            '<strong>%s</strong>%s</span></a>' % (root, e["slug"], ' data-plaats="%s"' % esc(e["_plaats"]) if e.get("_plaats") else "",
                                                  filterdata(e), img, esc(kort_wanneer(e, vandaag)), esc(e["titel"]), plaats))


# Vierde tegel in het uitgelicht-blok op de homepage: daar is plek voor vier, en klanten zijn er maximaal drie
OPROEP = ('<div class="uitgelicht uitgelicht--oproep"><span class="uitgelicht__tekst"><strong>Jouw evenement hier?</strong>'
          '<span>Zet je evenement gratis in de agenda, of laat het uitlichten zodat het hier bovenaan staat.</span>'
          '<a class="knop" href="{root}evenement-aanmelden/">Evenement aanmelden</a>'
          '<a href="{root}adverteren-bij-nijmegenonline/">Uitgelicht staan</a></span></div>')


def uitgelicht_blok(komend, vandaag, root, aantal, kop_="h2", oproep=False):
    keuze = [e for e in komend if e["uitgelicht"]][:aantal]
    if not keuze:
        return []
    extra = ["    " + OPROEP.format(root=root)] if oproep and len(keuze) < 4 else []
    return (['<section class="agenda-uitgelicht">', '  <%s>Uitgelicht</%s>' % (kop_, kop_), '  <div class="uitgelicht-raster">'] +
            ["    " + uitgelichtkaart(e, vandaag, root) for e in keuze] + extra + ["  </div>", "</section>"])


def ld_datum(waarde):
    if "T" not in waarde:
        return waarde
    d = datetime.datetime.fromisoformat(waarde).replace(tzinfo=zoneinfo.ZoneInfo("Europe/Amsterdam"))
    return d.isoformat()


def ics(e, canonical):
    """Agendabestand (.ics) voor "Zet in je agenda" naast de evenementpagina. Zonder tijd een hele dag (of meer dagen)."""
    def tijd(w, eind=False):
        if "T" in w:
            return ";TZID=Europe/Amsterdam:" + w.replace("-", "").replace(":", "")[:13] + "00"
        d = datetime.date.fromisoformat(w[:10]) + datetime.timedelta(days=1 if eind else 0)
        return ";VALUE=DATE:" + d.strftime("%Y%m%d")
    def tekst(t):
        return re.sub(r"([,;\\])", r"\\\1", t).replace("\n", "\\n")
    plek = ", ".join(x for x in (e["locatie"], e["adres"]) if x)
    regels = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//NijmegenOnline//Agenda//NL", "CALSCALE:GREGORIAN", "BEGIN:VEVENT",
              "UID:%s@nijmegenonline.nl" % e["slug"], # vaste DTSTAMP, zodat het bestand niet elke nacht verandert
              "DTSTAMP:%sT000000Z" % (e.get("gepubliceerd") or e["start"])[:10].replace("-", ""),
              "DTSTART" + tijd(e["start"]), "DTEND" + tijd(e["eind"], True),
              "SUMMARY:" + tekst(e["titel"]), "URL:" + canonical, "DESCRIPTION:" + tekst("Meer informatie: " + canonical)]
    if plek:
        regels.append("LOCATION:" + tekst(plek))
    regels += ["END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(regels) + "\r\n"


def delen_html(e, canonical):
    """Knoppen onder de gegevens: in je agenda zetten (.ics) en delen via WhatsApp, Facebook of de deelknop van de telefoon
    (assets/js/delen.js kopieert de link als de browser geen deelmenu heeft)."""
    q = urllib.parse.quote
    tekst = q("%s - %s" % (e["titel"], canonical))
    return ('        <div class="delen">'
            '<a class="delen__knop" href="evenement.ics" download="%s.ics">📅 Zet in je agenda</a>'
            '<a class="delen__knop" href="https://wa.me/?text=%s" target="_blank" rel="noopener">WhatsApp</a>'
            '<a class="delen__knop" href="https://www.facebook.com/sharer/sharer.php?u=%s" target="_blank" rel="noopener">Facebook</a>'
            '<button type="button" class="delen__knop" data-delen="%s" data-titel="%s">Deel of kopieer link</button>'
            '</div>\n        <script src="../../assets/js/delen.js?v=1" defer></script>'
            % (esc(e["slug"]), tekst, q(canonical, safe=""), esc(canonical), esc(e["titel"])))


DUBBELE_TITELS = set()  # evenementtitels die vaker voorkomen; main vult dit


def event_pagina(e, vandaag, komend, aanbieders, vermeldingen):
    root = "../../"
    canonical = "%s/events/%s/" % (SITE, e["slug"])
    afgelopen = dag(e, "eind") < vandaag
    beschrijving = samenvatting("<p>%s, %s.</p>%s" % (wanneer(e), e["locatie"], e["tekst"]) if e["locatie"]
                                else "<p>%s.</p>%s" % (wanneer(e), e["tekst"]))
    ld = {"@context": "https://schema.org", "@type": "Event", "name": e["titel"], "url": canonical,
          "startDate": ld_datum(e["start"]), "endDate": ld_datum(e["eind"]),
          "eventStatus": "https://schema.org/EventScheduled",
          "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
          "description": beschrijving}
    if e["locatie"] or e["adres"]:
        ld["location"] = {"@type": "Place", "name": e["locatie"] or e["adres"],
                          "address": {"@type": "PostalAddress", "streetAddress": e["adres"] or e["locatie"]}}
        if e.get("_plaats"):
            ld["location"]["address"]["addressLocality"] = e["_plaats"]
    bedrijf = e.get("_bedrijf") if e.get("_bedrijf") in vermeldingen else ""
    if bedrijf:
        ld["organizer"] = koppeling.organisatie_ld(bedrijf, vermeldingen[bedrijf])
    if e["afbeelding"]:
        ld["image"] = e["afbeelding"]
    if e.get("toegang") == "gratis":
        ld["isAccessibleForFree"] = True
    elif e.get("toegang") == "betaald" and e.get("prijs"):
        ld["offers"] = {"@type": "Offer", "price": e["prijs"].replace(",", "."), "priceCurrency": "EUR", "url": canonical}
    kruim = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Home", "item": SITE + "/"},
        {"@type": "ListItem", "position": 2, "name": "Agenda", "item": "%s/%s/" % (SITE, OVERZICHT)},
        {"@type": "ListItem", "position": 3, "name": e["titel"], "item": canonical}]}
    extra = "".join('\n  <script type="application/ld+json">%s</script>' % json.dumps(x, ensure_ascii=False) for x in (ld, kruim))
    standaard = None if e["afbeelding"] else nieuws.standaardfoto(e["slug"])
    # Terugkerende evenementen met dezelfde naam: de datum in de <title>, anders hebben ze allemaal dezelfde titel
    titel = "%s (%s)" % (e["titel"], datum_nl(e["start"])) if e["titel"].strip().lower() in DUBBELE_TITELS else e["titel"]
    out = [kop(titel, beschrijving, canonical, root, e["afbeelding"] or (SITE + "/" + standaard if standaard else None), extra)]
    out.append('  <main class="artikel-wrap">\n    <div class="container">\n      <div class="artikel-layout">\n      <article class="artikel evenement">')
    out.append('        <div class="kruimelpad"><a href="%s">Home</a> › <a href="%s/%s/">Agenda</a> › %s</div>'
               % (root, SITE, OVERZICHT, esc(e["titel"])))
    if afgelopen:
        out.append('        <p class="afgelopen">Dit evenement is afgelopen. <a href="%s/%s/">Bekijk wat er binnenkort te doen is</a>.</p>'
                   % (SITE, OVERZICHT))
    soort = e.get("soort") if e.get("soort") not in (None, "", "Overig") else "Evenement"
    out.append('        <p class="gidslabel">%s</p>' % ("Uitgelicht evenement" if e["uitgelicht"] else esc(soort)))
    out.append("        <h1>%s</h1>" % esc(e["titel"]))
    # Schrijver (besluit Frans 30-11-2026): via het formulier ingezonden door de organisator; oudere evenementen
    # (WordPress) noemen alleen de organisator, want we weten niet zeker wie ze instuurde
    wie = (aanbieders.get(e.get("aanbieder")) or {}).get("naam") or e.get("locatie")
    if wie:
        out.append('        <p class="bijgewerkt">%s %s</p>' % ("Ingezonden door" if e.get("aanmelding") else "Organisator:", esc(wie)))
    regels = ['<li><span class="evenement-info__kop">Wanneer</span>%s</li>' % esc(wanneer(e))]
    if e["locatie"] or e["adres"]:
        adres = " ".join(x for x in (e["locatie"], e["adres"]) if x)
        kaart = "https://www.google.com/maps/search/?api=1&query=" + re.sub(r"\s+", "+", adres)
        plek = esc(e["locatie"])
        if e.get("aanbieder") in aanbieders and e["locatie"]:
            plek = '<a href="%s%s/%s/">%s</a>' % (root, AANBIEDERS, e["aanbieder"], plek)
        regels.append('<li><span class="evenement-info__kop">Waar</span>%s%s <a href="%s" target="_blank" rel="noopener">Route</a></li>'
                      % (plek, ("<br>" + esc(e["adres"])) if e["adres"] and e["adres"] != e["locatie"] else "", esc(kaart)))
    toegang = {"gratis": "Gratis", "vrije gift": "Vrije gift"}.get(e.get("toegang"), "")
    if e.get("toegang") == "betaald":
        # "Vanaf" tenzij de organisator één vaste prijs opgeeft (prijs_vast in data/evenementen.json)
        toegang = ("€ %s per persoon" if e.get("prijs_vast") else "Vanaf € %s per persoon") % e["prijs"] if e.get("prijs") else "Betaald"
        if e.get("prijs_tekst"):   # bijv. "€ 12 voor volwassenen, € 5 voor kinderen" (prijs_tekst in data/evenementen.json)
            toegang = e["prijs_tekst"]
    extra = [evenement_indeling.KENMERKEN[k] for k in evenement_indeling.KENMERKEN if k in e.get("kenmerken", [])]
    if toegang or extra:
        regels.append('<li><span class="evenement-info__kop">Toegang</span>%s</li>' % "<br>".join(esc(x) for x in [toegang] + extra if x))
    contact = []
    if e.get("website") and not (e["uitgelicht"] and e.get("link")):
        # Website uit een (gratis) aanmelding: wel een link, maar nofollow
        domein = re.sub(r"^www\.", "", e["website"].split("/")[2]) if "//" in e["website"] else e["website"]
        contact.append('<a href="%s" target="_blank" rel="nofollow noopener">%s</a>' % (esc(e["website"]), esc(domein)))
    if e.get("contactmail"):
        contact.append('<a href="mailto:%s">%s</a>' % (esc(e["contactmail"]), esc(e["contactmail"])))
    nummer = re.sub(r"[^\d+]", "", e.get("telefoon") or "")
    if len(re.sub(r"\D", "", nummer)) >= 6:   # "geen", "-" of "n.v.t." in het formulier is geen telefoonnummer
        contact.append('<a href="tel:%s">%s</a>' % (esc(nummer), esc(e["telefoon"])))
    if contact:
        regels.append('<li><span class="evenement-info__kop">Contact</span>%s</li>' % "<br>".join(contact))
    if e["uitgelicht"] and e.get("link"):
        # Klanten krijgen een link naar hun eigen site (betaald, dus rel="sponsored")
        naam = e["locatie"] or re.sub(r"^www\.", "", e["link"].split("/")[2])
        regels.append('<li><a class="knop" href="%s" target="_blank" rel="sponsored noopener">Bekijk op de website van %s</a></li>'
                      % (esc(e["link"]), esc(naam)))
    out.append('        <ul class="evenement-info%s">%s</ul>' % (" evenement-info--uitgelicht" if e["uitgelicht"] else "", "".join(regels)))
    if not afgelopen:
        out.append(delen_html(e, canonical))
    if e["afbeelding"]:
        foto = lokaal(e["afbeelding"])
        src = root + foto if foto and not "/wp-content/" in e["afbeelding"] else e["afbeelding"]
        bijschrift = "<figcaption>%s</figcaption>" % esc(e["bijschrift"]) if e.get("bijschrift") else ""
        out.append('        <figure><img src="%s" alt="%s">%s</figure>' % (esc(src), esc(e["alt"] or e["titel"]), bijschrift))
    elif standaard:
        out.append(nieuws.archieffoto_html(e["slug"], root))
    out.append('        <div class="partner-slider" data-plaatsing="blog"></div>')
    out.append('        <div class="inhoud-tekst">\n%s\n        </div>' % e["tekst"])
    if e.get("fotos"):
        # De andere foto's uit de mail (tools/aanmeldingen.py), elk met het eigen bijschrift
        out.append(nieuws.extra_fotos_html(e["fotos"], e["titel"], root))
    if bedrijf:
        out.append(koppeling.over_bedrijf(bedrijf, vermeldingen[bedrijf], root))
    van_hen = []
    if e.get("aanbieder") in aanbieders:
        naam = aanbieders[e["aanbieder"]]["naam"]
        van_hen = [x for x in komend if x is not e and x.get("aanbieder") == e["aanbieder"]][:4]
        out.append('        <section class="gids-sectie aanbieder-meer">\n          <h2>Meer evenementen bij %s</h2>' % esc(naam))
        if van_hen:
            out.append('          <div class="eventlijst">')
            out.extend("            " + eventkaart(x, vandaag, root) for x in van_hen)
            out.append('          </div>')
        else:
            out.append('          <p>Er staan nu geen andere evenementen van %s in de agenda.</p>' % esc(naam))
        out.append('          <p class="gids-verder"><a href="%s%s/%s/">Alle evenementen bij %s</a></p>\n        </section>'
                   % (root, AANBIEDERS, e["aanbieder"], esc(naam)))
    meer = [x for x in komend if x is not e and x not in van_hen and dag(x, "start") >= vandaag][:4]
    if meer:
        out.append('        <section class="gids-sectie">\n          <h2>Binnenkort in Nijmegen</h2>\n          <div class="eventlijst">')
        out.extend("            " + eventkaart(x, vandaag, root) for x in meer)
        out.append('          </div>\n          <p class="gids-verder"><a href="%s/%s/">Bekijk de hele agenda</a></p>\n        </section>' % (SITE, OVERZICHT))
    out.append("      </article>\n\n      <!-- zijbalk --><!-- /zijbalk -->\n      </div>\n    </div>\n  </main>")
    out.append(VOET)
    return "\n".join(out)


BESTEMMING_PER_PLAATS = {b["naam"].lower(): b for b in json.load(open(ROOT / "data" / "bestemmingen.json", encoding="utf-8"))
                         if not b["groep"].startswith("Wijk")}


def aanbieder_pagina(slug, naam, komend, eerder, alle, vandaag, bedrijf=None, plaats="", gids=None):
    """Overzicht per aanbieder op het oude EventOn-adres /event-location/<slug>/."""
    root = "../../"
    canonical = "%s/%s/%s/" % (SITE, AANBIEDERS, slug)
    adres = next((x["adres"] for x in reversed(alle) if x["adres"]), "")
    beschrijving = ("Evenementen bij %s%s: concerten, exposities en activiteiten, met datum, tijd en adres."
                    % (naam, " (%s)" % adres if adres else ""))
    kruim = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Home", "item": SITE + "/"},
        {"@type": "ListItem", "position": 2, "name": "Agenda", "item": "%s/%s/" % (SITE, OVERZICHT)},
        {"@type": "ListItem", "position": 3, "name": naam, "item": canonical}]}
    extra = '\n  <script type="application/ld+json">%s</script>' % json.dumps(kruim, ensure_ascii=False)
    if not komend:
        # Zonder komende evenementen is de pagina te dun voor zoekmachines
        extra += '\n  <meta name="robots" content="noindex">'
    foto = next((x["afbeelding"] for x in komend + eerder if x["afbeelding"]), None)
    out = [kop("Evenementen bij %s" % naam, beschrijving, canonical, root, foto, extra)]
    out.append('  <main class="artikel-wrap">\n    <div class="container">')
    out.append('      <div class="kruimelpad"><a href="%s">Home</a> › <a href="%s/%s/">Agenda</a> › %s</div>'
               % (root, SITE, OVERZICHT, esc(naam)))
    klant = next((x for x in reversed(alle) if x["uitgelicht"] and x.get("link")), None)
    out.append('      <header class="rubriek-kop%s">\n        <h1>Evenementen bij %s</h1>'
               % (" rubriek-kop--uitgelicht" if klant else "", esc(naam)))
    if adres:
        out.append('        <p>%s</p>' % esc(adres))
    if bedrijf:
        out.append('        <p><a href="%sbedrijvengids/%s/">Meer over %s in de bedrijvengids</a></p>' % (root, bedrijf[0], esc(bedrijf[1]["bedrijf"])))
    if gids:
        # Eigen gids over deze plek (data/aanbieders.json: "gids" en "gids_tekst"), bijv. Stevenskerk -> /stevenskerk-nijmegen/
        out.append('        <p><a href="%s%s/">%s</a></p>' % (root, gids[0], esc(gids[1])))
    best = BESTEMMING_PER_PLAATS.get((plaats or "").lower())
    if best:
        # Locatie buiten Nijmegen: link naar de stadspagina (bijv. Kloster Graefenthal -> Goch)
        out.append('        <p><a href="%sbestemmingen/%s/">Meer over %s: tips voor een dagje uit</a></p>' % (root, best["slug"], esc(best["naam"])))
    if klant:
        out.append('        <p class="gids-cta"><a class="knop" href="%s" target="_blank" rel="sponsored noopener">Naar de website van %s</a></p>'
                   % (esc(klant["link"]), esc(naam)))
    out.append('      </header>')
    if komend:
        out.append('      <section class="agenda-maand">\n        <h2>Binnenkort</h2>\n        <div class="eventlijst">')
        out.extend("          " + eventkaart(x, vandaag, root) for x in komend)
        out.append("        </div>\n      </section>")
    else:
        out.append('      <p>Er staan op dit moment geen nieuwe evenementen van %s in de agenda. '
                   '<a href="%s/%s/">Bekijk wat er verder te doen is</a>.</p>' % (esc(naam), SITE, OVERZICHT))
    if eerder:
        out.append('      <section class="agenda-maand">\n        <h2>Eerder bij %s</h2>\n        <div class="eventlijst">' % esc(naam))
        out.extend("          " + eventkaart(x, vandaag, root) for x in eerder)
        out.append("        </div>\n      </section>")
    out.append('      <div class="partner-slider" data-plaatsing="blog"></div>')
    out.append("    </div>\n  </main>")
    out.append(VOET)
    return "\n".join(out)


def aanbieder_overzicht(rij, vandaag):
    """/event-location/: alle aanbieders met komende evenementen, klanten eerst."""
    root = "../"
    canonical = "%s/%s/" % (SITE, AANBIEDERS)
    out = [kop("Evenementen per locatie in Nijmegen", "Bekijk per museum, kerk, café of podium welke evenementen er "
               "binnenkort in Nijmegen en omgeving te doen zijn.", canonical, root)]
    out.append('  <main class="artikel-wrap">\n    <div class="container">')
    out.append('      <div class="kruimelpad"><a href="%s">Home</a> › <a href="%s/%s/">Agenda</a> › Per locatie</div>' % (root, SITE, OVERZICHT))
    out.append('      <header class="rubriek-kop">\n        <h1>Evenementen per locatie</h1>\n'
               '        <p>Alle podia, musea en organisatoren met evenementen in de agenda.</p>\n      </header>')
    # Per plaats (Nijmegen eerst, dan op aantal locaties), elke locatie een even grote kaart
    plaatsen = {}
    for r in rij:
        plaatsen.setdefault(r[4] or "Overig", []).append(r)
    volgorde = sorted(plaatsen, key=lambda p: (p != "Nijmegen", -len(plaatsen[p]), p))
    if len(volgorde) > 1:
        out.append('      <nav class="gidsen-filter" aria-label="Plaatsen">%s</nav>' % "".join(
            '<a class="knop-link" href="#%s">%s</a>' % (re.sub(r"[^a-z0-9]+", "-", p.lower()).strip("-"), esc(p)) for p in volgorde))
    for p in volgorde:
        out.append('      <section class="aanbieders-plaats" id="%s">\n        <h2>%s</h2>\n        <ul class="aanbieders">'
                   % (re.sub(r"[^a-z0-9]+", "-", p.lower()).strip("-"), esc(p)))
        for slug, naam, aantal, klant, _ in plaatsen[p]:
            # De plaats staat al in de kop, dus niet nog eens achter de naam
            kort = naam[:-len(p)].rstrip(" ,") if naam.endswith(" " + p) else naam
            out.append('          <li%s><a href="%s/"><strong>%s</strong><span>%d %s</span></a></li>'
                       % (' class="aanbieders__klant"' if klant else "", slug, esc(kort), aantal,
                          "evenement" if aantal == 1 else "evenementen"))
        out.append('        </ul>\n      </section>')
    out.append("    </div>\n  </main>")
    out.append(VOET)
    return re.sub(r"site\.css\?v=\d+", CSS_VERSIE, "\n".join(out))


# De agenda en de locatiepagina gebruiken nieuwe opmaak (filters, locaties per plaats). Met een eigen versie haalt de
# browser site.css opnieuw op, zonder dat alle 10.000 andere pagina's mee hoeven te veranderen.
CSS_VERSIE = "site.css?v=37"


# Filter op datum boven de agenda (assets/js/agendafilter.js). Werkt in de browser met de datum van de bezoeker, dus ook
# als de nachtelijke herbouw een dag achterloopt. Met ?wanneer=weekend (of vandaag, morgen, week) staat een filter meteen aan.
AGENDAFILTER = [
    '      <div class="gidsen-filter agendafilter" id="agendafilter" role="group" aria-label="Filter op datum">',
    '        <button type="button" data-wanneer="" aria-pressed="true">Alles</button>',
    '        <button type="button" data-wanneer="vandaag" aria-pressed="false">Vandaag</button>',
    '        <button type="button" data-wanneer="morgen" aria-pressed="false">Morgen</button>',
    '        <button type="button" data-wanneer="weekend" aria-pressed="false">Dit weekend</button>',
    '        <button type="button" data-wanneer="week" aria-pressed="false"><span class="agenda-lang">Komende </span>7 dagen</button>',
    '      </div>',
]


def overzicht(komend, vandaag):
    root = "../"
    canonical = "%s/%s/" % (SITE, OVERZICHT)
    out = [kop("Agenda Nijmegen: evenementen in Nijmegen en omgeving",
               "Wat is er te doen in Nijmegen? De agenda met concerten, exposities, markten, rondleidingen en "
               "andere evenementen in Nijmegen en de regio, elke dag bijgewerkt.",
               canonical, root, next((e["afbeelding"] for e in komend if e["afbeelding"]), None))]
    out.append('  <main class="artikel-wrap">\n    <div class="container">')
    out.append('      <div class="kruimelpad"><a href="../">Home</a> › Agenda</div>')
    out.append('      <header class="rubriek-kop">\n        <h1>Agenda: evenementen in Nijmegen</h1>\n'
               '        <p>Concerten, exposities, rondleidingen en markten in Nijmegen en de regio, ook net over de grens. '
               'Zoek je iets voor de komende dagen? Bekijk <a href="../dit-weekend/">wat te doen dit weekend</a>. '
               'Organiseer je zelf iets? <a href="%s">Meld je evenement aan</a>.</p>\n      </header>' % AANMELDEN)
    if not komend:
        out.append("      <p>Er staan op dit moment geen evenementen in de agenda.</p>")
    out.extend("      " + r for r in uitgelicht_blok(komend, vandaag, root, 6))
    if komend:
        out.extend("      " + r for r in soorttegels(komend))
        out.append('      <div class="agenda-balk">')
        out += AGENDAFILTER
        out.extend("      " + r for r in meerfilter(komend))
        out.append('      </div>')
        out.append('      <p class="agendafilter__uitkomst" aria-live="polite" hidden><span></span> '
                   '<button type="button" class="agenda-wis">Wis filters</button></p>')
    # Langlopende exposities apart bovenaan, zodat ze niet elke maand opnieuw de lijst openen
    lopend = [e for e in komend if dag(e, "start") < vandaag]
    if lopend:
        out.append('      <section class="agenda-maand">\n        <h2>Nu te zien</h2>\n        <div class="eventlijst">')
        out.extend("          " + eventkaart(e, vandaag, root) for e in lopend)
        out.append("        </div>\n      </section>")
    maand = None
    for e in komend:
        if e in lopend:
            continue
        s = max(dag(e, "start"), vandaag)
        if (s.year, s.month) != maand:
            if maand:
                out.append("        </div>\n      </section>")
            maand = (s.year, s.month)
            out.append('      <section class="agenda-maand">\n        <h2>%s %d</h2>\n        <div class="eventlijst">'
                       % (MAANDEN[s.month - 1].capitalize(), s.year))
        out.append("          " + eventkaart(e, vandaag, root))
    if maand:
        out.append("        </div>\n      </section>")
    out.append('      <p class="gids-cta"><a class="knop" href="%s">Evenement aanmelden</a> <a href="%s%s/">Bekijk evenementen per locatie</a></p>'
               % (AANMELDEN, root, AANBIEDERS))
    if komend:
        out.append('      <script src="%sassets/js/agendafilter.js?v=5" defer></script>' % root)
    out.append('      <div class="partner-slider" data-plaatsing="blog"></div>')
    out.append("    </div>\n  </main>")
    out.append(VOET)
    return re.sub(r"site\.css\?v=\d+", CSS_VERSIE, "\n".join(out))


# Tegels per soort boven de agenda (besluit Frans 3-11-2026, voorstel 4): korte naam en icoon
SOORTTEGELS = {"Muziek": ("Muziek", "🎵"), "Theater en dans": ("Theater", "🎭"), "Film": ("Film", "🎬"),
               "Expositie": ("Exposities", "🖼️"), "Lezing en rondleiding": ("Lezingen", "🎤"),
               "Workshop en cursus": ("Workshops", "🧩"), "Markt": ("Markten", "🛍️"), "Feest en festival": ("Feesten", "🎉"),
               "Sport en beweging": ("Sport", "🏃"), "Eten en drinken": ("Eten en drinken", "🍽️"), "Spel en quiz": ("Spel en quiz", "🎲")}


def soorttegels(komend):
    """Tegels om op soort te filteren (assets/js/agendafilter.js). Nog een keer klikken zet het filter uit.
    Zonder JavaScript blijven ze verborgen en staat de hele agenda er gewoon."""
    tel = {}
    for e in komend:
        tel[e.get("soort") or "Overig"] = tel.get(e.get("soort") or "Overig", 0) + 1
    lijst = [x for x in evenement_indeling.SOORTEN if tel.get(x) and x in SOORTTEGELS]
    if len(lijst) < 2:
        return []
    return (['<div class="agenda-tegels" role="group" aria-label="Wat wil je doen?" hidden>'] +
            ['  <button type="button" data-soort="%s" aria-pressed="false"><span aria-hidden="true">%s</span>%s <small>%d</small></button>'
             % (esc(x), SOORTTEGELS[x][1], esc(SOORTTEGELS[x][0]), tel[x]) for x in lijst] + ["</div>"])


def meerfilter(komend):
    """Na de datumknoppen, op dezelfde regel (assets/js/agendafilter.js): keuzelijst voor plaats en aan/uit-knoppen
    Gratis (ook vrije gift) en Kinderen. Indeling: tools/evenement_indeling.py."""
    plaatsen = {}
    for e in komend:
        plaatsen[e["_plaats"]] = plaatsen.get(e["_plaats"], 0) + 1
    regels = ['<div class="agenda-meer" role="group" aria-label="Plaats, gratis en kinderen" hidden>']
    if len(plaatsen) > 1:
        volgorde = sorted(plaatsen, key=lambda p: (p != "Nijmegen", -plaatsen[p], p))
        regels.append('  <label class="agenda-keuze"><span class="sr-only">Plaats</span><select data-filter="plaats">'
                      '<option value="">Alle plaatsen</option>%s</select></label>'
                      % "".join('<option value="%s">%s (%d)</option>' % (esc(p), esc(p), plaatsen[p]) for p in volgorde))
    if any(e.get("toegang") in ("gratis", "vrije gift") for e in komend):
        regels.append('  <button type="button" class="agenda-schakel" data-extra="gratis" aria-pressed="false">Gratis</button>')
    if any("kinderen" in e.get("kenmerken", []) for e in komend):
        regels.append('  <button type="button" class="agenda-schakel" data-extra="kinderen" aria-pressed="false">Kinderen</button>')
    regels.append("</div>")
    return regels


def plaats_blok(plaats, komend, vandaag):
    """De agenda op de plaatspagina /bestemmingen/<slug>/ (root ../../)."""
    eigen = [e for e in komend if e["_plaats"] == plaats]
    if not eigen:
        return ""
    regels = ['        <section class="gids-sectie" id="agenda">', '          <h2>Agenda in %s</h2>' % esc(plaats),
              '          <div class="eventlijst">']
    regels += ["            " + eventkaart(e, vandaag, "../../") for e in eigen[:6]]
    regels.append("          </div>")
    if len(eigen) > 6:
        regels.append('          <p class="gids-verder"><a href="../../%s/?plaats=%s">Alle %d evenementen in %s</a></p>'
                      % (OVERZICHT, esc(plaats.replace(" ", "+")), len(eigen), esc(plaats)))
    else:
        regels.append('          <p class="gids-verder"><a href="../../%s/">Bekijk de hele agenda</a></p>' % OVERZICHT)
    regels.append("        </section>")
    return "\n".join(regels)


def plaatspaginas_bijwerken(komend, vandaag):
    """Zet de agenda op elke plaatspagina die bij een plaats hoort. Ontbreekt de markering (oudere pagina), dan komt hij
    vóór "Andere bestemmingen"."""
    bijgewerkt = 0
    for plaats, (slug, _) in koppeling.PLAATSEN.items():
        pad = ROOT / "bestemmingen" / (slug or "-") / "index.html"
        if not slug or not pad.exists():
            continue
        tekst = pad.read_text(encoding="utf-8")
        if "<!-- agenda-plaats -->" not in tekst:
            anker = '        <section class="gids-sectie"><h2>Andere bestemmingen</h2>'
            if anker not in tekst:
                print("Geen plek voor de agenda op %s" % pad.relative_to(ROOT))
                continue
            tekst = tekst.replace(anker, "        <!-- agenda-plaats -->\n        <!-- /agenda-plaats -->\n" + anker, 1)
            pad.write_text(tekst, encoding="utf-8")
        vervang_blok(pad, "agenda-plaats", plaats_blok(plaats, komend, vandaag))
        bijgewerkt += 1
    return bijgewerkt


def doorverwijzing(map_, doel_pad, titel, url, zin="Dit evenement is afgelopen. Bekijk de"):
    map_.mkdir(parents=True, exist_ok=True)
    tekst = DOORVERWIJZING % {"titel": esc(titel), "url": url, "pad": doel_pad}
    tekst = tekst.replace("Dit artikel is samengevoegd met", zin)
    (map_ / "index.html").write_text(tekst, encoding="utf-8")


def vervang_blok(pad, naam, inhoud):
    tekst = pad.read_text(encoding="utf-8")
    nieuw, n = re.subn(r"([ \t]*)<!-- %s -->.*?<!-- /%s -->" % (naam, naam),
                       lambda m: "%s<!-- %s -->\n%s\n%s<!-- /%s -->" % (m.group(1), naam, inhoud, m.group(1), naam), tekst, flags=re.S)
    if not n:
        raise SystemExit("Markering <!-- %s --> ontbreekt in %s" % (naam, pad))
    pad.write_text(nieuw, encoding="utf-8")


def main(vandaag):
    evenementen = json.load(open(ROOT / "data" / "evenementen.json", encoding="utf-8"))
    # Nieuwe evenementen zonder soort of toegang (met de hand toegevoegd, uit een mail) automatisch indelen
    if sum(evenement_indeling.aanvullen(e) for e in evenementen):
        (ROOT / "data" / "evenementen.json").write_text(json.dumps(evenementen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    aanbieders = json.load(open(ROOT / "data" / "aanbieders.json", encoding="utf-8"))
    vermeldingen = koppeling.laad_vermeldingen()
    verrijk(evenementen, aanbieders)
    verwijderd = [r for r in (ROOT / "data" / "evenementen-verwijderd.txt").read_text(encoding="utf-8").split() if r]
    doel = json.load(open(ROOT / "data" / "evenementen-doorverwijzingen.json", encoding="utf-8"))
    grens = vandaag - datetime.timedelta(days=BEWAAR_DAGEN)
    komend = sorted((e for e in evenementen if dag(e, "eind") >= vandaag),
                    key=lambda e: (max(dag(e, "start"), vandaag), not e["uitgelicht"], e["start"], e["slug"]))
    pagina = [e for e in evenementen if dag(e, "eind") >= grens or e.get("terugkerend")]
    # Vervangfoto per aanbieder: de nieuwste foto die niet al bij een komend evenement staat
    # (zelfde foto in een andere maat of met -1, -2 erachter telt als dezelfde)
    def basis(foto):
        return re.sub(r"(-\d)*(-\d+x\d+)?\.webp$", "", foto or "")
    in_gebruik = {basis(lokaal(e["afbeelding"])) for e in komend}
    for e in sorted(evenementen, key=lambda e: e["start"], reverse=True):
        foto = lokaal(e["afbeelding"])
        if foto and e["aanbieder"] and basis(foto) not in in_gebruik:
            VERVANGFOTO.setdefault(e["aanbieder"], foto)
    weg = [e["slug"] for e in evenementen if e not in pagina] + verwijderd

    events = ROOT / "events"
    if events.exists():
        shutil.rmtree(events)
    agenda_url = "%s/%s/" % (SITE, OVERZICHT)
    tel = {}
    for e in pagina:
        tel[e["titel"].strip().lower()] = tel.get(e["titel"].strip().lower(), 0) + 1
    DUBBELE_TITELS.clear()
    DUBBELE_TITELS.update(t for t, n in tel.items() if n > 1)
    for e in pagina:
        d = events / e["slug"]
        d.mkdir(parents=True)
        (d / "index.html").write_text(event_pagina(e, vandaag, komend, aanbieders, vermeldingen), encoding="utf-8")
        (d / "evenement.ics").write_text(ics(e, "%s/events/%s/" % (SITE, e["slug"])), encoding="utf-8", newline="")
    for slug in weg:
        if slug in doel:
            pad = doel[slug].strip("/")
            titel = re.search(r"<h1>(.*?)</h1>", (ROOT / pad / "index.html").read_text(encoding="utf-8")).group(1)
            doorverwijzing(events / slug, "../../%s/" % pad, html.unescape(titel), "%s/%s/" % (SITE, pad))
        else:
            doorverwijzing(events / slug, "../../%s/" % OVERZICHT, "Agenda Nijmegen", agenda_url)

    # Per aanbieder een overzicht; aanbieders zonder evenementpagina's meer verwijzen naar de agenda
    locaties = ROOT / AANBIEDERS
    if locaties.exists():
        shutil.rmtree(locaties)
    rij, weg_aanbieder = [], []
    for slug, info in aanbieders.items():
        alle = [e for e in evenementen if e.get("aanbieder") == slug]
        k = [e for e in komend if e.get("aanbieder") == slug]
        eerder = sorted((e for e in pagina if e.get("aanbieder") == slug and e not in komend), key=lambda e: e["start"], reverse=True)
        if not k and not eerder:
            weg_aanbieder.append(slug)
            doorverwijzing(locaties / slug, "../../%s/" % OVERZICHT, "Agenda Nijmegen", agenda_url)
            continue
        (locaties / slug).mkdir(parents=True)
        (locaties / slug / "index.html").write_text(aanbieder_pagina(
            slug, info["naam"], k, eerder, alle, vandaag,
            (info["bedrijf"], vermeldingen[info["bedrijf"]]) if info.get("bedrijf") in vermeldingen else None,
            info.get("plaats", ""),
            (info["gids"], info.get("gids_tekst") or "Meer over %s" % info["naam"]) if info.get("gids") else None), encoding="utf-8")
        if k:
            rij.append((slug, info["naam"], len(k), any(e["uitgelicht"] for e in alle), k[0].get("_plaats") or info.get("plaats", "")))
    # Samengevoegde aanbieders (data/aanbieders-samengevoegd.json, tools/koppelen.py) verwijzen naar de nieuwe
    samen = {o: n for o, n in koppeling.samengevoegd().items() if o not in aanbieders and n in aanbieders}
    for oud, nieuw in samen.items():
        naar = "%s/%s/" % (AANBIEDERS, nieuw) if nieuw not in weg_aanbieder else OVERZICHT + "/"
        doorverwijzing(locaties / oud, "../../%s" % naar, aanbieders[nieuw]["naam"], "%s/%s" % (SITE, naar),
                      "Deze locatie heet nu")
    rij.sort(key=lambda r: (not r[3], -r[2], r[1].lower()))
    (locaties / "index.html").write_text(aanbieder_overzicht(rij, vandaag), encoding="utf-8")

    (ROOT / OVERZICHT).mkdir(exist_ok=True)
    (ROOT / OVERZICHT / "index.html").write_text(overzicht(komend, vandaag), encoding="utf-8")
    doorverwijzing(ROOT / "agenda", "../%s/" % OVERZICHT, "Agenda Nijmegen", agenda_url)

    # Lopende exposities achteraan, anders staan ze elke dag bovenaan
    eerst = [e for e in komend if dag(e, "start") >= vandaag] + [e for e in komend if dag(e, "start") < vandaag]
    # Homepage: eerst drie uitgelichte evenementen van klanten, daarna de eerstvolgende andere
    boven = [e for e in eerst if e["uitgelicht"]][:3]
    home = ["        " + r for r in uitgelicht_blok(eerst, vandaag, "./", 3, "h3", oproep=True)]
    home += ['        <div class="eventlijst">'] + ["          " + eventkaart(e, vandaag, "./") for e in [x for x in eerst if x not in boven][:6]]
    home += ["        </div>", '        <p class="gids-verder"><a href="%s">Bekijk de hele agenda</a> · <a href="%s/dit-weekend/">Wat te doen dit weekend</a></p>'
             % (agenda_url, SITE)]
    vervang_blok(ROOT / "index.html", "agenda", "\n".join(home))
    zij = ['      <li><span class="zijbalk__datum">%s</span><a href="%s/events/%s/">%s</a></li>'
           % (esc(kort_wanneer(e, vandaag)), SITE, e["slug"], esc(e["titel"])) for e in eerst[:3]]
    vervang_blok(ROOT / "partials" / "zijbalk.html", "binnenkort", "\n".join(zij))
    plaatsen = plaatspaginas_bijwerken(komend, vandaag)

    # 301's voor Cloudflare; het blok "# agenda" wordt elke keer opnieuw geschreven
    redirects = ROOT / "_redirects"
    oud = redirects.read_text(encoding="utf-8").split("# agenda")[0].rstrip("\n") if redirects.exists() else ""
    regels = ["# agenda (tools/agenda.py)", "/agenda/ /%s/ 301" % OVERZICHT]
    regels += ["/events/%s/ /%s/ 301" % (slug, doel.get(slug, "/%s/" % OVERZICHT).strip("/")) for slug in sorted(weg)]
    regels += ["/%s/%s/ /%s/ 301" % (AANBIEDERS, slug, OVERZICHT) for slug in sorted(weg_aanbieder)]
    regels += ["/%s/%s/ /%s/ 301" % (AANBIEDERS, oud, (OVERZICHT if nieuw in weg_aanbieder else "%s/%s" % (AANBIEDERS, nieuw)))
               for oud, nieuw in sorted(samen.items())]
    redirects.write_text((oud + "\n" if oud else "") + "\n".join(regels) + "\n", encoding="utf-8")

    print("Agenda %s: %d komend, %d evenementpagina's (waarvan %d afgelopen), %d aanbieders (%d met komende evenementen), %d doorverwijzingen, %d plaatspagina's"
          % (vandaag, len(komend), len(pagina), len(pagina) - len(komend), len(aanbieders) - len(weg_aanbieder), len(rij),
             len(weg) + len(weg_aanbieder), plaatsen))


if __name__ == "__main__":
    datum = sys.argv[sys.argv.index("--datum") + 1] if "--datum" in sys.argv else None
    main(datetime.date.fromisoformat(datum) if datum else datetime.date.today())
