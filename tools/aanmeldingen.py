"""Haalt goedgekeurde aanmeldingen (evenementen, bedrijven, vacatures en nieuwsberichten) op uit het Google Apps Script en zet
ze in de data.

Zo werkt de flow (zie ook tools/google-formulier/Code.gs):
1. Iemand meldt een evenement of bedrijf aan op de site; dat komt in de Google Sheet en in een mail aan de redactie.
2. De redactie klikt in die mail op "Akkoord" (of zet "Akkoord" in de kolom Status).
3. Elk uur draait dit script (.github/workflows/aanmeldingen.yml): het haalt de goedgekeurde aanmeldingen op,
   zet evenementen in data/evenementen.json (foto in assets/uploads/aangemeld/) en bedrijven in
   data/bedrijven-aangemeld.json (voor de bedrijvengids), vacatures in data/vacatures.json (tools/vacatures.py) en
   nieuwsberichten in data/nieuws.json (foto ook in
   assets/uploads/aangemeld/), en meldt ze terug zodat de status "Gepubliceerd" wordt en de inzender een mail krijgt.
   Daarna bouwen tools/agenda.py, tools/bedrijvengids.py, tools/nieuws.py en tools/build.py de site opnieuw.
   Nieuwsberichten komen niet via een formulier maar per mail binnen: zie tools/nieuws_ophalen.py.

Gebruik: python tools/aanmeldingen.py [--test bestand.json]   (--test: lijst uit een bestand, niets terugmelden)
Omgeving: NIEUWS_SLEUTEL (verplicht, behalve met --test), dezelfde waarde als de scripteigenschap in het Apps Script.
"""
import base64
import datetime
import html
import io
import json
import os
import pathlib
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
import zoneinfo

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from paginas import GOOGLE_FORM_URL  # noqa: E402
from import_wordpress import SITE  # noqa: E402
import nieuws  # noqa: E402
import koppeling  # noqa: E402
import evenement_indeling  # noqa: E402
import vacatures as vacaturebank  # noqa: E402
import categorie_kiezen  # noqa: E402

VERWERKT = ROOT / "data" / "aanmeldingen-verwerkt.txt"
FOTOMAP = "assets/uploads/aangemeld"


_VERMELDINGEN = {}


def vermeldingen():
    if not _VERMELDINGEN:
        _VERMELDINGEN.update(koppeling.laad_vermeldingen())
    return _VERMELDINGEN


def bedrijf_sleutel(a):
    """Het bedrijf uit de gids dat de inzender (of de redactie op de beoordeelpagina) koos; '' als het niet bestaat."""
    s = (a.get("bedrijf") or "").strip()
    return s if re.match(r"^[a-z0-9-]{1,120}$", s) and s in vermeldingen() else ""


def slug(tekst):
    tekst = unicodedata.normalize("NFKD", tekst).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", tekst).strip("-")[:80].strip("-") or "evenement"


def ophalen(url):
    with urllib.request.urlopen(url, timeout=120) as r:
        return json.loads(r.read().decode("utf-8"))


def ligging(a):
    """Lengte- en breedtegraad van het adres via de Locatieserver van PDOK (Kadaster), voor de kaart in de bedrijvengids.
    Geeft ("", "") als het adres niet te vinden is."""
    q = " ".join(x for x in (a.get("adres"), a.get("postcode"), a.get("plaats")) if x)
    if not q.strip():
        return "", ""
    try:
        r = ophalen("https://api.pdok.nl/bzk/locatieserver/search/v3_1/free?rows=1&fq=type:adres&fl=centroide_ll&q="
                    + urllib.parse.quote(q))
        m = re.match(r"POINT\(([\d.]+) ([\d.]+)\)", r["response"]["docs"][0]["centroide_ll"])
        return m.group(2), m.group(1)
    except Exception as fout:  # geen ligging: het bedrijf komt wel in de gids, alleen niet op de kaart
        print("Geen ligging voor %r: %s" % (q, fout))
        return "", ""


def bewaar_foto(foto, naam):
    """Foto (base64) als webp van maximaal 1200 px breed; geeft het pad terug."""
    from PIL import Image
    im = Image.open(io.BytesIO(base64.b64decode(foto["data"])))
    if im.mode in ("RGBA", "LA", "P"):   # doorzichtig (logo's): op wit, anders wordt de achtergrond zwart
        im = im.convert("RGBA")
        wit = Image.new("RGB", im.size, (255, 255, 255))
        wit.paste(im, mask=im.split()[-1])
        im = wit
    im = im.convert("RGB")
    if im.width > 1200:
        im = im.resize((1200, round(im.height * 1200 / im.width)))
    pad = "%s/%s.webp" % (FOTOMAP, naam)
    (ROOT / FOTOMAP).mkdir(parents=True, exist_ok=True)
    im.save(ROOT / pad, quality=82)
    return pad


def extra_fotos(a, naam):
    """De andere foto's uit de mail, elk met het eigen bijschrift (fotograaf of bron): [{"foto": url, "bijschrift": ...}]."""
    uit = []
    for n, f in enumerate(a.get("fotos") or [], 2):
        try:
            pad = bewaar_foto(f, "%s-%d" % (naam, n))
        except Exception as fout:  # één kapotte foto mag het bericht niet tegenhouden
            print("Foto %d van %s overgeslagen: %s" % (n, naam, fout))
            continue
        uit.append({"foto": "%s/%s" % (SITE, pad), "bijschrift": (f.get("bijschrift") or "").strip()})
    return uit


def alinea(tekst):
    delen = [d.strip() for d in re.split(r"\n\s*\n", tekst.replace("\r", "")) if d.strip()]
    return "\n".join("<p>%s</p>" % html.escape(d).replace("\n", "<br>") for d in delen)


def nieuws_html(tekst):
    """Tekst van de beoordeelpagina naar HTML: alinea's gescheiden door een lege regel, een regel die met ## begint
    wordt een tussenkop, de eerste alinea de vetgedrukte intro (zoals de berichten op WordPress) en links klikbaar."""
    def opmaak(t):
        t = html.escape(t).replace("\n", "<br>")
        return re.sub(r"(https?://[^\s<]+[^\s<.,;:)])", r'<a href="\1">\1</a>', t)
    uit, intro = [], True
    for blok in re.split(r"\n\s*\n", tekst.replace("\r", "").strip()):
        regels = blok.strip().split("\n")
        if regels[0].startswith("#"):
            uit.append("<h2>%s</h2>" % opmaak(regels.pop(0).lstrip("#").strip()))
        rest = "\n".join(regels).strip()
        if rest:
            uit.append("<p><strong>%s</strong></p>" % opmaak(rest) if intro else "<p>%s</p>" % opmaak(rest))
            intro = False
    return "\n".join(uit)


def nieuwsbericht(a, berichten):
    titel = (a.get("titel") or "").strip()
    tekst = nieuws_html(a.get("omschrijving") or "")
    if not titel or not tekst:
        raise ValueError("titel of tekst ontbreekt")
    bestaand = {b["slug"] for b in berichten} | set(nieuws.laad_verwijderd())
    basis = slug(titel)
    s, n = basis, 2
    while s in bestaand:
        s, n = "%s-%d" % (basis, n), n + 1
    foto = bewaar_foto(a["foto"], "nieuws-" + s) if a.get("foto") else ""
    nu = datetime.datetime.now(zoneinfo.ZoneInfo("Europe/Amsterdam")).strftime("%Y-%m-%dT%H:%M:%S")
    return {
        "slug": s,
        "titel": titel,
        # Titel voor Google (Code.gs laat Claude hem schrijven, hooguit 60 tekens); anders de gewone titel
        "seo_titel": (a.get("seotitel") or "").strip()[:70] or titel,
        "beschrijving": (a.get("samenvatting") or "").strip(),
        "datum": nu,
        "gewijzigd": nu,
        "foto": "%s/%s" % (SITE, foto) if foto else "",
        "bijschrift": (a.get("bijschrift") or "").strip() if foto else "",
        "fotos": extra_fotos(a, "nieuws-" + s),
        "tekst": tekst,
        "aanmelding": a["id"],
        **({"bedrijven": [bedrijf_sleutel(a)]} if bedrijf_sleutel(a) else {}),
        **contact_bezoekers(a),
    }


def contact_bezoekers(a):
    """Optionele contactgegevens voor bezoekers uit /nieuws-insturen/ (website, e-mail, telefoon); alleen wat is ingevuld."""
    site = (a.get("site") or "").strip()
    if site and not re.match(r"https?://", site):
        site = "https://" + site
    mail = (a.get("nieuwsmail") or "").strip()
    tel = (a.get("nieuwstelefoon") or "").strip()
    contact = {"site": site if re.match(r"https?://[^\s]+\.[^\s]+$", site) else "",
               "email": mail if re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", mail) else "",
               "telefoon": tel if len(re.sub(r"\D", "", tel)) >= 6 else ""}
    contact = {k: v for k, v in contact.items() if v}
    return {"contact": contact} if contact else {}


def vacature_html(tekst):
    """Vacaturetekst van de beoordeelpagina naar HTML: alinea's gescheiden door een lege regel, ## wordt een tussenkop,
    regels die met "- " beginnen worden een opsomming, links klikbaar."""
    def opmaak(t):
        t = html.escape(t.strip())
        return re.sub(r"(https?://[^\s<]+[^\s<.,;:)])", r'<a href="\1" rel="nofollow noopener" target="_blank">\1</a>', t)
    uit = []
    for blok in re.split(r"\n\s*\n", (tekst or "").replace("\r", "").strip()):
        regels = [r for r in blok.strip().split("\n") if r.strip()]
        if regels and regels[0].lstrip().startswith("#"):
            uit.append("<h2>%s</h2>" % opmaak(regels.pop(0).lstrip("# ")))
        punten, gewoon = [], []
        for r in regels:
            if re.match(r"^\s*[-*•]\s+", r):
                if gewoon:
                    uit.append("<p>%s</p>" % "<br>".join(opmaak(x) for x in gewoon))
                    gewoon = []
                punten.append(re.sub(r"^\s*[-*•]\s+", "", r))
            else:
                if punten:
                    uit.append("<ul>%s</ul>" % "".join("<li>%s</li>" % opmaak(x) for x in punten))
                    punten = []
                gewoon.append(r)
        if punten:
            uit.append("<ul>%s</ul>" % "".join("<li>%s</li>" % opmaak(x) for x in punten))
        if gewoon:
            uit.append("<p>%s</p>" % "<br>".join(opmaak(x) for x in gewoon))
    return "\n".join(uit)


def vacature(a, bestaand):
    """Een goedgekeurde vacature uit de Sheet als regel voor data/vacatures.json (zie tools/vacatures.py)."""
    functie, werkgever = (a.get("functie") or "").strip(), (a.get("werkgever") or "").strip()
    tekst = vacature_html(a.get("omschrijving") or "")
    if not functie or not werkgever or not tekst:
        raise ValueError("functie, werkgever of tekst ontbreekt")
    basis = slug("%s %s" % (functie, werkgever))
    s, n = basis, 2
    while s in bestaand:
        s, n = "%s-%d" % (basis, n), n + 1
    vandaag = datetime.datetime.now(zoneinfo.ZoneInfo("Europe/Amsterdam")).date().isoformat()
    site = (a.get("site") or "").strip()
    if site and not re.match(r"https?://", site):
        site = "https://" + site
    logo = bewaar_foto(a["foto"], "vacature-" + s) if a.get("foto") else ""
    plaats = (a.get("plaats") or "").strip()
    betaald = (a.get("bureau") or "").strip().lower() == "ja" or (a.get("pakket") or "").strip().lower().startswith("uitgelicht")
    return {
        "slug": s,
        "functie": functie,
        "werkgever": werkgever,
        "bedrijf": bedrijf_sleutel(a),
        "site": site,
        "logo": logo,
        "bureau": (a.get("bureau") or "").strip().lower() == "ja",
        "soort": (a.get("soort") or "").strip() or "Overig",
        "dienstverband": (a.get("dienstverband") or "").strip(),
        "uren_van": str(a.get("uren_van") or "").strip(),
        "uren_tot": str(a.get("uren_tot") or "").strip(),
        "opleiding": (a.get("opleiding") or "").strip(),
        "adres": (a.get("adres") or "").strip(),
        "postcode": postcode(a.get("postcode") or ""),
        "plaats": koppeling.plaats_naam(plaats) or plaats,
        "thuiswerken": (a.get("thuiswerken") or "").strip() or "Nee",
        "salaris_van": str(a.get("salaris_van") or "").strip(),
        "salaris_tot": str(a.get("salaris_tot") or "").strip(),
        "salaris_per": "uur" if "uur" in (a.get("salaris_per") or "").lower() else "maand",
        "tekst": tekst,
        "solliciteren": (a.get("solliciteren") or "").strip(),
        "geplaatst": vandaag,
        "sluit": vacaturebank.sluitdatum(vandaag, str(a.get("sluitdatum") or "")[:10],
                                       vacaturebank.LOOPTIJD_BETAALD if betaald else vacaturebank.LOOPTIJD),
        "uitgelicht": (a.get("pakket") or "").strip().lower().startswith("uitgelicht"),
        "aanmelding": a["id"],
    }


HERINNER_DAGEN = 7   # zoveel dagen voor de sluitdatum gaat de verlengmail


def vacature_beheer(beheer, vacatures, nieuw, terugmelden, vandaag=None):
    """Verlengen of sluiten zoals de werkgever koos via de mail, en de verlengmail een week voor de sluitdatum.
    De mail gaat pas na een geslaagde commit (via terugmelden), zodat "herinnerd" eerst bewaard is."""
    vandaag = vandaag or datetime.datetime.now(zoneinfo.ZoneInfo("Europe/Amsterdam")).date()
    gewijzigd = False
    for b in beheer:
        v = next((x for x in vacatures if x.get("aanmelding") and x.get("aanmelding") == b.get("id")), None)
        if not v:
            continue
        keuze = b.get("wijziging") or ""
        if keuze and keuze != v.get("wijziging"):
            if keuze.startswith("verlengen") and vacaturebank.looptijd(v) == vacaturebank.LOOPTIJD:
                # Gratis vacatures zijn niet te verlengen (besluit Frans, 3-11-2026); Code.gs biedt het ook niet aan
                nieuw.append("vacature %s: verlengen genegeerd (gratis)" % v["slug"])
            elif keuze.startswith("verlengen"):
                basis = max(datetime.date.fromisoformat(v.get("sluit") or vandaag.isoformat()), vandaag)
                v["sluit"] = (basis + datetime.timedelta(days=vacaturebank.looptijd(v))).isoformat()
                v.pop("ingevuld", None)
                v.pop("herinnerd", None)
                nieuw.append("vacature %s verlengd tot %s" % (v["slug"], v["sluit"]))
            elif keuze.startswith("sluiten"):
                v["ingevuld"] = vandaag.isoformat()
                nieuw.append("vacature %s gesloten" % v["slug"])
            v["wijziging"] = keuze
            gewijzigd = True
        if keuze and b.get("verwerkt"):
            terugmelden.append(b["verwerkt"])
        geplaatst = datetime.date.fromisoformat(v.get("geplaatst") or vandaag.isoformat())
        if (b.get("herinner") and vacaturebank.is_open(v, vandaag) and v.get("sluit") and not v.get("herinnerd")
                and (vandaag - geplaatst).days >= HERINNER_DAGEN
                and (datetime.date.fromisoformat(v["sluit"]) - vandaag).days <= HERINNER_DAGEN):
            v["herinnerd"] = vandaag.isoformat()
            gewijzigd = True
            nieuw.append("verlengmail vacature %s" % v["slug"])
            terugmelden.append(b["herinner"] + "&sluit=" + v["sluit"] +
                               "&url=" + urllib.parse.quote("%s/vacatures/%s/" % (SITE, v["slug"]), safe=""))
    return gewijzigd


def tijd(waarde):
    m = re.match(r"(\d{1,2})[:.](\d{2})", waarde or "")
    return "%02d:%s" % (int(m.group(1)), m.group(2)) if m else ""


def postcode(tekst):
    """'6511ab' wordt '6511 AB'; Duitse (5 cijfers) en andere postcodes blijven zoals ze zijn."""
    tekst = tekst.strip().upper()
    m = re.match(r"^(\d{4})\s*([A-Z]{2})$", tekst)
    return "%s %s" % m.groups() if m else tekst


def naam_sleutel(naam):
    """Naam zonder kleine verschillen: 'Café het Haantje' en "Cafe 't Haantje" worden allebei 'haantje'."""
    naam = unicodedata.normalize("NFKD", naam).encode("ascii", "ignore").decode().lower()
    naam = re.sub(r"['`]", "", naam)
    woorden = [w for w in re.split(r"[^a-z0-9]+", naam) if w and w not in ("cafe", "het", "t", "de", "the")]
    return "".join(woorden)


def adres_sleutel(adres):
    """Straat en huisnummer zonder postcode, plaats en leestekens: 'Daalseweg 19, 6521 GH Nijmegen' wordt 'daalseweg19'."""
    return re.sub(r"[^a-z0-9]", "", adres.split(",")[0].lower())


def kies_aanbieder(a, evenementen, aanbieders):
    """De aanbieder die de redactie op de beoordeelpagina koos; anders een bestaande met (bijna) dezelfde naam
    of hetzelfde adres; anders een nieuwe op naam van de locatie."""
    keuze = (a.get("aanbieder") or "").strip()
    keuze = koppeling.samengevoegd().get(keuze, keuze)   # een aanbieder die inmiddels is samengevoegd
    locatie = a.get("locatie", "").strip()
    if keuze in aanbieders:
        return keuze
    if keuze != "nieuw":
        # Aanbieders heten "naam plus plaats" (Boskapel Nijmegen); in het formulier staat vaak alleen "Boskapel"
        p = (koppeling.plaats_naam(a.get("plaats", "")) or koppeling.plaats_van(a.get("adres", "") + " " + a.get("plaats", ""))
             or "Nijmegen")
        sleutels = {naam_sleutel(locatie), naam_sleutel(koppeling.naam_met_plaats(locatie, p))} - {""}
        gevonden = next((k for k, v in aanbieders.items() if naam_sleutel(v["naam"]) in sleutels), None)
        if not gevonden and a.get("adres"):
            straat = adres_sleutel(a["adres"])
            gevonden = next((e["aanbieder"] for e in reversed(evenementen)
                             if e.get("aanbieder") in aanbieders and e["adres"] and adres_sleutel(e["adres"]) == straat), None)
        if gevonden:
            return gevonden
    if not locatie:
        return ""
    if koppeling.samengevoegd().get(slug(locatie)) in aanbieders:   # "Stadthalle Kleve" is nu Kleve
        return koppeling.samengevoegd()[slug(locatie)]
    s, n = slug(locatie), 2
    while s in aanbieders:
        s, n = "%s-%d" % (slug(locatie), n), n + 1
    return s


def vul_adressen(aanbieders, evenementen):
    """Zet bij elke aanbieder het bekende adres, voor de beoordeelpagina. Voorkeur: met postcode, dan met
    huisnummer, dan het laatste evenement."""
    for k, v in aanbieders.items():
        adressen = [e["adres"] for e in evenementen if e.get("aanbieder") == k and e.get("adres")]
        if adressen:
            v["adres"] = max(reversed(adressen), key=lambda x: (bool(re.search(r"\b(\d{4} ?[A-Z]{2}|\d{5})\b", x)),
                                                                   bool(re.search(r"\d", x))))
        else:
            v.pop("adres", None)


def evenement(a, evenementen, aanbieders):
    datum = (a.get("datum") or "")[:10]
    if not re.match(r"\d{4}-\d{2}-\d{2}$", datum):
        raise ValueError("geen geldige datum: %r" % a.get("datum"))
    einddatum = (a.get("einddatum") or "")[:10]
    if not re.match(r"\d{4}-\d{2}-\d{2}$", einddatum) or einddatum < datum:
        einddatum = datum
    begin, eind = tijd(a.get("starttijd")), tijd(a.get("eindtijd"))
    bestaand = {e["slug"] for e in evenementen} | set((ROOT / "data" / "evenementen-verwijderd.txt").read_text().split())
    basis = slug(a["titel"])
    s, n = basis, 2
    while s in bestaand:
        s, n = "%s-%d" % (basis, n), n + 1
    locatie = a.get("locatie", "").strip()
    aanbieder = kies_aanbieder(a, evenementen, aanbieders)
    bedrijf = bedrijf_sleutel(a)
    plaats_ = koppeling.plaats_naam(a.get("plaats", "")) or a.get("plaats", "").strip()
    if aanbieder in aanbieders:
        locatie = aanbieders[aanbieder]["naam"]   # de bekende schrijfwijze
    elif aanbieder:
        p = plaats_ or koppeling.plaats_van(locatie) or koppeling.plaats_van(a.get("adres", "")) or "Nijmegen"
        locatie = koppeling.naam_met_plaats(locatie, p)   # besluit Frans: altijd naam plus plaats
        aanbieders[aanbieder] = {"naam": locatie, "plaats": p}
        # Een nieuwe aanbieder met hetzelfde bedrijf: dan hoort de plek bij dat bedrijf
        if bedrijf and vermeldingen()[bedrijf]["bedrijf"].lower() in locatie.lower():
            aanbieders[aanbieder]["bedrijf"] = bedrijf
    plaats = " ".join(x for x in (postcode(a.get("postcode", "")), a.get("plaats", "").strip()) if x)
    adres = ", ".join(x for x in (a.get("adres", "").strip(), plaats) if x) or next(
        (e["adres"] for e in reversed(evenementen) if e.get("aanbieder") == aanbieder and e["adres"]), "")
    site = a.get("site", "").strip()
    if site and not re.match(r"https?://", site):
        site = "https://" + site
    foto = bewaar_foto(a["foto"], s) if a.get("foto") else ""
    e = {
        "slug": s,
        "titel": a["titel"].strip(),
        "start": "%sT%s" % (datum, begin) if begin else datum,
        "eind": "%sT%s" % (einddatum, eind) if eind else einddatum,
        "locatie": locatie,
        "adres": adres,
        "afbeelding": "%s/%s" % (SITE, foto) if foto else "",
        "alt": a["titel"].strip() if foto else "",
        "bijschrift": (a.get("bijschrift") or "").strip() if foto else "",
        "fotos": extra_fotos(a, s),
        "uitgelicht": False,
        "aanbieder": aanbieder or "",
        "bedrijf": bedrijf,
        "plaats": plaats_,
        "link": "",
        "terugkerend": False,
        "gepubliceerd": (a.get("ontvangen") or "")[:10],
        "tekst": alinea(a.get("omschrijving", "")),
        "aanmelding": a["id"],
        "website": site if re.match(r"https?://[^\s/]+\.[^\s]+$", site) else "",
        "contactmail": a.get("evenementmail", "").strip(),
        # Alleen een echt nummer: "geen" of "-" werd anders een kapotte bel-link
        "telefoon": a.get("evenementtelefoon", "").strip() if len(re.sub(r"\D", "", a.get("evenementtelefoon", ""))) >= 6 else "",
    }
    # Soort, gratis/betaald, prijs en extra's uit het formulier; wat ontbreekt (oude aanmeldingen) vult de indeling aan
    e.update(evenement_indeling.uit_formulier(a))
    evenement_indeling.aanvullen(e)
    return e


def dubbel_evenement(a, evenementen):
    """Een evenement dat al in de agenda staat: dezelfde titel (los van leestekens en hoofdletters) op dezelfde dag.
    Komt voor als zowel de organisator als de locatie het aanmeldt; dan niet nog een keer plaatsen."""
    sleutel, dag_ = naam_sleutel(a.get("titel") or ""), (a.get("datum") or "")[:10]
    if len(sleutel) < 4 or not dag_:
        return None
    return next((e for e in evenementen if e["start"][:10] == dag_ and naam_sleutel(e["titel"]) == sleutel), None)


def offline_halen(lijst, evenementen, berichten, nieuw, terugmelden):
    """Berichten en evenementen waarvoor de redactie "Offline halen" koos (dagoverzicht in Code.gs): uit de data, en de
    oude URL verwijst door (evenementen naar de agenda via data/evenementen-verwijderd.txt, nieuws naar het
    nieuwsoverzicht via data/nieuws-verwijderd.json). Geeft True als er nieuws is weggehaald."""
    nieuws_weg = False
    for o in lijst.get("offline", []):
        if o.get("type") == "evenement":
            weg = [e for e in evenementen if e.get("aanmelding") == o.get("id")]
            if weg:
                pad = ROOT / "data" / "evenementen-verwijderd.txt"
                regels = [r for r in pad.read_text(encoding="utf-8").split() if r]
                pad.write_text("\n".join(regels + [e["slug"] for e in weg if e["slug"] not in regels]) + "\n", encoding="utf-8")
                evenementen[:] = [e for e in evenementen if e not in weg]
                nieuw.extend("offline evenement %s" % e["slug"] for e in weg)
        elif o.get("type") == "nieuws":
            weg = [b for b in berichten if b.get("aanmelding") == o.get("id")]
            if weg:
                verwijderd = nieuws.laad_verwijderd()
                for b in weg:
                    verwijderd[b["slug"]] = {"titel": b["titel"], "datum": b["datum"][:10], "naar": "/nieuwsberichten/"}
                nieuws.VERWIJDERD.write_text(json.dumps(dict(sorted(verwijderd.items())), ensure_ascii=False, indent=1) + "\n",
                                             encoding="utf-8")
                berichten[:] = [b for b in berichten if b not in weg]
                nieuw.extend("offline nieuws %s" % b["slug"] for b in weg)
                nieuws_weg = True
        else:
            continue
        if o.get("klaar"):
            terugmelden.append(o["klaar"])
    return nieuws_weg


def main(test=None):
    if not GOOGLE_FORM_URL:
        print("GOOGLE_FORM_URL is leeg, niets op te halen")
        return
    if test:
        lijst = json.load(open(test))
    else:
        # De lijst geeft het Apps Script alleen met de geheime sleutel (secret NIEUWS_SLEUTEL, zie maakNieuwsSleutel in Code.gs)
        sleutel = os.environ.get("NIEUWS_SLEUTEL", "")
        if not sleutel:
            sys.exit("Het secret NIEUWS_SLEUTEL ontbreekt; zonder die sleutel geeft het Apps Script de aanmeldingen niet")
        lijst = ophalen(GOOGLE_FORM_URL + "?" + urllib.parse.urlencode({"actie": "lijst", "sleutel": sleutel}))
        if lijst.get("fout") == "sleutel":
            sys.exit("Het Apps Script weigert de sleutel: NIEUWS_SLEUTEL in GitHub klopt niet met de scripteigenschap NIEUWS_SLEUTEL")
    verwerkt = set(VERWERKT.read_text().split()) if VERWERKT.exists() else set()
    evenementen = json.load(open(ROOT / "data" / "evenementen.json", encoding="utf-8"))
    aanbieders = json.load(open(ROOT / "data" / "aanbieders.json", encoding="utf-8"))
    bedrijven_pad = ROOT / "data" / "bedrijven-aangemeld.json"
    bedrijven = json.load(open(bedrijven_pad, encoding="utf-8")) if bedrijven_pad.exists() else []
    wijzigingen_pad = ROOT / "data" / "bedrijvengids-wijzigingen.json"
    wijzigingen = json.load(open(wijzigingen_pad, encoding="utf-8")) if wijzigingen_pad.exists() else {}
    berichten = nieuws.laad()
    nieuw, terugmelden = [], []
    # Bedrijven van voor de ligging (zie ligging()) krijgen die alsnog, zodat ze op de kaart komen
    for b in bedrijven:
        if "lat" not in b:
            b["lat"], b["lon"] = ligging(b)
            nieuw.append("ligging bedrijf %s" % b.get("bedrijf"))
    for a in lijst.get("evenement", []):
        dubbel = dubbel_evenement(a, evenementen) if a["id"] not in verwerkt else None
        if dubbel:
            print("Evenement %s staat al in de agenda als %s" % (a["id"], dubbel["slug"]))
            nieuw.append("evenement %s dubbel, niet opnieuw geplaatst" % dubbel["slug"])
            verwerkt.add(a["id"])
            if a.get("gepubliceerd"):
                terugmelden.append(a["gepubliceerd"] + "&url=" + urllib.parse.quote("%s/events/%s/" % (SITE, dubbel["slug"]), safe=""))
            continue
        if a["id"] not in verwerkt:
            try:
                e = evenement(a, evenementen, aanbieders)
            except Exception as fout:  # één kapotte aanmelding mag de rest niet tegenhouden
                print("Evenement %s overgeslagen: %s" % (a.get("id"), fout))
                continue
            evenementen.append(e)
            nieuw.append("evenement %s" % e["slug"])
            verwerkt.add(a["id"])
        # Met de link naar de eventpagina, die gaat in de mail aan de inzender
        slug_ = next((e["slug"] for e in evenementen if e.get("aanmelding") == a["id"]), "")
        if a.get("gepubliceerd"):
            terugmelden.append(a["gepubliceerd"] + ("&url=" + urllib.parse.quote("%s/events/%s/" % (SITE, slug_), safe="") if slug_ else ""))
    for a in lijst.get("bedrijf", []):
        if a["id"] not in verwerkt:
            b = {k: v for k, v in a.items() if k not in ("foto", "fotos", "gepubliceerd")}
            if a.get("foto"):
                b["foto"] = bewaar_foto(a["foto"], "bedrijf-" + slug(a.get("bedrijf", a["id"])))
            # De andere foto's (tot 4): tools/bedrijvengids.py toont ze bij Uitgelicht en Partner in de fotoreeks
            if a.get("fotos"):
                b["fotos"] = extra_fotos(a, "bedrijf-" + slug(a.get("bedrijf", a["id"])))
            if a.get("vermelding"):
                # Dit is mijn bedrijf: de redactie keurde de wijziging goed; tools/bedrijvengids.py past hem toe
                b["goedgekeurd"] = time.strftime("%Y-%m-%d")
                wijzigingen[a["vermelding"]] = b
                nieuw.append("wijziging bedrijf %s" % a["vermelding"])
            else:
                b["lat"], b["lon"] = ligging(b)
                # Past de soort uit het formulier nergens bij, dan zelf een categorie kiezen en de redactie een seintje geven
                categorie_kiezen.kies(b)
                bedrijven.append(b)
                nieuw.append("bedrijf %s" % a.get("bedrijf"))
            verwerkt.add(a["id"])
        url = "%s/bedrijvengids/%s/" % (SITE, a["vermelding"]) if a.get("vermelding") else ""
        terugmelden.append(a.get("gepubliceerd") and a["gepubliceerd"] + ("&url=" + urllib.parse.quote(url, safe="") if url else ""))
    vacatures = vacaturebank.laad()
    nieuwe_vacatures = False
    for a in lijst.get("vacature", []):
        if a["id"] not in verwerkt:
            try:
                v = vacature(a, {x["slug"] for x in vacatures})
            except Exception as fout:  # één kapotte vacature mag de rest niet tegenhouden
                print("Vacature %s overgeslagen: %s" % (a.get("id"), fout))
                continue
            vacatures.append(v)
            nieuwe_vacatures = True
            nieuw.append("vacature %s" % v["slug"])
            verwerkt.add(a["id"])
        slug_ = next((v["slug"] for v in vacatures if v.get("aanmelding") == a["id"]), "")
        if a.get("gepubliceerd"):
            terugmelden.append(a["gepubliceerd"] + ("&url=" + urllib.parse.quote("%s/vacatures/%s/" % (SITE, slug_), safe="") if slug_ else ""))
    if vacature_beheer(lijst.get("vacature_beheer", []), vacatures, nieuw, terugmelden):
        nieuwe_vacatures = True
    if nieuwe_vacatures:
        vacaturebank.bewaar(vacatures)
    nieuwe_berichten = offline_halen(lijst, evenementen, berichten, nieuw, terugmelden)
    for a in lijst.get("nieuws", []):
        if a["id"] not in verwerkt:
            try:
                b = nieuwsbericht(a, berichten)
            except Exception as fout:  # één kapot bericht mag de rest niet tegenhouden
                print("Nieuwsbericht %s overgeslagen: %s" % (a.get("id"), fout))
                continue
            berichten.append(b)
            nieuwe_berichten = True
            nieuw.append("nieuws %s" % b["slug"])
            verwerkt.add(a["id"])
        slug_ = next((b["slug"] for b in berichten if b.get("aanmelding") == a["id"]), "")
        if a.get("gepubliceerd"):
            terugmelden.append(a["gepubliceerd"] + ("&url=" + urllib.parse.quote("%s/nieuwsoverzicht/%s/" % (SITE, slug_), safe="") if slug_ else ""))
    if nieuwe_berichten:
        nieuws.bewaar(berichten)
    if nieuw:
        evenementen.sort(key=lambda e: (e["start"], e["slug"]))
        vul_adressen(aanbieders, evenementen)
        (ROOT / "data" / "evenementen.json").write_text(json.dumps(evenementen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        (ROOT / "data" / "aanbieders.json").write_text(json.dumps(dict(sorted(aanbieders.items())), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        if bedrijven:
            bedrijven_pad.write_text(json.dumps(bedrijven, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        if wijzigingen:
            wijzigingen_pad.write_text(json.dumps(wijzigingen, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        VERWERKT.write_text("\n".join(sorted(verwerkt)) + "\n")
    # De workflow meldt pas terug na een geslaagde commit; mislukt die, dan komt de aanmelding de volgende keer terug
    if not test:
        open(ROOT / ".terugmelden", "w").write("\n".join(u for u in terugmelden if u))
    print("Aanmeldingen: %d nieuw%s" % (len(nieuw), "".join("\n  " + n for n in nieuw)))


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--test") + 1] if "--test" in sys.argv else None)
