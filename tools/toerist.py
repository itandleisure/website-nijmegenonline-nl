"""Engelse en Duitse toeristensite: /en/ en /de/.

Geen vertaling van de hele site, maar per taal een eigen homepagina met een vaste set pagina's voor toeristen
(bezienswaardigheden, de Vierdaagse, winkelen, eten, overnachten, de kerstmarkt, dagtochten ...). De onderwerpen
zijn gekozen op zoekvolume (DataForSEO, november 2026); zie advies/seo/zoekwoorden-toeristen-en-de.md in de projectbestanden.

Bronnen in data/toerist/:
  en.json, de.json      per taal de homepagina en de lijst met pagina's (slug, titel, SEO-titel, omschrijving, foto's,
                        veelgestelde vragen, vertalingen)
  en/<slug>.html        de tekst van een pagina (alleen de inhoud). Interne links schrijf je vanaf de root: href="/en/..."
  de/<slug>.html        of href="/kerstmarkten-in-nijmegen/"; het script maakt ze relatief en meldt links naar pagina's
                        die niet bestaan.

Wat het script maakt:
  /en/, /de/ en /en/<slug>/, /de/<slug>/          de pagina's, met lang, og:locale, Article-, FAQPage- en BreadcrumbList-schema
  partials/header-en.html, header-de.html ...    kop en voet in het Engels en Duits, afgeleid van partials/header.html en
                                                  footer.html (tools/build.py zet ze in de pagina's, net als de Nederlandse)
  data/toerist/hreflang.json                     welke pagina's elkaars vertaling zijn. tools/build.py zet daarmee de
                                                  <link rel="alternate" hreflang> in de <head>, ook op de Nederlandse
                                                  homepagina en de Nederlandse tegenhangers. De taalkeuze in de kop
                                                  springt daardoor naar de vertaling als die er is.

Gebruik: python tools/toerist.py && python tools/build.py
"""
import datetime
import html
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from import_wordpress import SITE, esc  # noqa: E402

DATA = ROOT / "data" / "toerist"
TALEN = ("en", "de")
LOCALE = {"nl": "nl_NL", "en": "en_GB", "de": "de_DE"}

T = {
    "en": {
        "naam": "English", "gepubliceerd": "Published on %s", "bijgewerkt": ", updated on %s",
        "maanden": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
                    "November", "December"], "datum": "%d %s %d",
        "faq": "Frequently asked questions", "meer": "More for your visit", "lees": "Read more",
        "testbalk": "This is a test site. The live page is at", "zijbalk": "Nijmegen for visitors",
        "zijbalk_label": "Sidebar", "nl_titel": "More in Dutch",
        "nl_tekst": "NijmegenOnline is a Dutch city guide. Events, news and the business directory are in Dutch.",
        "nl_links": [("/nijmegen-evenementen-overzicht/", "Events calendar"), ("/bedrijvengids/", "Business directory"), ("/", "NijmegenOnline (Dutch)")],
        "op_pagina": "On this page", "foto": "Photo", "archief": "NijmegenOnline archive",
        "alle": "All pages for visitors",
    },
    "de": {
        "naam": "Deutsch", "gepubliceerd": "Veröffentlicht am %s", "bijgewerkt": ", aktualisiert am %s",
        "maanden": ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
                    "November", "Dezember"], "datum": "%d. %s %d",
        "faq": "Häufige Fragen", "meer": "Mehr für Ihren Besuch", "lees": "Weiterlesen",
        "testbalk": "Dies ist eine Testseite. Die echte Seite steht auf", "zijbalk": "Nimwegen für Besucher",
        "zijbalk_label": "Seitenleiste", "nl_titel": "Mehr auf Niederländisch",
        "nl_tekst": "NijmegenOnline ist ein niederländischer Stadtführer. Veranstaltungen, Nachrichten und das Branchenverzeichnis sind auf Niederländisch.",
        "nl_links": [("/nijmegen-evenementen-overzicht/", "Veranstaltungskalender"), ("/bedrijvengids/", "Branchenverzeichnis"), ("/", "NijmegenOnline (Niederländisch)")],
        "op_pagina": "Auf dieser Seite", "foto": "Foto", "archief": "Archiv NijmegenOnline",
        "alle": "Alle Seiten für Besucher",
    },
}


FOTOS = json.load(open(DATA / "fotos.json", encoding="utf-8"))   # fotobibliotheek: id -> src, maker, licentie, bron
LICENTIE = {"en": {"Publiek domein": "public domain"}, "de": {"Publiek domein": "gemeinfrei"}}


def foto(f, taal):
    """Vult een foto uit de tekst ({"id", "alt", "tekst"}) aan met src en een bijschrift met de bron, zoals bij de Nederlandse artikelen."""
    b = FOTOS[f["id"]]
    t = T[taal]
    if b["maker"] == "archief":
        bron = "%s: %s" % (t["foto"], t["archief"])
    elif b.get("bron"):
        bron = '%s: %s, <a href="%s" rel="noopener" target="_blank">%s</a>, via Wikimedia Commons' % (
            t["foto"], esc(b["maker"]), esc(b["bron"]), LICENTIE[taal].get(b["licentie"], b["licentie"]))
    else:
        bron = "%s: %s" % (t["foto"], esc(b["maker"]))
    return dict(f, src=b["src"], bijschrift=(esc(f["tekst"]) + " " if f.get("tekst") else "") + bron)


def lees(taal):
    d = json.load(open(DATA / ("%s.json" % taal), encoding="utf-8"))
    d["home"]["foto"] = foto(d["home"]["foto"], taal)
    for p in d["paginas"]:
        p["tekst"] = (DATA / taal / ("%s.html" % p["slug"])).read_text(encoding="utf-8").strip()
        p["foto"] = foto(p["foto"], taal)
        p["fotos"] = [foto(f, taal) for f in p.get("fotos", [])]
        if p.get("kaartfoto"):
            p["kaartfoto"] = foto(p["kaartfoto"], taal)
    return d


def datum(iso, taal):
    d = datetime.date.fromisoformat(iso[:10])
    return T[taal]["datum"] % (d.day, T[taal]["maanden"][d.month - 1], d.year)


def maat(src):
    try:
        from PIL import Image
        with Image.open(ROOT / src) as im:
            return im.size
    except Exception:
        return None


ONBEKEND = []


def links(tekst, root, waar):
    """href="/pad/" en src="/pad" relatief maken; links naar pagina's die (nog) niet bestaan melden."""
    def vervang(m):
        pad = m.group(2)
        schoon = pad.split("#")[0].split("?")[0]
        bestand = ROOT / schoon.strip("/") / "index.html" if schoon.endswith("/") else ROOT / schoon.lstrip("/")
        if schoon in ("/",):
            bestand = ROOT / "index.html"
        if not bestand.exists() and not any(schoon == "/%s/%s/" % (t, s) for t, s in GEPLAND):
            ONBEKEND.append((waar, pad))
        return m.group(1) + root + pad.lstrip("/") + '"' if pad != "/" else m.group(1) + root + '"'
    return re.sub(r'((?:href|src)=")(/[^/"][^"]*|/)"', vervang, tekst)


def figuur(f, root, taal, klasse=""):
    w_h = maat(f["src"])
    afm = ' width="%d" height="%d"' % w_h if w_h else ""
    bijschrift = f.get("bijschrift") or "%s: %s" % (T[taal]["foto"], T[taal]["archief"])
    return '<figure%s><img src="%s%s" alt="%s"%s%s><figcaption>%s</figcaption></figure>' % (
        klasse, root, esc(f["src"]), esc(f["alt"]), afm, ' loading="lazy"' if not klasse else ' fetchpriority="high"', bijschrift)


def kop(taal, titel, beschrijving, canonical, root, foto, ld):
    paginatitel = titel if len(titel) > 43 or "NijmegenOnline" in titel else titel + " | NijmegenOnline"
    og = SITE + "/" + foto["src"] if foto else SITE + "/assets/img/logo-nijmegenonline.png"
    scripts = "".join('\n  <script type="application/ld+json">%s</script>' % json.dumps(x, ensure_ascii=False) for x in ld)
    return """<!doctype html>
<html lang="{taal}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="robots" content="noindex, nofollow">
  <title>{paginatitel}</title>
  <meta name="description" content="{beschrijving}">
  <link rel="canonical" href="{canonical}">
  <!-- hreflang --><!-- /hreflang -->
  <meta property="og:locale" content="{locale}">
  <meta property="og:type" content="article">
  <meta property="og:title" content="{titel}">
  <meta property="og:description" content="{beschrijving}">
  <meta property="og:url" content="{canonical}">
  <meta property="og:site_name" content="NijmegenOnline">
  <meta property="og:image" content="{og}">
  <link rel="stylesheet" href="{root}assets/css/site.css?v=37">
  <link rel="icon" href="{root}assets/img/favicon.svg" type="image/svg+xml">
  <link rel="apple-touch-icon" href="{root}assets/img/apple-touch-icon.png">
  <link rel="stylesheet" href="{root}partners/slider.css?v=6">
  <script src="{root}partners/slider.js?v=7" defer></script>{scripts}
</head>
<body>
  <div class="testbalk">{testbalk} <a href="{canonical}">www.nijmegenonline.nl</a>.</div>

  <!-- header-{taal} --><!-- /header-{taal} -->
""".format(taal=taal, paginatitel=esc(paginatitel), beschrijving=esc(beschrijving), canonical=esc(canonical),
           locale=LOCALE[taal], titel=esc(titel), og=esc(og), root=root, scripts=scripts, testbalk=T[taal]["testbalk"])


def voet(taal):
    return "\n  <!-- footer-%s --><!-- /footer-%s -->\n</body>\n</html>\n" % (taal, taal)


def kaart(p, taal, root):
    f = p.get("kaartfoto") or p["foto"]
    img = '<img src="%s%s" alt="" loading="lazy">' % (root, esc(f["src"]))
    return ('          <a class="gidskaart" href="%s%s/%s/">%s<div class="gidskaart__tekst"><h3>%s</h3><p>%s</p>'
            '<span class="gidskaart__meer">%s <span aria-hidden="true">→</span></span></div></a>'
            % (root, taal, p["slug"], img, esc(p["kaarttitel"]), esc(p["kort"]), T[taal]["lees"]))


def faq_html(faq, taal):
    if not faq:
        return ""
    out = ["<h2>%s</h2>" % T[taal]["faq"]]
    for v, a in faq:
        out.append("<h3>%s</h3>\n<p>%s</p>" % (esc(v), a))
    return "\n".join(out)


def faq_ld(faq, taal):
    schoon = lambda x: html.unescape(re.sub(r"<[^>]+>", "", x)).strip()
    return {"@context": "https://schema.org", "@type": "FAQPage", "inLanguage": taal, "mainEntity": [
        {"@type": "Question", "name": v, "acceptedAnswer": {"@type": "Answer", "text": schoon(a)}} for v, a in faq]}


def kruimels_ld(items):
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": n, "item": u} for i, (n, u) in enumerate(items)]}


def zijbalk(d, taal, root, huidig=None):
    t = T[taal]
    lijst = "\n".join('      <li><a href="%s%s/%s/"%s>%s</a></li>' % (root, taal, p["slug"], ' aria-current="page"' if p["slug"] == huidig else "",
                                                                         esc(p["kaarttitel"])) for p in d["paginas"])
    nl = "\n".join('      <li><a href="%s%s">%s</a></li>' % (root, u.lstrip("/"), esc(n)) for u, n in t["nl_links"])
    return """      <aside class="zijbalk" aria-label="{label}" data-pagefind-ignore="all">
  <div class="zijbalk__blok zijbalk__cta">
    <h2 class="zijbalk__titel"><a href="{root}{taal}/">{titel}</a></h2>
    <ul class="zijbalk__aanmeldlijst">
{lijst}
    </ul>
  </div>
  <div class="zijbalk__blok zijbalk__partners">
    <div class="partner-slider" data-plaatsing="zijbalk" data-weergave="verticaal" data-per-keer="2"></div>
  </div>
  <div class="zijbalk__blok">
    <h2 class="zijbalk__titel">{nl_titel}</h2>
    <p>{nl_tekst}</p>
    <ul class="zijbalk__aanmeldlijst">
{nl}
    </ul>
  </div>
      </aside>""".format(label=t["zijbalk_label"], root=root, taal=taal, titel=esc(t["zijbalk"]), lijst=lijst,
                         nl_titel=t["nl_titel"], nl_tekst=t["nl_tekst"], nl=nl)


def pagina(d, p, taal):
    root = "../../"
    t = T[taal]
    canonical = "%s/%s/%s/" % (SITE, taal, p["slug"])
    home = d["home"]
    ld = [{"@context": "https://schema.org", "@type": "Article", "headline": p["titel"], "inLanguage": taal,
           "datePublished": p["datum"], "dateModified": p.get("bijgewerkt", p["datum"]), "mainEntityOfPage": canonical,
           "image": SITE + "/" + p["foto"]["src"], "description": p["omschrijving"],
           "about": {"@type": "City", "name": "Nijmegen", "sameAs": "https://www.wikidata.org/wiki/Q47887"},
           "publisher": {"@type": "Organization", "name": "NijmegenOnline", "url": SITE + "/"}},
          kruimels_ld([("NijmegenOnline", SITE + "/"), (home["kruimel"], "%s/%s/" % (SITE, taal)), (p["kaarttitel"], canonical)])]
    if p.get("faq"):
        ld.append(faq_ld(p["faq"], taal))
    out = [kop(taal, p["seo_titel"], p["omschrijving"], canonical, root, p["foto"], ld)]
    out.append('  <main class="artikel-wrap">\n    <div class="container">\n      <div class="artikel-layout">\n      <article class="artikel">')
    out.append('        <div class="kruimelpad"><a href="%s">NijmegenOnline</a> › <a href="%s%s/">%s</a> › %s</div>'
               % (root, root, taal, esc(home["kruimel"]), esc(p["kaarttitel"])))
    out.append("        <h1>%s</h1>" % esc(p["titel"]))
    bij = t["gepubliceerd"] % datum(p["datum"], taal)
    if p.get("bijgewerkt") and p["bijgewerkt"][:10] != p["datum"][:10]:
        bij += t["bijgewerkt"] % datum(p["bijgewerkt"], taal)
    out.append('        <p class="bijgewerkt">%s</p>' % bij)
    out.append("        " + figuur(p["foto"], root, taal, ' class="artikel__foto"'))
    out.append('        <div class="partner-slider" data-plaatsing="blog"></div>')
    out.append('        <div class="inhoud-tekst">')
    tekst = p["tekst"]
    for i, f in enumerate(p.get("fotos", [])):   # <!-- foto 1 --> in de tekst wordt de tweede foto, enz.
        tekst = tekst.replace("<!-- foto %d -->" % (i + 1), figuur(f, "/", taal))
    tekst = links(tekst + "\n" + faq_html(p.get("faq"), taal), root, "%s/%s" % (taal, p["slug"]))
    out.append("\n".join("        " + r if r else r for r in tekst.split("\n")))
    out.append("        </div>\n      </article>\n")
    out.append(zijbalk(d, taal, root, p["slug"]))
    out.append("      </div>\n")
    verder = [x for s in p.get("verder", []) for x in d["paginas"] if x["slug"] == s]
    verder += [x for x in d["paginas"] if x["slug"] != p["slug"] and x not in verder]
    out.append('      <section class="gerelateerd" aria-labelledby="meer-lezen">\n        <h2 id="meer-lezen">%s</h2>\n        <div class="raster">' % t["meer"])
    for x in verder[:4]:
        f = x.get("kaartfoto") or x["foto"]
        out.append('          <article class="kaart"><a href="%s%s/%s/"><img src="%s%s" alt="" loading="lazy"><div class="kaart__tekst"><h3>%s</h3><p>%s</p></div></a></article>'
                   % (root, taal, x["slug"], root, esc(f["src"]), esc(x["kaarttitel"]), esc(x["kort"])))
    out.append('        </div>\n        <p class="gids-verder"><a href="%s%s/">%s</a></p>\n      </section>' % (root, taal, t["alle"]))
    out.append("    </div>\n  </main>")
    out.append(voet(taal))
    return "\n".join(out)


def homepagina(d, taal):
    root = "../"
    h = d["home"]
    t = T[taal]
    canonical = "%s/%s/" % (SITE, taal)
    ld = [{"@context": "https://schema.org", "@type": "CollectionPage", "name": h["kop"], "inLanguage": taal, "url": canonical,
           "description": h["omschrijving"], "about": {"@type": "City", "name": "Nijmegen", "sameAs": "https://www.wikidata.org/wiki/Q47887"},
           "publisher": {"@type": "Organization", "name": "NijmegenOnline", "url": SITE + "/"},
           "hasPart": [{"@type": "Article", "headline": p["titel"], "url": "%s/%s/%s/" % (SITE, taal, p["slug"])} for p in d["paginas"]]},
          kruimels_ld([("NijmegenOnline", SITE + "/"), (h["kruimel"], canonical)])]
    if h.get("faq"):
        ld.append(faq_ld(h["faq"], taal))
    per_slug = {p["slug"]: p for p in d["paginas"]}
    out = [kop(taal, h["seo_titel"], h["omschrijving"], canonical, root, h["foto"], ld)]
    out.append('  <main class="artikel-wrap">\n    <div class="container">')
    out.append('      <div class="kruimelpad"><a href="%s">NijmegenOnline</a> › %s</div>' % (root, esc(h["kruimel"])))
    out.append('      <header class="rubriek-kop">\n        <h1>%s</h1>\n        <p>%s</p>\n      </header>' % (esc(h["kop"]), esc(h["intro"])))
    out.append("      " + figuur(h["foto"], root, taal, ' class="toerist-hero"'))
    out.append('      <nav class="gidsen-filter" aria-label="%s">' % t["op_pagina"])
    for g in h["groepen"]:
        out.append('        <a class="knop-link" href="#%s">%s</a>' % (g["id"], esc(g["naam"])))
    out.append('        <a class="knop-link" href="#%s">%s</a>' % (h["praktisch"]["id"], esc(h["praktisch"]["naam"])))
    out.append("      </nav>")
    for g in h["groepen"]:
        out.append('      <section class="bezoekers-groep" id="%s">\n        <h2>%s</h2>' % (g["id"], esc(g["naam"])))
        if g.get("intro"):
            out.append("        <p>%s</p>" % esc(g["intro"]))
        out.append('        <div class="gidsen-raster">')
        out += [kaart(per_slug[s], taal, root) for s in g["paginas"]]
        out.append("        </div>\n      </section>")
    pr = h["praktisch"]
    out.append('      <section class="bezoekers-groep inhoud-tekst toerist-praktisch" id="%s">\n        <h2>%s</h2>' % (pr["id"], esc(pr["naam"])))
    out.append("\n".join("        " + r for r in links(pr["html"] + "\n" + faq_html(h.get("faq"), taal), root, taal + "/").split("\n")))
    out.append("      </section>")
    out.append('      <div class="partner-slider" data-plaatsing="blog"></div>')
    out.append("    </div>\n  </main>")
    out.append(voet(taal))
    gebruikt = {s for g in h["groepen"] for s in g["paginas"]}
    for p in d["paginas"]:
        if p["slug"] not in gebruikt:
            print("Let op: %s/%s staat niet op de homepagina" % (taal, p["slug"]))
    return "\n".join(out)


# ---------------------------------------------------------------- kop en voet in het Engels en Duits

MENU = {
    "en": [("en/", "Home", ""), ("en/things-to-do-in-nijmegen/", "Things to do", ""), ("en/four-days-marches-nijmegen/", "Four Days Marches", ""),
           ("en/restaurants-in-nijmegen/", "Eat and drink", ""), ("en/hotels-in-nijmegen/", "Where to stay", ""),
           ("en/getting-to-nijmegen/", "Getting here", "")],
    "de": [("de/", "Start", ""), ("de/nijmegen-sehenswuerdigkeiten/", "Sehenswürdigkeiten", ""), ("de/nijmegen-shopping/", "Shopping", ""),
           ("de/nijmegen-restaurants/", "Essen", ""), ("de/nijmegen-hotels/", "Übernachten", ""), ("de/nijmegen-parken/", "Parken", "")],
}
ONDERBALK = {   # zelfde pictogrammen als de Nederlandse onderbalk: nieuws, winkel, koffer, kalender, zoeken
    "en": [("en/things-to-do-in-nijmegen/", "See and do", 2), ("en/shopping-in-nijmegen/", "Shopping", 1), ("en/hotels-in-nijmegen/", "Stay", 3),
           ("en/four-days-marches-nijmegen/", "Events", 0), ("en/getting-to-nijmegen/", "Travel", None)],
    "de": [("de/nijmegen-sehenswuerdigkeiten/", "Sehen", 2), ("de/nijmegen-shopping/", "Shopping", 1), ("de/nijmegen-hotels/", "Hotels", 3),
           ("de/nijmegen-weihnachtsmarkt/", "Termine", 0), ("de/nijmegen-parken/", "Parken", None)],
}
AUTO = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 16V11l2-5h10l2 5v5M5 16h14M5 16v2.5M19 16v2.5M3.5 11h17"/><circle cx="8" cy="13.5" r="1"/><circle cx="16" cy="13.5" r="1"/></svg>'
TREIN = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="6" y="3.5" width="12" height="13" rx="3"/><path d="M6 11h12M9 20l1.5-3.5M15 20l-1.5-3.5"/><circle cx="9.5" cy="13.8" r=".8"/><circle cx="14.5" cy="13.8" r=".8"/></svg>'

KOP_TEKST = {
    "en": {'aria-label="Hoofdmenu"': 'aria-label="Main menu"', 'aria-label="Zoeken"': 'aria-label="Search"',
           'aria-label="Menu"': 'aria-label="Menu"', '>Kom in contact<': '>Contact<'},
    "de": {'aria-label="Hoofdmenu"': 'aria-label="Hauptmenü"', 'aria-label="Zoeken"': 'aria-label="Suche"',
           'aria-label="Menu"': 'aria-label="Menü"', '>Kom in contact<': '>Kontakt<'},
}
VOET_TEKST = {
    "en": {"merk": "NijmegenOnline is the city guide to Nijmegen, the oldest city in the Netherlands. These pages for visitors are written in English; the rest of the site is in Dutch.",
           "brief": "Newsletter (in Dutch)", "volg": "Follow NijmegenOnline", "ontdek": "Nijmegen for visitors",
           "over": "About NijmegenOnline", "overlinks": [("over-ons/", "About us (in Dutch)"), ("https://www.nijmegenonline.nl/kom-in-contact/", "Contact"),
                                                          ("https://www.nijmegenonline.nl/privacy-policy/", "Privacy"), ("", "NijmegenOnline in Dutch"), ("de/", "Deutsch")],
           "snel": "Quick links"},
    "de": {"merk": "NijmegenOnline ist der Stadtführer für Nimwegen, die älteste Stadt der Niederlande. Diese Seiten für Besucher sind auf Deutsch, der Rest der Website ist auf Niederländisch.",
           "brief": "Newsletter (auf Niederländisch)", "volg": "NijmegenOnline folgen", "ontdek": "Nimwegen für Besucher",
           "over": "Über NijmegenOnline", "overlinks": [("over-ons/", "Über uns (Niederländisch)"), ("https://www.nijmegenonline.nl/kom-in-contact/", "Kontakt"),
                                                         ("https://www.nijmegenonline.nl/privacy-policy/", "Datenschutz"), ("", "NijmegenOnline auf Niederländisch"), ("en/", "English")],
           "snel": "Schnell zu"},
}


def href(u):
    return u if u.startswith("http") else "{{root}}" + u


def partials(data):
    kop_nl = (ROOT / "partials" / "header.html").read_text(encoding="utf-8")
    voet_nl = (ROOT / "partials" / "footer.html").read_text(encoding="utf-8")
    for taal in TALEN:
        # Kop: bovenbalk alleen contact en taal, logo naar de taal-homepagina, eigen hoofdmenu
        k = kop_nl
        k = re.sub(r'\s*<li><a href="https://www\.nijmegenonline\.nl/adverteren-bij-nijmegenonline/">Adverteren</a></li>\n\s*<li><a href="https://www\.nijmegenonline\.nl/vacatures/">Vacatures</a></li>\n(?=\s*<li class="bovenbalk__taal")',
                   "\n", k, count=1)
        k = k.replace('<a class="logo" href="{{root}}"', '<a class="logo" href="{{root}}%s/"' % taal)
        items = ['          <li%s><a href="{{root}}%s"%s>%s</a></li>' % (' class="hoofdmenu__home"' if i == 0 else "", u,
                                                                         '' if i == 0 else ' data-paden="%s"' % u, esc(n))
                 for i, (u, n, _) in enumerate(MENU[taal])]
        k = re.sub(r'(<nav class="hoofdmenu" id="hoofdmenu"[^>]*>\s*<ul>\n).*?(\n\s*</ul>\s*</nav>)', lambda m: m.group(1) + "\n".join(items) + m.group(2), k, count=1, flags=re.S)
        for oud, nieuw in KOP_TEKST[taal].items():
            k = k.replace(oud, nieuw)
        (ROOT / "partials" / ("header-%s.html" % taal)).write_text(k, encoding="utf-8")

        # Voet: eigen tekst en links, onderbalk met de toeristenpagina's
        v = voet_nl
        vt = VOET_TEKST[taal]
        v = re.sub(r"(<div class=\"voet__merk\">.*?<p>).*?(</p>)", lambda m: m.group(1) + esc(vt["merk"]) + m.group(2), v, count=1, flags=re.S)
        v = v.replace(">Aanmelden voor de nieuwsbrief<", ">%s<" % vt["brief"]).replace('aria-label="Volg NijmegenOnline"', 'aria-label="%s"' % vt["volg"])
        ontdek = ['    <nav aria-label="%s">' % esc(vt["ontdek"]), "      <h2>%s</h2>" % esc(vt["ontdek"]), "      <ul>"]
        ontdek += ['        <li><a href="{{root}}%s/%s/">%s</a></li>' % (taal, p["slug"], esc(p["kaarttitel"])) for p in data[taal]["paginas"][:8]]
        ontdek += ["      </ul>", "    </nav>", '    <nav aria-label="%s">' % esc(vt["over"]), "      <h2>%s</h2>" % esc(vt["over"]), "      <ul>"]
        ontdek += ['        <li><a href="%s">%s</a></li>' % (href(u), esc(n)) for u, n in vt["overlinks"]]
        ontdek += ["      </ul>", "    </nav>"]
        v = re.sub(r'\n\s*<nav aria-label="Ontdekken">.*?</nav>\s*<nav aria-label="Voor ondernemers">.*?</nav>\s*<nav aria-label="Over NijmegenOnline">.*?</nav>',
                   lambda m: "\n" + "\n".join(ontdek), v, count=1, flags=re.S)
        svgs = re.findall(r'<nav class="onderbalk".*?</nav>', v, re.S)[0]
        svgs = re.findall(r"(<svg.*?</svg>)", svgs, re.S)
        knoppen = []
        for u, n, i in ONDERBALK[taal]:
            svg = svgs[i] if i is not None else (AUTO if taal == "de" else TREIN)
            knoppen.append('  <a href="{{root}}%s" data-paden="%s">%s%s</a>' % (u, u, svg, esc(n)))
        v = re.sub(r'(<nav class="onderbalk" aria-label=")Snel naar(">\n).*?(\n</nav>)', lambda m: m.group(1) + vt["snel"] + m.group(2) + "\n".join(knoppen) + m.group(3),
                   v, count=1, flags=re.S)
        (ROOT / "partials" / ("footer-%s.html" % taal)).write_text(v, encoding="utf-8")


# ---------------------------------------------------------------- hreflang

def hreflang(data):
    """Groepen pagina's die elkaars vertaling zijn: {pad: {taal: pad}}. x-default is de Nederlandse pagina, anders Engels."""
    groepen = [{"nl": "/", "en": "/en/", "de": "/de/"}]
    gezien = {}
    for taal in TALEN:
        for p in data[taal]["paginas"]:
            g = {taal: "/%s/%s/" % (taal, p["slug"])}
            for t2, pad in p.get("vertalingen", {}).items():
                g[t2] = pad if t2 == "nl" else "/%s/%s/" % (t2, pad)
            sleutel = tuple(sorted(g.items()))
            if len(g) > 1 and sleutel not in gezien:
                gezien[sleutel] = True
                groepen.append(g)
    kaart = {}
    for g in groepen:
        g = dict(g)
        g["x-default"] = g.get("nl") or g.get("en")
        for t2, pad in g.items():
            if t2 != "x-default":
                if pad in kaart and kaart[pad] != g:
                    print("Let op: %s staat in twee vertaalgroepen" % pad)
                kaart[pad] = g
    for pad in kaart:
        if not (ROOT / pad.strip("/") / "index.html").exists() and pad != "/" and not pad.startswith(("/en/", "/de/")):
            print("Let op: vertaling %s bestaat niet" % pad)
    (DATA / "hreflang.json").write_text(json.dumps(kaart, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return kaart


GEPLAND = []


def main():
    data = {t: lees(t) for t in TALEN}
    GEPLAND.extend((t, p["slug"]) for t in TALEN for p in data[t]["paginas"])
    partials(data)
    for taal in TALEN:
        d = data[taal]
        (ROOT / taal).mkdir(exist_ok=True)
        (ROOT / taal / "index.html").write_text(homepagina(d, taal), encoding="utf-8")
        for p in d["paginas"]:
            (ROOT / taal / p["slug"]).mkdir(exist_ok=True)
            (ROOT / taal / p["slug"] / "index.html").write_text(pagina(d, p, taal), encoding="utf-8")
        bestaand = {x.name for x in (ROOT / taal).iterdir() if x.is_dir()}
        for weg in sorted(bestaand - {p["slug"] for p in d["paginas"]}):
            print("Let op: /%s/%s/ staat niet meer in data/toerist/%s.json" % (taal, weg, taal))
        print("Gemaakt: /%s/ met %d pagina's" % (taal, len(d["paginas"])))
    hreflang(data)
    for waar, pad in ONBEKEND:
        print("Link naar een pagina die niet bestaat: %s -> %s" % (waar, pad))


if __name__ == "__main__":
    main()
