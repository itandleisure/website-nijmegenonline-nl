"""Bouwt de nieuwspagina's uit data/nieuws.json.

- /nieuwsoverzicht/<slug>/   een pagina per bericht (zelfde URL als op WordPress)
- /nieuwsberichten/          overzicht, nieuwste eerst (/nieuwsoverzicht/ verwijst hierheen)
- homepage                   de drie nieuwste berichten tussen <!-- nieuws --> en <!-- /nieuws -->
- oud nieuws (vóór 2025)  noindex, follow en dus niet in sitemap.xml, behalve de berichten in
                             data/nieuws-archief-indexeren.json (die trekken nog bezoekers uit Google of staan in de top 10)
- verwijderde berichten      (data/nieuws-verwijderd.json) een doorverwijzing naar het bedrijf in de gids of naar het
                             overzicht, ook als 301 in _redirects (blok "# nieuws")

Een bericht hoort bij een bedrijf uit de gids als het in "bedrijven" staat, of (bij berichten die via de mail binnenkomen)
als de tekst naar de website van het bedrijf linkt. tools/bedrijvengids.py zet die berichten op de bedrijfspagina
("In het nieuws"), deze pagina's linken terug naar het bedrijf.

data/nieuws.json komt uit tools/import_nieuws.py (de berichten van WordPress) en groeit met de berichten die de
redactie via nieuws@nijmegenonline.nl en de Google Sheet goedkeurt (tools/aanmeldingen.py). Daarna nog
python tools/build.py voor header, footer, zijbalk en de webp-afbeeldingen.

Gebruik: python tools/nieuws.py
"""
import datetime
import json
import pathlib
import re
import sys
import urllib.parse

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from import_wordpress import (DOORVERWIJZING, ROOT, SITE, VOET, datum_nl, esc, goede_alt, kop,  # noqa: E402
                              samenvatting)
import koppeling  # noqa: E402

OVERZICHT = "nieuwsberichten"
DATA = ROOT / "data" / "nieuws.json"
ARCHIEF = ROOT / "data" / "nieuws-archief.json"  # nieuwsnijmegen.nl, 2006-2024 (tools/import_nieuwsnijmegen.py)
VERWIJDERD = ROOT / "data" / "nieuws-verwijderd.json"
# Het oude nieuwsarchief (2006-2024, vooral nieuwsnijmegen.nl) blijft online maar gaat uit Google (akkoord Frans 30-11-2026):
# duizenden korte, verouderde berichten trekken bijna geen bezoekers en drukken de beoordeling van de hele site.
ARCHIEF_TOT = "2025"
INDEXEREN = ROOT / "data" / "nieuws-archief-indexeren.json"  # uitzonderingen: blijven in Google
NOINDEX = '\n  <meta name="robots" content="noindex, follow">'

VERMELDINGEN = ROOT / "data" / "bedrijvengids-vermeldingen.json"
RECENT = 365  # dagen; ouder nieuws staat in het overzicht onder "Archief"
# Websites van platforms: een link daarheen zegt niets over welk bedrijf het bericht gaat
PLATFORMS = {"facebook.com", "instagram.com", "linkedin.com", "youtube.com", "twitter.com", "x.com", "tiktok.com", "linktr.ee",
             "google.com", "sites.google.com", "maps.google.com", "goo.gl", "nijmegenonline.nl", "nijmegen.nl", "eventbrite.nl",
             "eventbrite.com", "ticketmaster.nl", "wa.me", "bit.ly"}


def laad():
    return json.load(open(DATA, encoding="utf-8"))


def laad_archief():
    """De berichten van nieuwsnijmegen.nl. Alleen voor de pagina's: aanmeldingen en nieuwsbrief gebruiken laad()."""
    return json.load(open(ARCHIEF, encoding="utf-8")) if ARCHIEF.exists() else []


def laad_indexeren():
    return json.load(open(INDEXEREN, encoding="utf-8")) if INDEXEREN.exists() else {}


def in_google(b, indexeren):
    """Recent nieuws en de uitzonderingen uit data/nieuws-archief-indexeren.json; de rest van het archief krijgt noindex."""
    return b["datum"][:4] >= ARCHIEF_TOT or b["slug"] in indexeren


def bewaar(berichten):
    berichten.sort(key=lambda b: (b["datum"], b["slug"]), reverse=True)
    DATA.write_text(json.dumps(berichten, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def laad_verwijderd():
    return json.load(open(VERWIJDERD, encoding="utf-8")) if VERWIJDERD.exists() else {}


def domein(url):
    d = urllib.parse.urlparse(url if "//" in url else "https://" + url).netloc.lower().split(":")[0]
    return d[4:] if d.startswith("www.") else d


def koppelingen(berichten, bedrijven):
    """{bedrijf-slug: [berichten, nieuwste eerst]}. bedrijven: (slug, website) van alle bedrijven in de gids."""
    per_domein = {}
    for slug_, site in bedrijven:
        d = domein(site) if site else ""
        if d and d not in PLATFORMS:
            per_domein.setdefault(d, set()).add(slug_)
    bekend = {s for s, _ in bedrijven}
    uit = {}
    for b in sorted(berichten, key=lambda b: (b["datum"], b["slug"]), reverse=True):
        slugs = [s for s in b.get("bedrijven", []) if s in bekend]
        if b.get("aanmelding"):
            for href in re.findall(r'href="(https?://[^"]+)"', b["tekst"]):
                slugs += sorted(per_domein.get(domein(href), ()))
        for s in dict.fromkeys(slugs):
            uit.setdefault(s, []).append(b)
    return uit


def foto_src(b, root):
    """Een eigen foto (www.nijmegenonline.nl/assets/...) relatief, zodat hij ook op de testsite werkt.
    Foto's van wp-content zet tools/build.py om naar de webp in assets/uploads/."""
    if b["foto"].startswith(SITE + "/assets/"):
        return root + b["foto"][len(SITE) + 1:]
    return b["foto"]


STANDAARDFOTOS = ROOT / "assets" / "img" / "standaard"


def standaardfoto(sleutel):
    """Een foto van Nijmegen voor berichten en evenementen zonder eigen foto (wens Frans 27-10-2026).

    De foto's staan in assets/img/standaard/; daar kan er zo een bij. Elke slug krijgt vast dezelfde
    foto, zodat de kaarten afwisselen maar niet bij elke bouw verspringen. Geeft "assets/img/standaard/x.webp"."""
    fotos = sorted(f for f in STANDAARDFOTOS.glob("*.webp")) if STANDAARDFOTOS.is_dir() else []
    if not fotos:
        return None
    keuze = fotos[sum(ord(c) for c in sleutel) % len(fotos)]
    return "assets/img/standaard/" + keuze.name


def archieffoto_html(sleutel, root):
    """<figure> met een standaardfoto en een eerlijk bijschrift, voor de pagina zelf."""
    foto = standaardfoto(sleutel)
    if not foto:
        return ""
    return ('        <figure class="archieffoto"><img src="%s%s" alt="Nijmegen"><figcaption>Archieffoto NijmegenOnline</figcaption></figure>'
            % (root, foto))


def extra_fotos_html(fotos, titel, root, inspringen="        "):
    """De andere foto's bij een bericht of evenement, elk met het eigen bijschrift, onder de tekst."""
    if not fotos:
        return ""
    figuren = []
    for n, f in enumerate(fotos, 2):
        bijschrift = "<figcaption>%s</figcaption>" % esc(f["bijschrift"]) if f.get("bijschrift") else ""
        figuren.append('%s<figure><img src="%s" alt="%s, foto %d" loading="lazy">%s</figure>'
                       % (inspringen, esc(foto_src({"foto": f["foto"]}, root)), esc(titel), n, bijschrift))
    return "\n".join(figuren)


def zonder_dubbele_foto(b):
    """De uitgelichte foto staat vaak ook als eerste afbeelding in de tekst."""
    if not b["foto"]:
        return b["tekst"]
    basis = re.sub(r"\.\w+$", "", b["foto"].rsplit("/", 1)[-1])
    m = re.search(r'(<p>\s*)?<img[^>]+src="[^"]*/%s(?:-\d+x\d+)?\.\w+"[^>]*/?>(\s*</p>)?' % re.escape(basis), b["tekst"])
    return b["tekst"][:m.start()] + b["tekst"][m.end():] if m else b["tekst"]


def nieuwskaart(b, root):
    src = foto_src(b, root) if b["foto"] else root + (standaardfoto(b["slug"]) or "")
    img = '<img src="%s" alt="" loading="lazy">' % esc(src) if src != root else ""
    return ('<article class="kaart"><a href="%snieuwsoverzicht/%s/">%s<div class="kaart__tekst"><div class="label">%s</div>'
            "<h3>%s</h3></div></a></article>" % (root, b["slug"], img, esc(datum_nl(b["datum"])), esc(b["titel"])))


def contact_html(c):
    """Contactgegevens voor bezoekers bij een ingestuurd bericht (zie contact_bezoekers in tools/aanmeldingen.py)."""
    regels = []
    if c.get("site"):
        tekst = re.sub(r"^https?://(www\.)?", "", c["site"]).rstrip("/")
        regels.append('<li><span>Website</span><a href="%s" rel="noopener" target="_blank">%s</a></li>' % (esc(c["site"]), esc(tekst)))
    if c.get("email"):
        regels.append('<li><span>E-mail</span><a href="mailto:%s">%s</a></li>' % (esc(c["email"]), esc(c["email"])))
    if c.get("telefoon"):
        nummer = re.sub(r"[^\d+]", "", c["telefoon"])
        regels.append('<li><span>Telefoon</span><a href="tel:%s">%s</a></li>' % (esc(nummer), esc(c["telefoon"])))
    return ('        <h2>Meer informatie</h2>\n        <ul class="contactgegevens">\n%s\n        </ul>'
            % "\n".join("          " + r for r in regels))


def beschrijvingen(berichten):
    """Metabeschrijving per bericht: "beschrijving" uit de data, anders het begin van de tekst. Is die leeg (alleen een
    video) of hetzelfde als bij een ander bericht (dezelfde persbericht-inleiding, de voettekst van RN7), dan een
    beschrijving uit de titel en de datum. Zo krijgt geen enkele pagina dezelfde metabeschrijving als een andere
    (Ubersuggest-audit, 6-11-2026). Echte dubbele berichten horen in data/nieuws-verwijderd.json, met een
    doorverwijzing naar het bericht dat blijft."""
    uit = {b["slug"]: b["beschrijving"] or samenvatting(zonder_dubbele_foto(b)) for b in berichten}
    aantal = {}
    for t in uit.values():
        aantal[t] = aantal.get(t, 0) + 1
    for b in berichten:
        if not uit[b["slug"]] or aantal[uit[b["slug"]]] > 1:
            titel = b["titel"].strip().rstrip(".:!?")
            uit[b["slug"]] = samenvatting("<p>%s. Nieuws uit Nijmegen en omgeving van %s.</p>" % (esc(titel), datum_nl(b["datum"])))
    return uit


def schrijver(b, root):
    """Wie het bericht schreef (besluit Frans 30-11-2026): een aanmelding via het formulier is ingezonden, de rest is
    van de redactie (ook het archief van nieuwsnijmegen.nl)."""
    if b.get("aanmelding"):
        site = (b.get("contact") or {}).get("site") if isinstance(b.get("contact"), dict) else None
        if site and "//" in site:
            domein = re.sub(r"^www\.", "", site.split("/")[2])
            return 'Ingezonden door <a href="%s" target="_blank" rel="nofollow noopener">%s</a>' % (esc(site), esc(domein))
        return "Ingezonden bericht"
    return 'Door de <a href="%sover-ons/">redactie van NijmegenOnline</a>' % root


def bericht_pagina(b, nieuwer, ouder, bedrijven=(), vermeldingen=None, beschrijving=None, indexeren=True):
    """bedrijven: (sleutel, naam) uit de gids waar het bericht over gaat; die krijgen een kaartje "Over <bedrijf>"."""
    root = "../../"
    canonical = "%s/nieuwsoverzicht/%s/" % (SITE, b["slug"])
    tekst = zonder_dubbele_foto(b)
    beschrijving = beschrijving or b["beschrijving"] or samenvatting(tekst)
    ld = [{"@context": "https://schema.org", "@type": "NewsArticle", "headline": b["titel"], "url": canonical,
           "datePublished": b["datum"], "dateModified": b["gewijzigd"], "description": beschrijving,
           **({} if b.get("aanmelding") else {"author": {"@type": "Organization", "name": "Redactie NijmegenOnline",
                                                          "url": SITE + "/over-ons/"}}),
           "publisher": {"@type": "Organization", "name": "NijmegenOnline", "url": SITE + "/"}},
          {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
              {"@type": "ListItem", "position": 1, "name": "Home", "item": SITE + "/"},
              {"@type": "ListItem", "position": 2, "name": "Nieuws", "item": "%s/%s/" % (SITE, OVERZICHT)},
              {"@type": "ListItem", "position": 3, "name": b["titel"], "item": canonical}]}]
    if b["foto"]:
        ld[0]["image"] = b["foto"]
    over = [(s, vermeldingen[s]) for s, _ in bedrijven if vermeldingen and s in vermeldingen]
    if over:
        ld[0]["about"] = [koppeling.organisatie_ld(s, v) for s, v in over]
    extra = ("" if indexeren else NOINDEX) + "".join(
        '\n  <script type="application/ld+json">%s</script>' % json.dumps(x, ensure_ascii=False) for x in ld)
    standaard = None if b["foto"] else standaardfoto(b["slug"])
    out = [kop(b["seo_titel"], beschrijving, canonical, root, b["foto"] or (SITE + "/" + standaard if standaard else None), extra)]
    out.append('  <main class="artikel-wrap">\n    <div class="container">\n      <div class="artikel-layout">\n      <article class="artikel nieuwsbericht">')
    out.append('        <div class="kruimelpad"><a href="%s">Home</a> › <a href="%s/%s/">Nieuws</a> › %s</div>'
               % (root, SITE, OVERZICHT, esc(b["titel"])))
    out.append('        <p class="gidslabel">Nieuws · <time datetime="%s">%s</time></p>' % (b["datum"][:10], datum_nl(b["datum"])))
    out.append("        <h1>%s</h1>" % esc(b["titel"]))
    out.append('        <p class="bijgewerkt">%s</p>' % schrijver(b, root))
    if b["foto"]:
        bijschrift = "<figcaption>%s</figcaption>" % esc(b["bijschrift"]) if b.get("bijschrift") else ""
        out.append('        <figure><img src="%s" alt="%s">%s</figure>'
                   % (esc(foto_src(b, root)), esc(b["titel"] if b.get("aanmelding") else goede_alt("", b["foto"], b["titel"])),
                      bijschrift))
    elif standaard:
        out.append(archieffoto_html(b["slug"], root))
    if b.get("bron"):
        out.append('        <p class="archief-melding">Dit bericht uit ons archief verscheen op %s op NieuwsNijmegen.nl. '
                   'Data, tijden en prijzen kunnen inmiddels anders zijn.</p>' % datum_nl(b["datum"]))
    out.append('        <div class="partner-slider" data-plaatsing="blog"></div>')
    out.append('        <div class="inhoud-tekst">\n%s\n        </div>' % tekst)
    if b.get("fotos"):
        out.append(extra_fotos_html(b["fotos"], b["titel"], root))
    if b.get("contact"):
        out.append(contact_html(b["contact"]))
    if over:
        out.extend(koppeling.over_bedrijf(s, v, root) for s, v in over[:3])
    nav = []
    if ouder:
        nav.append('<a class="vorige" href="../%s/"><span>Vorig bericht</span>%s</a>' % (ouder["slug"], esc(ouder["titel"])))
    if nieuwer:
        nav.append('<a class="volgende" href="../%s/"><span>Volgend bericht</span>%s</a>' % (nieuwer["slug"], esc(nieuwer["titel"])))
    if nav:
        out.append('        <nav class="bericht-nav">%s</nav>' % "".join(nav))
    out.append('        <p class="gids-verder"><a href="%s/%s/">Al het nieuws</a> · <a href="%s/%s/%s/">Nieuws uit %s</a> · '
               '<a href="%s/nijmegen-evenementen-overzicht/">Agenda</a></p>'
               % (SITE, OVERZICHT, SITE, OVERZICHT, b["datum"][:4], b["datum"][:4], SITE))
    out.append("      </article>\n\n      <!-- zijbalk --><!-- /zijbalk -->\n      </div>\n    </div>\n  </main>")
    out.append(VOET)
    return "\n".join(out)


def overzicht(berichten):
    root = "../"
    canonical = "%s/%s/" % (SITE, OVERZICHT)
    out = [kop("Nieuws uit Nijmegen", "Ontdek de laatste nieuwsberichten uit Nijmegen: blijf op de hoogte van lokale actualiteiten, "
               "evenementen, politiek en cultuur in de regio.", canonical, root, next((b["foto"] for b in berichten if b["foto"]), None))]
    out.append('  <main class="artikel-wrap">\n    <div class="container">')
    out.append('      <div class="kruimelpad"><a href="../">Home</a> › Nieuws</div>')
    out.append('      <header class="rubriek-kop">\n        <h1>Nieuws uit Nijmegen</h1>\n'
               '        <p>Nieuws over evenementen, cultuur en wat er speelt in Nijmegen en de regio. '
               'Zoek je iets om te doen? Kijk dan in de <a href="%s/nijmegen-evenementen-overzicht/">agenda</a>.</p>\n      </header>' % SITE)
    grens = (datetime.date.today() - datetime.timedelta(days=RECENT)).isoformat()
    recent = [b for b in berichten if b["datum"][:10] >= grens]
    archief = [b for b in berichten if b["datum"][:10] < grens]
    if recent:
        out.append('      <section class="gids-sectie">\n        <h2>Laatste nieuws</h2>\n        <div class="raster">')
        out.extend("          " + nieuwskaart(b, root) for b in recent)
        out.append("        </div>\n      </section>")
    if archief:
        jaren = sorted({b["datum"][:4] for b in berichten}, reverse=True)
        out.append('      <section class="gids-sectie">\n        <h2>Archief</h2>\n'
                   '        <p>Ouder nieuws per jaar, ook het archief van nieuwsnijmegen.nl (2006 tot 2024).</p>\n'
                   '        <ul class="jarenlijst">')
        out.extend('          <li><a href="%s/">%s</a> <span>%d</span></li>'
                   % (j, j, sum(1 for b in berichten if b["datum"][:4] == j)) for j in jaren)
        out.append("        </ul>\n      </section>")
    out.append('      <div class="partner-slider" data-plaatsing="blog"></div>')
    out.append("    </div>\n  </main>")
    out.append(VOET)
    return "\n".join(out)


def jaarpagina(jaar, berichten, jaren):
    """/nieuwsberichten/<jaar>/: alle berichten van dat jaar, per maand, zodat elk oud bericht een interne link heeft."""
    root = "../../"
    canonical = "%s/%s/%s/" % (SITE, OVERZICHT, jaar)
    out = [kop("Nieuws uit Nijmegen in %s" % jaar, "Alle %d nieuwsberichten uit Nijmegen en omgeving uit %s, van nieuw naar oud."
               % (len(berichten), jaar), canonical, root, next((b["foto"] for b in berichten if b["foto"]), None),
               NOINDEX if jaar < ARCHIEF_TOT else "")]
    out.append('  <main class="artikel-wrap">\n    <div class="container">')
    out.append('      <div class="kruimelpad"><a href="%s">Home</a> › <a href="../">Nieuws</a> › %s</div>' % (root, jaar))
    out.append('      <header class="rubriek-kop">\n        <h1>Nieuws uit Nijmegen in %s</h1>\n'
               '        <p>%d berichten, van nieuw naar oud.</p>\n      </header>' % (jaar, len(berichten)))
    out.append('      <nav class="jarenlijst">%s</nav>' % " ".join(
        "<strong>%s</strong>" % j if j == jaar else '<a href="../%s/">%s</a>' % (j, j) for j in jaren))
    maand = None
    for b in berichten:
        if b["datum"][:7] != maand:
            if maand:
                out.append("        </ul>\n      </section>")
            maand = b["datum"][:7]
            naam = datum_nl(maand + "-01").split(" ", 1)[1]
            out.append('      <section class="gids-sectie">\n        <h2>%s</h2>\n        <ul class="archieflijst">' % naam)
        out.append('          <li><time datetime="%s">%s</time> <a href="%snieuwsoverzicht/%s/">%s</a></li>'
                   % (b["datum"][:10], esc(datum_nl(b["datum"])), root, b["slug"], esc(b["titel"])))
    out.append("        </ul>\n      </section>")
    out.append("    </div>\n  </main>")
    out.append(VOET)
    return "\n".join(out)


def doorverwijzingen(verwijderd, vermeldingen):
    """Pagina's van verwijderde berichten sturen door; in _redirects vóór de blokken van de gids en de agenda
    (die alles vóór hun eigen blok laten staan)."""
    for slug_, w in verwijderd.items():
        m = re.match(r"/bedrijvengids/([^/]+)/$", w["naar"])
        naam = vermeldingen[m.group(1)]["bedrijf"] if m and m.group(1) in vermeldingen else (
            "Nieuws uit Nijmegen" if w["naar"] == "/%s/" % OVERZICHT else "NijmegenOnline")
        pagina = DOORVERWIJZING % {"titel": esc(naam), "url": SITE + w["naar"], "pad": "../.." + w["naar"]}
        map_ = ROOT / "nieuwsoverzicht" / slug_
        map_.mkdir(parents=True, exist_ok=True)
        (map_ / "index.html").write_text(pagina.replace("Dit artikel is samengevoegd met", "Dit bericht staat niet meer online. Ga verder naar"),
                                         encoding="utf-8")
    pad = ROOT / "_redirects"
    tekst = pad.read_text(encoding="utf-8") if pad.exists() else ""
    rest = min([i for i in (tekst.find("# bedrijvengids"), tekst.find("# agenda")) if i >= 0] or [len(tekst)])
    kop_ = tekst[:rest].split("# nieuws")[0].rstrip("\n")
    regels = ["# nieuws (tools/nieuws.py)"] + ["/nieuwsoverzicht/%s/ %s 301" % (s, w["naar"]) for s, w in sorted(verwijderd.items())]
    pad.write_text("\n".join(x for x in (kop_, "\n".join(regels), tekst[rest:].rstrip("\n")) if x) + "\n", encoding="utf-8")


def main():
    verwijderd = laad_verwijderd()
    berichten = sorted((b for b in laad() + laad_archief() if b["slug"] not in verwijderd),
                       key=lambda b: (b["datum"], b["slug"]), reverse=True)
    meta = beschrijvingen(berichten)
    indexeren = laad_indexeren()
    vermeldingen = json.load(open(VERMELDINGEN, encoding="utf-8")) if VERMELDINGEN.exists() else {}
    per_bedrijf = koppelingen(berichten, [(s, v.get("site")) for s, v in vermeldingen.items()])
    bij = {}
    for s, lijst in sorted(per_bedrijf.items()):
        for b in lijst:
            bij.setdefault(b["slug"], []).append((s, vermeldingen[s]["bedrijf"]))
    # Twee berichten met dezelfde titel (vaak uit het oude archief): de datum erbij in de <title>
    tel = {}
    for b in berichten:
        tel[b["seo_titel"].lower()] = tel.get(b["seo_titel"].lower(), 0) + 1
    for n, b in enumerate(berichten):
        if tel[b["seo_titel"].lower()] > 1:
            b = dict(b, seo_titel="%s (%s)" % (b["seo_titel"].removesuffix(" | NijmegenOnline"), datum_nl(b["datum"])))
        d = ROOT / "nieuwsoverzicht" / b["slug"]
        d.mkdir(parents=True, exist_ok=True)
        nieuwer = berichten[n - 1] if n > 0 else None
        ouder = berichten[n + 1] if n + 1 < len(berichten) else None
        (d / "index.html").write_text(bericht_pagina(b, nieuwer, ouder, bij.get(b["slug"], ()), vermeldingen, meta[b["slug"]],
                                                     in_google(b, indexeren)),
                                      encoding="utf-8")
    doorverwijzingen(verwijderd, vermeldingen)
    (ROOT / OVERZICHT).mkdir(exist_ok=True)
    (ROOT / OVERZICHT / "index.html").write_text(overzicht(berichten), encoding="utf-8")
    jaren = sorted({b["datum"][:4] for b in berichten}, reverse=True)
    oud = berichten
    for j in jaren:
        (ROOT / OVERZICHT / j).mkdir(exist_ok=True)
        (ROOT / OVERZICHT / j / "index.html").write_text(jaarpagina(j, [b for b in oud if b["datum"][:4] == j], jaren),
                                                          encoding="utf-8")
    stub = DOORVERWIJZING % {"titel": "Nieuws uit Nijmegen", "url": "%s/%s/" % (SITE, OVERZICHT), "pad": "../%s/" % OVERZICHT}
    (ROOT / "nieuwsoverzicht" / "index.html").write_text(stub.replace("Dit artikel is samengevoegd met", "Bekijk"), encoding="utf-8")

    home = ROOT / "index.html"
    blok = "\n".join(["        <div class=\"raster\">"] + ["          " + nieuwskaart(b, "./") for b in berichten[:3]] +
                     ["        </div>", '        <p class="gids-verder"><a href="%s/%s/">Al het nieuws</a></p>' % (SITE, OVERZICHT)])
    t = home.read_text(encoding="utf-8")
    t, n = re.subn(r"([ \t]*)<!-- nieuws -->.*?<!-- /nieuws -->",
                   lambda m: "%s<!-- nieuws -->\n%s\n%s<!-- /nieuws -->" % (m.group(1), blok, m.group(1)), t, flags=re.S)
    if not n:
        raise SystemExit("Markering <!-- nieuws --> ontbreekt in index.html")
    home.write_text(t, encoding="utf-8")
    print("%d nieuwsberichten (%d uit het archief van nieuwsnijmegen.nl), %s t/m %s, %d doorverwijzingen, %d bij een bedrijf, "
          "%d in Google (%d oude als uitzondering)"
          % (len(berichten), sum(1 for b in berichten if b.get("bron")), berichten[-1]["datum"][:10], berichten[0]["datum"][:10],
             len(verwijderd), len(bij), sum(1 for b in berichten if in_google(b, indexeren)),
             sum(1 for b in berichten if b["datum"][:4] < ARCHIEF_TOT and b["slug"] in indexeren)))


if __name__ == "__main__":
    main()
