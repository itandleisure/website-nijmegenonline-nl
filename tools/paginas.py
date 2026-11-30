"""Losse pagina's: Kom in contact, Adverteren, Wat kost adverteren bij anderen en de vacatures.

De teksten komen uit de WordPress-export (bron/wp-xml/paginas.xml); de Flatsome-opmaak is vervangen door de
eigen huisstijl. Formulieren gaan naar het Google Apps Script in tools/google-formulier/Code.gs (Google Sheet + mail
naar de redactie, zoals bij Badass Rentals) als GOOGLE_FORM_URL is ingevuld; anders openen ze het mailprogramma
van de bezoeker met het bericht al ingevuld (assets/js/formulier.js). Instellen: zie README, "Formulieren".

Gebruik: python tools/paginas.py [map met de bron]   (daarna tools/afbeeldingen.py en tools/build.py)
"""
import html
import json
import pathlib
import re
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from import_wordpress import SITE, VOET, esc, kop, schoon  # noqa: E402
import evenement_indeling  # noqa: E402
import bereik  # noqa: E402

# /exec-URL van de Google Apps Script-web-app (tools/google-formulier/Code.gs); leeg = mailknop
GOOGLE_FORM_URL = "https://script.google.com/macros/s/AKfycbyELOZGBRvXanmgy7LSaQD4G5WnAZbACtAWVvcKoslJHT0-NxunjLngM7fJJOrxQyIM/exec"
# Cloudflare Turnstile tegen spambots (gratis, meestal zonder puzzel). Leeg = uit. Aanzetten: in Cloudflare → Turnstile een
# widget maken voor www.nijmegenonline.nl, de sitekey hier invullen en de geheime sleutel in het Apps Script als
# scripteigenschap TURNSTILE_SECRET (pas nadat de pagina's met de sitekey online staan, anders weigert het script alles).
TURNSTILE_SITEKEY = ""
EMAIL = "redactie@nijmegenonline.nl"
TELEFOON = "085 0047 701"
MEDIAKIT = "2025/05/NijmegenOnline-Advertentiegids-2025.pdf"
UPLOADS = SITE + "/wp-content/uploads/"

# Vacatures: slug, functie, open?, korte tekst voor het overzicht (uit de oude vacaturepagina)
VACATURES = [
    ("vacature-redacteur", "Redacteur (stage)", True,
     "Voor NijmegenOnline zoeken we toppers die hun schrijfervaring willen uitbreiden. Als redacteur ga je veel op pad in "
     "Nijmegen en ben je het visitekaartje van onze organisatie."),
    ("partner-nijmegenonline", "Partner gezocht (commercieel)", True,
     "We zoeken een ondernemer die in NijmegenOnline gelooft, de commerciële kant oppakt en het platform als partner "
     "samen met ons groot wil maken."),
    ("vacature-fotograaf", "Fotograaf", False,
     "Ben jij dag en nacht op pad met je camera en vind je het leuk om Nijmegen en omgeving vast te leggen?"),
    ("vacature-social-media-strateeg", "Social media strateeg", False,
     "We zochten iemand die alle ins en outs van social media kent en onze kanalen laat groeien."),
]
# Vacatures met een eigen tekst (niet uit WordPress): de pagina staat met de hand in vacatures/<slug>/index.html en
# wordt hier niet overschreven. De partneroproep was op WordPress vacature-sales-tijger en daarna
# vacature-accountmanager (beide doorverwijzingen in data/oude-paginas.csv).
EIGEN_TEKST = {"partner-nijmegenonline"}

# Pakketten uit het advies Verdienmodel NijmegenOnline (okt 2026): naam, prijs per jaar excl. btw, toelichting
PAKKETTEN = [("Gratis", "0", "voor elk bedrijf"), ("Uitgelicht", "249", "of &euro; 25 per maand"),
             ("Partner", "449", ""), ("Hoofdpartner", "1.200", "maximaal 10")]
KENMERKEN = [
    ("Eigen pagina in de bedrijvengids met adres, kaart en openingstijden", ["ja", "ja", "ja", "ja"]),
    ("Tekst door onze redactie geschreven", ["kort", "uitgebreid, jaarlijks bijgewerkt", "uitgebreid", "uitgebreid"]),
    ("Foto's op je eigen pagina", ["1", "tot 10, met logo", "tot 10, met logo", "tot 10, met logo"]),
    ("Bovenaan je categorie met het label Uitgelicht (maximaal 3 per categorie)", ["nee", "ja", "ja", "ja"]),
    ("Actieknop (reserveren, offerte, bellen) en een aanbieding", ["nee", "ja", "ja", "ja"]),
    ("Uitgelicht onder onze blogberichten over jouw onderwerp", ["nee", "ja", "ja", "ja"]),
    ("Je evenementen uitgelicht in de agenda en op Facebook en Instagram", ["nee", "ja", "ja", "ja"]),
    ("Eigen post over je bedrijf op Facebook en Instagram", ["nee", "nee", "4&times; per jaar", "12&times; per jaar"]),
    ("Nieuwsbrief", ["nee", "1&times; per jaar in Nieuw in de gids", "2&times; een eigen tegel", "logo in elke editie"]),
    ("Banner in de partnerbalk", ["nee", "bij blogs over jouw onderwerp", "op de hele site", "op de hele site, vaker in beeld"]),
    ("Artikel over je bedrijf (gemarkeerd als partnerbijdrage)", ["nee", "nee", "1 per jaar", "3 per jaar"]),
    ("Sponsor van een categorie- of themapagina", ["nee", "nee", "nee", "ja"]),
    ("Overzicht van weergaven en kliks", ["jaarlijks", "jaarlijks", "elk kwartaal", "elk kwartaal"]),
]
# Losse mogelijkheden: wat, prijs excl. btw
LOSSE = [
    ("Evenement uitgelicht in de agenda en op de homepage, 2 weken voor de datum, met een post op Facebook en Instagram "
     "en een Instagram-story op de dag zelf", "&euro; 39"),
    ("Artikel over je bedrijf of evenement", "&euro; 300"),
    ("Tegel in de nieuwsbrief, per editie", "&euro; 49"),
    ("Vacature uitgelicht, 30 dagen", "&euro; 49"),
    ("Sponsor van een seizoenspagina (Kerstmarkten, Vierdaagse, Koningsdag), per seizoen", "vanaf &euro; 250"),
    ("Fotoreportage", "op aanvraag"),
]


def paginas_xml(bron):
    """slug -> (titel, inhoud, meta) uit de WordPress-export."""
    uit = {}
    t = (bron / "wp-xml" / "paginas.xml").read_text(encoding="utf-8")
    for item in t.split("<item>")[1:]:
        if "<wp:status><![CDATA[publish]]>" not in item:
            continue
        slug = re.search(r"<wp:post_name><!\[CDATA\[([^\]]*)", item).group(1)
        titel = re.search(r"<title><!\[CDATA\[(.*?)\]\]></title>", item, re.S)
        inhoud = re.search(r"<content:encoded><!\[CDATA\[(.*?)\]\]></content:encoded>", item, re.S)
        meta = dict(re.findall(r"<wp:meta_key><!\[CDATA\[(rank_math_\w+)\]\]></wp:meta_key>\s*<wp:meta_value><!\[CDATA\[(.*?)\]\]>", item, re.S))
        uit[slug] = (html.unescape(titel.group(1)) if titel else slug, inhoud.group(1) if inhoud else "", meta)
    return uit


def bijlagen(bron):
    """Bijlage-id -> URL, voor [ux_image id=...]."""
    t = (bron / "wp-xml" / "paginas.xml").read_text(encoding="utf-8")
    uit = {}
    for item in t.split("<item>")[1:]:
        m = re.search(r"<wp:post_id>(\d+)</wp:post_id>", item)
        u = re.search(r"<wp:attachment_url><!\[CDATA\[([^\]]*)", item)
        if m and u:
            uit[m.group(1)] = u.group(1)
    return uit


def flatsome(tekst, fotos):
    """Flatsome-shortcodes naar gewone HTML: afbeeldingen en knoppen blijven, de rest (rijen, kolommen) gaat weg."""
    tekst = re.sub(r'\[ux_image id="(\d+)"[^\]]*\]',
                   lambda m: '<p><img src="%s" alt=""></p>' % fotos[m.group(1)].replace("http://", "https://") if m.group(1) in fotos else "", tekst)
    tekst = re.sub(r'\[button text="([^"]*)"[^\]]*?link="([^"]*)"[^\]]*\]',
                   lambda m: '<p><a href="%s">%s</a></p>' % (m.group(2), m.group(1)), tekst)
    return re.sub(r"\[/?[a-z_0-9]+[^\]]*\]", "", tekst)


def opgemaakt(tekst, fotos, root):
    return schoon(flatsome(tekst, fotos), set(), root, False)


def pagina(titel, beschrijving, pad, kruimel, inhoud, extra="", zijbalk=True, afbeelding=None):
    """Standaardpagina in de huisstijl. pad is bijvoorbeeld 'vacatures/vacature-redacteur'."""
    root = "../" * (pad.count("/") + 1)
    canonical = "%s/%s/" % (SITE, pad)
    out = [kop(titel, beschrijving, canonical, root, afbeelding, extra)]
    out.append('  <main class="artikel-wrap">\n    <div class="container">\n      <div class="artikel-layout%s">\n      <article class="artikel pagina">'
               % ("" if zijbalk else " artikel-layout--breed"))
    out.append('        <div class="kruimelpad"><a href="%s">Home</a> › %s</div>' % (root, kruimel))
    out.append(inhoud)
    out.append("      </article>")
    if zijbalk:
        out.append("\n      <!-- zijbalk --><!-- /zijbalk -->")
    out.append("      </div>\n    </div>\n  </main>")
    out.append('  <script src="%sassets/js/formulier.js?v=21" defer></script>' % root if "<form" in inhoud else "")
    out.append(VOET)
    return "\n".join(r for r in out if r)


# Keuzes voor het verplichte fotobijschrift; bij de laatste vult de inzender een naam in (zie formulier.js)
FOTOBRONNEN = ["Eigen foto", "Rechtenvrije afbeelding", "Fotocredits bij:"]

# Verplichte verklaring over de rechten op foto's (verzoek Frans 11-11-2026) op de vier aanmeldformulieren:
# nieuws, evenement, vacature en bedrijf. Code.gs bewaart het akkoord met tijdstip en deze tekst (FOTOVERKLARING daar):
# pas je de tekst aan, pas hem dan ook in Code.gs aan en zet daar een nieuwe FOTOVERKLARING_VERSIE.
FOTOVERKLARING = ("Ik heb het recht om de foto's die ik meestuur of laat gebruiken op NijmegenOnline te laten plaatsen: "
                  "ik heb ze zelf gemaakt, heb er een licentie voor of heb toestemming van de fotograaf. Mensen die herkenbaar "
                  "op de foto's staan, vinden dat goed. Krijgt NijmegenOnline toch een claim, boete of factuur van een fotograaf "
                  "of andere rechthebbende voor een van deze foto's, dan stuurt NijmegenOnline die één-op-één naar mij door en "
                  "betaal ik het volledige bedrag. Ik vrijwaar NijmegenOnline hiervoor.")
FOTOVERKLARING_VELD = ("fotoverklaring", "Rechten op foto's", "akkoord", True, FOTOVERKLARING)

KWARTIEREN = ["%02d:%02d" % (u, m) for u in range(24) for m in (0, 15, 30, 45)]


def turnstile_html():
    """Het Turnstile-vakje (Cloudflare) in een formulier, of niets als TURNSTILE_SITEKEY leeg is. Turnstile zet zelf een
    verborgen veld cf-turnstile-response in het formulier; Code.gs controleert dat bij Cloudflare."""
    if not TURNSTILE_SITEKEY:
        return ""
    return ('<div class="cf-turnstile" data-sitekey="%s" data-language="nl" data-size="flexible"></div>'
            '<script src="https://challenges.cloudflare.com/turnstile/v0/api.js" async defer></script>' % esc(TURNSTILE_SITEKEY))


def formulier(naam, onderwerp, velden, knop="Verstuur", bedankt=""):
    """velden: (naam, label, type, verplicht, opties). naam is het formuliertype in Code.gs (contact, partner).
    Bijzondere types: "kop" (tussenkop, opties = toelichting) en "datumtijd" (datum en tijd per kwartier naast
    elkaar; naam = (datumveld, tijdveld), label = (datumlabel, tijdlabel)). bedankt: melding na het versturen."""
    regels = ['        <form class="formulier" id="formulier" data-email="%s" data-url="%s" data-onderwerp="%s"%s novalidate>'
              % (EMAIL, GOOGLE_FORM_URL, esc(onderwerp), ' data-bedankt="%s"' % esc(bedankt) if bedankt else ""),
              '          <input type="hidden" name="form" value="%s">' % esc(naam),
              '          <input type="hidden" name="pagina" value="">',
              '          <input type="hidden" name="duur" value="">',
              '          <div class="formulier__val" aria-hidden="true"><label>Laat dit veld leeg <input type="text" name="website" tabindex="-1" autocomplete="off"></label></div>']
    for veld, label, soort, verplicht, opties in velden:
        id_ = "%s-%s" % (naam, veld)
        ster = ' <span aria-hidden="true">*</span>' if verplicht else ""
        req = " required" if verplicht else ""
        if soort == "kop":
            regels.append('          <h3 class="formulier__kop">%s</h3>' % esc(label))
            if opties:
                regels.append('          <p class="formulier__hint">%s</p>' % esc(opties))
        elif soort == "datumtijd":
            (dveld, tveld), (dlabel, tlabel) = veld, label
            regels.append('          <div class="formulier__rij">'
                          '<div><label for="%s-%s">%s%s</label><input id="%s-%s" name="%s" type="date"%s></div>'
                          '<div><label for="%s-%s">%s%s</label><select id="%s-%s" name="%s"%s><option value="">Kies</option>%s</select></div></div>'
                          % (naam, dveld, esc(dlabel), ster, naam, dveld, dveld, req,
                             naam, tveld, esc(tlabel), ster, naam, tveld, tveld, req,
                             "".join('<option>%s</option>' % k for k in KWARTIEREN)))
        elif soort == "postcode":
            regels.append('          <label for="%s">%s%s</label>\n          <input id="%s" name="%s" type="text" autocomplete="postal-code" maxlength="8" data-postcode%s>'
                          % (id_, esc(label), ster, id_, veld, req))
            regels.append('          <p class="formulier__hint" data-postcode-hint>Bijvoorbeeld 6511 AB. In Duitsland 5 cijfers, bijvoorbeeld 47533.</p>')
        elif soort == "land":
            # Nederland staat vooraf gekozen; formulier.js past de controle van de postcode aan het land aan
            regels.append('          <label for="%s">%s%s</label>\n          <select id="%s" name="%s"%s>%s</select>'
                          % (id_, esc(label), ster, id_, veld, req, "".join('<option>%s</option>' % esc(o) for o in opties)))
        elif soort == "keuzes":
            regels.append('          <fieldset class="formulier__keuzes"><legend>%s%s</legend>' % (esc(label), ster))
            regels += ['            <label><input type="checkbox" name="%s" value="%s"> %s</label>' % (veld, esc(o), esc(o)) for o in opties]
            regels.append("          </fieldset>")
        elif soort == "keuze":
            # Eén keuze (radio); opties = (waarde, tekst); de eerste staat aan
            regels.append('          <fieldset class="formulier__keuzes"><legend>%s%s</legend>' % (esc(label), ster))
            regels += ['            <label><input type="radio" name="%s" value="%s"%s> %s</label>' % (veld, esc(w), " checked" if i == 0 else "", esc(o))
                       for i, (w, o) in enumerate(opties)]
            regels.append("          </fieldset>")
        elif soort == "radio":
            # Eén keuze (radio) zonder vooraf gekozen waarde; opties = teksten, of (waarde, tekst)
            regels.append('          <fieldset class="formulier__keuzes"><legend>%s%s</legend>' % (esc(label), ster))
            regels += ['            <label><input type="radio" name="%s" value="%s"%s> %s</label>' % (veld, esc(w), req, esc(o))
                       for w, o in (x if isinstance(x, tuple) else (x, x) for x in opties)]
            regels.append("          </fieldset>")
        elif soort == "akkoord":
            # Eén verplicht vinkje (bijv. de fotoverklaring); opties = de tekst waarmee de inzender akkoord gaat
            regels.append('          <fieldset class="formulier__keuzes formulier__akkoord"><legend>%s%s</legend>' % (esc(label), ster))
            regels.append('            <label><input type="checkbox" name="%s" value="akkoord"%s> %s</label>' % (veld, req, esc(opties)))
            regels.append("          </fieldset>")
        elif soort == "vinkje":
            # Eén vrijwillig vinkje dat nooit vooraf aan staat (AVG), ook niet via de url (formulier.js slaat het over).
            # opties = (tekst bij het vinkje, uitleg eronder als HTML)
            tekst, uitleg = opties
            regels.append('          <fieldset class="formulier__keuzes formulier__akkoord"><legend>%s</legend>' % esc(label))
            regels.append('            <label><input type="checkbox" name="%s" value="ja" data-nooit-vooraf> %s</label>' % (veld, esc(tekst)))
            regels.append("          </fieldset>")
            regels.append('          <p class="formulier__hint">%s</p>' % uitleg)
        elif soort == "lijst":
            regels.append('          <label for="%s">%s%s</label>\n          <select id="%s" name="%s"%s><option value="">Kies</option>%s</select>'
                          % (id_, esc(label), ster, id_, veld, req, "".join('<option>%s</option>' % esc(o) for o in opties)))
        elif soort == "prijs":
            regels.append('          <label for="%s">%s%s</label>\n          <input id="%s" name="%s" type="text" inputmode="decimal" autocomplete="off" maxlength="10"%s>'
                          % (id_, esc(label), ster, id_, veld, req))
            if opties:
                regels.append('          <p class="formulier__hint">%s</p>' % esc(opties))
        elif soort == "bedrijf":
            # Zoekveld "Zoek je bedrijf" (assets/js/formulier.js); opties = {veld: kolom} om lege velden in te vullen,
            # met eventueel "_hint" als eigen uitleg onder het veld
            opties = dict(opties or {})
            # "_hint" is HTML (de standaardtekst bevat een link), dus niet escapen
            hint = opties.pop("_hint", 'Staat je bedrijf of organisatie in onze bedrijvengids? Kies het hier, dan komt '
                                       'je evenement ook op je bedrijfspagina. Staat het er nog niet in? <a href="../bedrijf-aanmelden/" target="_blank" '
                                       'rel="noopener">Meld het dan eerst gratis aan</a> en kies het daarna hier. Ben je geen bedrijf of organisatie, '
                                       'laat dit veld dan leeg.')
            regels += ['          <div class="bedrijfzoeker" data-bedrijfzoeker data-vullen="%s">' % esc(json.dumps(opties)),
                       '            <label for="%s">%s</label>' % (id_, esc(label)),
                       '            <div class="bedrijfzoeker__zoek"><input id="%s" type="search" autocomplete="off" role="combobox" '
                       'aria-autocomplete="list" aria-expanded="false" aria-controls="%s-lijst" placeholder="Typ de naam, bijvoorbeeld Doornroosje"></div>'
                       % (id_, id_),
                       '            <ul class="bedrijfzoeker__lijst" id="%s-lijst" role="listbox" hidden></ul>' % id_,
                       '            <div class="bedrijfzoeker__gekozen" hidden><span>Gekozen: <strong></strong> '
                       '<span class="bedrijfzoeker__regel"></span></span><button type="button" class="link">Ander bedrijf kiezen</button></div>',
                       '            <p class="formulier__hint">%s</p>' % hint,
                       '            <input type="hidden" name="%s" value="">' % veld,
                       '          </div>']
        elif soort == "fotobron":
            # Verplicht bijschrift bij de foto: één keuze, niets vooraf gekozen. Bij de laatste keuze (fotocredits)
            # moet er een naam bij; formulier.js toont dat veld en zet het bijschrift in het verborgen veld (veld).
            regels.append('          <fieldset class="formulier__keuzes" data-fotobron><legend>%s%s</legend>' % (esc(label), ster))
            regels += ['            <label><input type="radio" name="fotobron" value="%s"%s> %s</label>' % (esc(o), req, esc(o)) for o in opties]
            regels.append("          </fieldset>")
            regels.append('          <div class="formulier__fotocredit" data-fotocredit hidden>'
                          '<label for="%s-credit">Naam van de fotograaf of bron%s</label>'
                          '<input id="%s-credit" name="fotocredit" type="text" autocomplete="off" placeholder="Bijvoorbeeld Jan Jansen"></div>'
                          % (id_, ster, id_))
            regels.append('          <input type="hidden" name="%s" value="">' % veld)
        elif soort == "verborgen":
            regels.append('          <input type="hidden" name="%s" value="">' % veld)
        elif soort == "bestand":
            regels.append('          <label for="%s">%s%s</label>\n          <input id="%s" name="%s" type="file" accept="image/jpeg,image/png,image/webp"%s>'
                          % (id_, esc(label), ster, id_, veld, req))
            if opties:
                regels.append('          <p class="formulier__hint">%s</p>' % esc(opties))
        elif soort == "fotos":
            # Meerdere foto's tegelijk kiezen (formulier.js: de eerste wordt de hoofdfoto, hooguit data-max)
            regels.append('          <label for="%s">%s%s</label>\n          <input id="%s" name="%s" type="file" accept="image/jpeg,image/png,image/webp" multiple data-max="%d"%s>'
                          % (id_, esc(label), ster, id_, veld, MAX_BEDRIJFSFOTOS, req))
            if opties:
                regels.append('          <p class="formulier__hint">%s</p>' % esc(opties))
        elif soort == "tekst":
            regels.append('          <label for="%s">%s%s</label>\n          <textarea id="%s" name="%s" rows="6"%s></textarea>'
                          % (id_, esc(label), ster, id_, veld, req))
        else:
            auto = {"email": "email", "tel": "tel", "url": "url"}.get(soort, "off" if opties else "on")
            lijst = ' list="%s-lijst"' % id_ if opties else ""
            regels.append('          <label for="%s">%s%s</label>\n          <input id="%s" name="%s" type="%s" autocomplete="%s"%s%s>'
                          % (id_, esc(label), ster, id_, veld, soort, auto, lijst, req))
            if opties:
                regels.append('          <datalist id="%s-lijst">%s</datalist>' % (id_, "".join('<option value="%s">' % esc(o) for o in opties)))
    if turnstile_html():
        regels.append("          " + turnstile_html())
    regels.append('          <p class="formulier__melding" role="status" hidden></p>')
    regels.append('          <button class="knop" type="submit">%s</button>' % esc(knop))
    regels.append("        </form>")
    return "\n".join(regels)


# Toegevoegd aan artikel 11 (Privacy): wat er met formuliergegevens gebeurt (zie tools/google-formulier/Code.gs)
PRIVACY_FORMULIEREN = [
    "11.4 Gegevens die je via een formulier op deze website instuurt, zoals een contactbericht of de aanmelding van een "
    "evenement, bedrijf of partnerschap, bewaren we in een beveiligde omgeving bij Google. We gebruiken ze alleen om je "
    "bericht of aanmelding te behandelen en om contact met je op te nemen. Na drie maanden verwijderen we deze gegevens, "
    "inclusief meegestuurde foto's.",
    "11.5 Gegevens die je instuurt om te publiceren, zoals de naam, omschrijving, datum, locatie en foto van een evenement "
    "en het adres, de website, het e-mailadres en het telefoonnummer voor bezoekers, staan op de website zolang de "
    "vermelding online staat. Je eigen naam, e-mailadres en telefoonnummer als contactpersoon publiceren we niet. Bij het "
    "redigeren van teksten kan de redactie gebruikmaken van een AI-dienst; daarbij delen we alleen de gegevens die voor "
    "publicatie bedoeld zijn.",
    "11.6 Wil je dat we je gegevens eerder verwijderen, of dat we een vermelding offline halen? Mail dan naar %s." % EMAIL,
]


# Toegevoegd bij de nieuwe pakketten (okt 2026); de rest van de voorwaarden komt letterlijk uit WordPress
AV_PAKKETTEN = [
    "13.1 Dit artikel geldt voor vermeldingen, advertenties, artikelen en pakketten die bedrijven en organisaties "
    "bij Nijmegenonline.nl afnemen, zoals Uitgelicht, Partner en Hoofdpartner. Waar dit artikel afwijkt van de "
    "artikelen hiervoor, geldt dit artikel.",
    "13.2 Prijzen voor zakelijke klanten zijn exclusief btw. Een pakket wordt per jaar vooraf gefactureerd. "
    "Uitgelicht kan ook per maand worden betaald; dan wordt elke maand vooraf gefactureerd.",
    "13.3 Een pakket loopt twaalf maanden vanaf de dag waarop de vermelding online staat. Daarna wordt het "
    "steeds met twaalf maanden verlengd, tenzij de klant uiterlijk een maand voor de einddatum per e-mail "
    "opzegt. Nijmegenonline.nl stuurt uiterlijk dertig dagen voor de verlenging een herinnering.",
    "13.4 Een prijswijziging voor de volgende periode maakt Nijmegenonline.nl minstens twee maanden voor de "
    "einddatum bekend. Een introductieprijs geldt alleen zolang dat bij het aanbod is vermeld.",
    "13.5 Nijmegenonline.nl publiceert de vermelding binnen tien werkdagen nadat de gegevens en de betaling "
    "binnen zijn. Teksten worden door de redactie geschreven of geredigeerd; de klant ziet ze voor publicatie "
    "en kan correcties doorgeven.",
    "13.6 Betaalde artikelen, vermeldingen en banners krijgen een label waaraan lezers zien dat het om betaalde "
    "inhoud gaat. Links daarin zijn gemarkeerd als gesponsord (rel=\"sponsored\"). Nijmegenonline.nl verkoopt "
    "geen links voor zoekmachines.",
    "13.7 Per categorie in de bedrijvengids zijn er maximaal drie uitgelichte plekken, tenzij op de site anders is "
    "vermeld. De volgorde van uitgelichte bedrijven wisselt.",
    "13.8 Nijmegenonline.nl belooft geen aantal bezoekers, kliks, klanten of posities in zoekmachines. Overzichten "
    "van weergaven en kliks komen uit Google Analytics en zijn een indicatie.",
    "13.9 Nijmegenonline.nl mag inhoud weigeren of verwijderen die misleidend, onrechtmatig of in strijd met de "
    "goede smaak is, of die niet past bij een site over Nijmegen en omgeving.",
    "13.10 Na afloop of opzegging van een pakket blijft het bedrijf gratis in de bedrijvengids staan, zonder de "
    "extra's van het pakket. Wil de klant helemaal uit de gids, dan kan dat met een mail.",
    "13.11 Afspraken die voor de invoering van deze pakketten zijn gemaakt, blijven gelden tot hun einddatum.",
]


def algemene_voorwaarden(tekst, meta):
    """De voorwaarden letterlijk overgenomen; alleen de opmaak is anders (artikel = kop, lid = alinea)."""
    tekst = re.sub(r"\[/?[a-z_]+[^\]]*\]|<!--.*?-->", "", tekst, flags=re.S)
    voor, _, adres = tekst.partition("Adresgegevens")
    delen = []
    for blok in re.findall(r"<p>(.*?)</p>", voor, re.S):
        regels = [html.unescape(x).strip() for x in re.split(r"<br\s*/?>", blok) if x.strip()]
        for regel in regels:
            if re.match(r"Artikel \d+\.", regel):
                delen.append("        <h2>%s</h2>" % esc(regel))
            else:
                regel = re.sub(r"^(\d+\.\d+)(?=\S)", r"\1 ", regel)
                delen.append("        <p>%s</p>" % esc(regel))
                if regel.startswith("11.3 "):
                    delen += ["        <p>%s</p>" % esc(x) for x in PRIVACY_FORMULIEREN]
    delen.append("        <h2>Artikel 13. Vermeldingen en advertentiepakketten</h2>")
    delen += ["        <p>%s</p>" % esc(x) for x in AV_PAKKETTEN]
    adres = [html.unescape(x).strip() for x in re.split(r"<br\s*/?>|</?p>", adres) if x.strip()]
    delen.append("        <h2>Adresgegevens</h2>\n        <p>%s</p>" % "<br>".join(esc(x) for x in adres))
    inhoud = "        <h1>Algemene voorwaarden</h1>\n" + "\n".join(delen)
    return pagina("Algemene voorwaarden", meta.get("rank_math_description", ""), "algemene-voorwaarden", "Algemene voorwaarden", inhoud)


# Zie het verdienmodel (Claude Doc "Verdienmodel NijmegenOnline"); prijzen per jaar, excl. btw
BEDRIJF_PAKKETTEN = [
    ("gratis", "Gratis: eigen pagina met adres, kaart, openingstijden, een korte tekst en één foto"),
    ("uitgelicht", "Uitgelicht (€25 per maand, of €249 per jaar en 2 maanden gratis): bovenaan je categorie, met logo, foto's en een actieknop"),
    ("partner", "Partner (€449 per jaar): Uitgelicht, plus een banner in je branche, een artikel en de nieuwsbrief"),
]


# Hoeveel foto's een bedrijf in één keer kan meesturen (Code.gs neemt er niet meer aan)
MAX_BEDRIJFSFOTOS = 5
# Toestemming voor foto's in artikelen (fotoplan, akkoord Frans 3-11-2026): de meegestuurde foto's, en los daarvan
# de foto's op de eigen website of social media. Code.gs zet de aangevinkte keuzes in de kolom "Foto's ook in artikelen".
FOTOGEBRUIK = ["Jullie mogen mijn foto's ook gebruiken in artikelen op NijmegenOnline, met mijn bedrijfsnaam als fotocredit. "
               "Ik heb de rechten op deze foto's.",
               "Jullie mogen ook foto's van mijn website of social media gebruiken, met mijn bedrijfsnaam als fotocredit."]


# Toestemming voor de zakelijke nieuwsbrief in MailerLite (verzoek Frans 13-11-2026). Vrijwillig en niet vooraf
# aangevinkt. Code.gs zet het e-mailadres van de contactpersoon bij akkoord in de zakelijke groep (zie MAILERLITE daar).
# Pas je de tekst aan, pas hem dan ook in Code.gs aan (NIEUWSBRIEF_TOESTEMMING) en zet daar een nieuwe versie.
ZAKELIJK_NIEUWSBRIEF = ("Ja, stuur mij de zakelijke nieuwsbrief van NijmegenOnline op het e-mailadres hierboven, "
                        "met nieuws, tips en acties voor ondernemers in Nijmegen.")
ZAKELIJK_NIEUWSBRIEF_UITLEG = ("Niet verplicht: je aanmelding werkt ook zonder. Afmelden kan altijd met één klik onderaan elke "
                               'nieuwsbrief. Lees meer in onze <a href="%s/privacy-policy/" target="_blank" rel="noopener">privacyverklaring</a>.' % SITE)


# Laatste keuze in "Soort bedrijf" voor wie zijn soort niet in de lijst ziet
ANDERS_CATEGORIE = "Staat er niet tussen (noem het in de omschrijving)"


def bedrijf_aanmelden(categorieen):
    inhoud = """        <h1>Bedrijf aanmelden</h1>
        <p class="pagina__intro">Zet je bedrijf in de bedrijvengids van NijmegenOnline. Vul het formulier in, dan maken we je vermelding aan en nemen we contact met je op.</p>
        <p>Meer opvallen, bijvoorbeeld met een banner of artikelen over je bedrijf? Bekijk de mogelijkheden bij <a href="{site}/adverteren-bij-nijmegenonline/">adverteren</a>.</p>
{formulier}""".format(site=SITE, formulier=formulier("bedrijf", "Aanmelding bedrijvengids NijmegenOnline", [
        ("vermelding", "", "verborgen", False, None),
        ("bedrijf", "Naam van het bedrijf", "text", True, None),
        # Keuzelijst (select) i.p.v. invoerveld met datalist: één klik toont alle soorten (verzoek Frans 11-11-2026)
        ("categorie", "Soort bedrijf", "lijst", True, categorieen + [ANDERS_CATEGORIE]),
        ("adres", "Straat en huisnummer", "text", True, None),
        ("postcode", "Postcode", "postcode", True, None),
        ("plaats", "Plaats", "text", True, None),
        ("land", "Land", "land", True, ["Nederland", "Duitsland"]),
        ("site", "Website", "url", False, None),
        ("telefoon", "Telefoonnummer", "tel", True, None),
        ("bedrijfsmail", "E-mailadres van het bedrijf", "email", False, None),
        ("openingstijden", "Openingstijden", "tekst", False, None),
        ("omschrijving", "Korte omschrijving van het bedrijf", "tekst", True, None),
        ("foto", "Logo en foto's", "fotos", False,
         "Kies er tot %d tegelijk. De eerste wordt je hoofdfoto. Bij een gratis vermelding staat die op je pagina; "
         "bij Uitgelicht en Partner komen alle foto's in een fotoreeks. JPG, PNG of WebP, maximaal 10 MB per foto." % MAX_BEDRIJFSFOTOS),
        ("fotogebruik", "Foto's in artikelen", "keuzes", False, FOTOGEBRUIK),
        ("naam", "Je naam (contactpersoon)", "text", True, None),
        ("email", "Je e-mailadres", "email", True, None),
        ("pakket", "Hoe wil je in de gids staan?", "keuze", True, BEDRIJF_PAKKETTEN),
        ("nieuwsbrief", "Zakelijke nieuwsbrief", "vinkje", False, (ZAKELIJK_NIEUWSBRIEF, ZAKELIJK_NIEUWSBRIEF_UITLEG)),
        FOTOVERKLARING_VELD], "Aanmelden",
        "Bedankt! De redactie heeft je aanmelding ontvangen en bekijkt die zo snel mogelijk. Soms passen we de tekst wat aan, "
        "zodat die goed op de website past. Je krijgt een e-mail zodra je bedrijf in de bedrijvengids staat, of als we het niet kunnen plaatsen."))
    return pagina("Bedrijf aanmelden", "Zet je bedrijf in de bedrijvengids van NijmegenOnline: vul het formulier in en wij maken je vermelding aan.",
                  "bedrijf-aanmelden", "Bedrijf aanmelden", inhoud)


def evenement_aanmelden():
    inhoud = """        <h1>Evenement aanmelden</h1>
        <p class="pagina__intro">Organiseer je een evenement in Nijmegen of de regio? Zet het gratis in de agenda van NijmegenOnline, zodat iedereen die op zoek is naar iets leuks te doen het kan vinden.</p>
        <h2>Zo werkt het</h2>
        <ul>
          <li>Vul het formulier zo volledig mogelijk in. Hoe meer we weten, hoe beter we je evenement kunnen laten zien.</li>
          <li>Voeg een foto van het evenement toe en geef aan van wie die is: je eigen foto, een rechtenvrije afbeelding of een foto van een fotograaf (dan vermelden we de naam). Zonder foto kunnen we het helaas niet plaatsen.</li>
          <li>Onze redactie bekijkt elke aanmelding. Soms schaven we de tekst wat bij, zodat die goed op de website past.</li>
          <li>Je krijgt een e-mail zodra je evenement online staat, of als we het niet kunnen plaatsen.</li>
        </ul>
        <h2>Meer aandacht voor je evenement?</h2>
        <p>Een gratis aanmelding komt in de agenda, met je website, e-mailadres en telefoonnummer als je die invult. Je evenement wordt dan niet uitgelicht in onze wekelijkse nieuwsbrief, op social media en op onze websites. Wil je die extra aandacht wel? Mail naar <a href="mailto:{email}">{email}</a> en vraag naar de mogelijkheden, of bekijk de <a href="{site}/adverteren-bij-nijmegenonline/">pakketten</a>.</p>
        <h2>Je evenement</h2>
{formulier}""".format(email=EMAIL, site=SITE, formulier=formulier("evenement", "Evenement aangemeld via NijmegenOnline", [
        ("kop", "Organisator", "kop", False, None),
        ("bedrijf", "Zoek je bedrijf of organisatie", "bedrijf", False,
         {"locatie": "naam", "adres": "adres", "postcode": "postcode", "plaats": "plaats", "site": "site"}),
        ("kop", "Het evenement", "kop", False, None),
        ("titel", "Naam van het evenement", "text", True, None),
        (("datum", "starttijd"), ("Begindatum", "Begintijd"), "datumtijd", True, None),
        (("einddatum", "eindtijd"), ("Einddatum", "Eindtijd"), "datumtijd", True, None),
        ("omschrijving", "Omschrijving van het evenement", "tekst", True, None),
        ("kop", "Soort en toegang", "kop", False, "Hiermee vinden bezoekers je evenement via de filters in de agenda."),
        ("soort", "Soort evenement", "lijst", True, evenement_indeling.SOORTEN),
        ("toegang", "Toegang", "radio", True, [("gratis", "Gratis"), ("vrije gift", "Vrije gift"), ("betaald", "Betaald")]),
        ("prijs", "Prijs vanaf (in euro per persoon)", "prijs", False, "Alleen bij betaald: de laagste prijs voor een volwassene, bijvoorbeeld 12,50."),
        ("kenmerken", "Wat geldt er nog meer?", "keuzes", False, list(evenement_indeling.KENMERKEN.values())),
        ("kop", "Locatie", "kop", False, None),
        ("locatie", "Naam van de locatie", "text", True, None),
        ("adres", "Straat en huisnummer", "text", True, None),
        ("postcode", "Postcode", "postcode", True, None),
        ("plaats", "Plaats", "text", True, None),
        ("kop", "Contactgegevens voor bezoekers", "kop", False, "Deze gegevens komen bij het evenement op de website."),
        ("site", "Website", "url", False, None),
        ("evenementmail", "E-mailadres", "email", False, None),
        ("evenementtelefoon", "Telefoonnummer", "tel", False, None),
        ("kop", "Foto", "kop", False, None),
        ("foto", "Foto van het evenement", "bestand", True, "Een foto die we mogen gebruiken, liefst liggend. JPG, PNG of WebP, maximaal 10 MB."),
        ("bijschrift", "Bijschrift bij de foto", "fotobron", True, FOTOBRONNEN),
        ("kop", "Jouw gegevens", "kop", False, "Deze gegevens komen niet op de website. We gebruiken ze alleen als we nog vragen hebben over je aanmelding."),
        ("naam", "Je naam", "text", True, None),
        ("email", "Je e-mailadres", "email", True, None),
        ("telefoon", "Je telefoonnummer", "tel", True, None),
        ("notitie", "Opmerking voor de redactie", "tekst", False, None),
        FOTOVERKLARING_VELD], "Evenement aanmelden",
        "Bedankt! De redactie heeft je evenement ontvangen en bekijkt het zo snel mogelijk. Soms passen we de tekst wat aan, "
        "zodat die goed op de website past. Je krijgt een e-mail zodra je evenement online staat, of als we het niet kunnen plaatsen."))
    return pagina("Evenement aanmelden", "Organiseer je een evenement in Nijmegen of omgeving? Meld het gratis aan voor de agenda van NijmegenOnline.",
                  "evenement-aanmelden", '<a href="../nijmegen-evenementen-overzicht/">Agenda</a> › Evenement aanmelden', inhoud)


def nieuws_insturen():
    inhoud = """        <h1>Nieuws insturen</h1>
        <p class="pagina__intro">Heb je nieuws uit Nijmegen of de regio? Een persbericht, een opening, een mijlpaal van je vereniging of een tip voor de redactie? Stuur het hier in.</p>
        <h2>Zo werkt het</h2>
        <ul>
          <li>Vul de kop en je bericht in. Een persbericht kun je er gewoon in plakken.</li>
          <li>Een foto maakt je bericht sterker. Geef aan van wie de foto is, dan zetten we dat erbij.</li>
          <li>De redactie bekijkt elk bericht en schrijft het waar nodig in eigen woorden, zodat het goed op de website past.</li>
          <li>Je krijgt een e-mail met de link zodra je bericht online staat.</li>
        </ul>
        <p>Gaat het om een evenement? <a href="../evenement-aanmelden/">Meld het aan voor de agenda</a>, dan komt het met datum en locatie in de agenda. Promotionele berichten van bedrijven plaatsen we kosteloos voor <a href="../adverteren-bij-nijmegenonline/">klanten</a>.</p>
        <h2>Je bericht</h2>
{formulier}""".format(formulier=formulier("nieuws", "Nieuws ingestuurd via NijmegenOnline", [
        ("titel", "Kop of onderwerp", "text", True, None),
        ("omschrijving", "Je bericht", "tekst", True, None),
        ("bedrijf", "Gaat het over een bedrijf of organisatie uit de bedrijvengids?", "bedrijf", False,
         {"_hint": "Kies het hier, dan komt het bericht ook op de bedrijfspagina. Gaat het niet over een bedrijf of organisatie, "
                   "laat dit veld dan leeg."}),
        ("kop", "Foto", "kop", False, None),
        ("foto", "Foto bij het bericht (optioneel)", "bestand", False, "Een foto die we mogen gebruiken, liefst liggend. JPG, PNG of WebP, maximaal 10 MB."),
        ("bijschrift", "Van wie is de foto?", "fotobron", False, FOTOBRONNEN),
        ("kop", "Contactgegevens voor bezoekers", "kop", False, "Optioneel. Deze gegevens komen onder het bericht op de website."),
        ("site", "Website", "url", False, None),
        ("nieuwsmail", "E-mailadres", "email", False, None),
        ("nieuwstelefoon", "Telefoonnummer", "tel", False, None),
        ("kop", "Jouw gegevens", "kop", False, "Deze gegevens komen niet op de website. We gebruiken ze alleen als we nog vragen hebben over je bericht."),
        ("naam", "Je naam", "text", True, None),
        ("email", "Je e-mailadres", "email", True, None),
        FOTOVERKLARING_VELD], "Bericht insturen",
        "Bedankt! De redactie heeft je bericht ontvangen en bekijkt het zo snel mogelijk. Je krijgt een e-mail zodra het online staat, "
        "of als we het niet kunnen plaatsen."))
    return pagina("Nieuws insturen", "Heb je nieuws uit Nijmegen of omgeving? Stuur je bericht of persbericht in bij de redactie van NijmegenOnline.",
                  "nieuws-insturen", '<a href="../aanmelden/">Aanmelden</a> › Nieuws insturen', inhoud)


# Keuzes op /aanmelden/: (adres, label, titel, uitleg, knop)
AANMELDEN = [
    ("evenement-aanmelden", "Agenda", "Evenement aanmelden", "Organiseer je een concert, markt, voorstelling of workshop? "
     "Zet het gratis in de agenda van NijmegenOnline.", "Evenement aanmelden"),
    ("nieuws-insturen", "Nieuws", "Nieuws insturen", "Een persbericht, een opening of een tip voor de redactie? "
     "Stuur je bericht in, wij maken er een nieuwsbericht van.", "Nieuws insturen"),
    ("bedrijf-aanmelden", "Bedrijvengids", "Bedrijf aanmelden", "Zet je bedrijf, winkel, praktijk of vereniging gratis "
     "in de bedrijvengids van Nijmegen.", "Bedrijf aanmelden"),
    ("vacature-plaatsen", "Vacatures", "Vacature plaatsen", "Zoek je personeel in Nijmegen of omgeving? "
     "Plaats je vacature gratis, ook zichtbaar in Google for Jobs.", "Vacature plaatsen"),
]


def aanmelden():
    kaarten = "\n".join(
        '          <div class="kaart"><a href="../%s/"><span class="label">%s</span><h3>%s</h3><p>%s</p>'
        '<span class="kaart__knop">%s</span></a></div>' % (pad, esc(label), esc(titel), esc(uitleg), esc(knop))
        for pad, label, titel, uitleg, knop in AANMELDEN)
    inhoud = """        <h1>Aanmelden bij NijmegenOnline</h1>
        <p class="pagina__intro">Wil je iets op NijmegenOnline zetten? Kies hieronder wat je wilt aanmelden. Alles is gratis en de redactie bekijkt elke aanmelding voordat die online komt.</p>
        <div class="raster aanmelden">
{kaarten}
        </div>
        <h2>Meer aandacht?</h2>
        <p>Wil je dat je evenement, bedrijf of bericht extra opvalt, bijvoorbeeld in onze wekelijkse nieuwsbrief, op social media of met een banner? Bekijk de mogelijkheden bij <a href="../adverteren-bij-nijmegenonline/">adverteren</a>.</p>
        <p>Iets anders? <a href="../kom-in-contact/">Neem contact op</a> met de redactie.</p>""".format(kaarten=kaarten)
    return pagina("Aanmelden", "Meld je evenement aan, stuur nieuws in of zet je bedrijf of vacature op NijmegenOnline. Alles op één plek.",
                  "aanmelden", "Aanmelden", inhoud, zijbalk=False)


def kom_in_contact(meta):
    inhoud = """        <h1>Kom in contact</h1>
        <p class="pagina__intro">Wil je adverteren, een persbericht sturen of je evenement aanmelden? Of heb je een vraag of tip voor de redactie? We horen graag van je.</p>
        <ul class="contactgegevens">
          <li><span>Telefoon</span><a href="tel:+31850047701">{tel}</a></li>
          <li><span>E-mail</span><a href="mailto:{email}">{email}</a></li>
          <li><span>KvK</span>82473897</li>
        </ul>
        <p class="pagina__let-op"><strong>Let op:</strong> wij zijn niet de <a href="https://www.nijmegen.nl/" target="_blank" rel="noopener">Gemeente Nijmegen</a> of de <a href="https://www.politie.nl/" target="_blank" rel="noopener">politie</a>.</p>
        <h2>Laat een bericht achter</h2>
{formulier}
        <h2>Agenda- en nieuwsberichten</h2>
        <ul>
          <li>Een evenement in de regio aankondigen? <a href="{site}/evenement-aanmelden/">Meld je evenement aan</a>.</li>
          <li>Cursussen, workshops en opleidingen kondig je gratis aan als je <a href="{site}/adverteren-bij-nijmegenonline/">klant</a> bent.</li>
          <li>Promotionele berichten van bedrijven plaatsen we kosteloos voor klanten. Neem contact op over de <a href="{site}/adverteren-bij-nijmegenonline/">mogelijkheden</a>.</li>
          <li>Stuur je tekst in de e-mail of als Word-bijlage, liever niet als pdf.</li>
          <li>Stuur foto's en flyers mee als .jpg of .gif, niet als pdf en niet in een Word-document.</li>
        </ul>
        <h2>E-mail</h2>
        <ul>
          <li>Zet in elk geval het onderwerp, je naam en je telefoonnummer in de e-mail, zodat we je bericht kunnen controleren.</li>
          <li>Anonieme berichten, zonder contactgegevens in de e-mail, behandelen we niet.</li>
        </ul>
        <h2>Adverteren: promoot je winkel, bedrijf, praktijk of stichting</h2>
        <p>NijmegenOnline is al ruim 22 jaar een van de meest bezochte informatie- en uitgaanssites in de regio. Met onze pakketten promoten we je bedrijf, zaak, winkel, stichting of club het hele jaar door. <a href="{site}/adverteren-bij-nijmegenonline/">Bekijk de mogelijkheden</a>.</p>
        <h2>Foto laten verwijderen</h2>
        <p>Sta je ergens op onze site op een foto en wil je dat niet? Mail dan naar <a href="mailto:{email}">{email}</a>, dan halen we de foto zo snel mogelijk weg. We houden ons aan de regels van de Autoriteit Persoonsgegevens.</p>
        <div class="partner-slider" data-plaatsing="blog"></div>""".format(
        tel=TELEFOON, email=EMAIL, site=SITE, formulier=formulier("contact", "Bericht via NijmegenOnline: kom in contact", [
            ("naam", "Je naam", "text", True, None),
            ("email", "Je e-mailadres", "email", True, None),
            ("telefoon", "Je telefoonnummer", "tel", False, None),
            ("onderwerp", "Onderwerp", "text", False, None),
            ("bericht", "Je bericht", "tekst", True, None)]))
    return pagina("Kom in contact", meta.get("rank_math_description", ""), "kom-in-contact", "Kom in contact", inhoud)


def adverteren(meta, root="../"):
    # De oude mediakit (2025) noemt de oude prijzen; die linken we pas weer als er een nieuwe is
    kop_ = "".join("<th scope=\"col\">%s<span>&euro; %s per jaar%s</span></th>"
                   % (n, p, "<br>%s" % t if t else "") for n, p, t in PAKKETTEN)
    rijen = []
    for naam, waarden in KENMERKEN:
        cellen = "".join('<td>%s</td>' % ({"ja": '<span class="pakket-ja" aria-label="ja">&#10003;</span>',
                                           "nee": '<span class="pakket-nee" aria-label="nee">&ndash;</span>'}.get(w, w)) for w in waarden)
        rijen.append("            <tr><th scope=\"row\">%s</th>%s</tr>" % (esc(naam), cellen))
    losse = "\n".join("            <tr><th scope=\"row\">%s</th><td>%s</td></tr>" % (esc(w), p) for w, p in LOSSE)
    inhoud = """        <header class="adverteren-hero">
          <p class="gidslabel">Adverteren</p>
          <h1>Gevonden worden in Nijmegen</h1>
          <p>Elk bedrijf in Nijmegen en omgeving staat gratis in onze bedrijvengids. Wil je meer opvallen? Dat kan al vanaf &euro; 25 per maand, of &euro; 249 per jaar en dan krijg je 2 maanden gratis.</p>
          <p><a class="knop" href="#partner-worden">Meld je aan</a></p>
        </header>
        <h2>Wat levert het je op?</h2>
        <ul>
          <li><strong>Gevonden worden door mensen die nu zoeken.</strong> Wie bij ons een restaurant, kapper of uitje zoekt, heeft een concrete vraag. Met Uitgelicht sta je bovenaan je categorie, waar ze als eerste kijken. Lees <a href="{site}/lokaal-gevonden-worden-in-nijmegen/">waarom lokaal gevonden worden nu lastiger is</a>.</li>
          <li><strong>Opvallen tussen honderden anderen.</strong> In de bedrijvengids staan bijna 3.000 bedrijven. Met foto's, je logo en een eigen knop (reserveren, afspraak maken) val je op. Per categorie zijn er maar drie plekken.</li>
          <li><strong>Zelf zien wat het doet.</strong> Je krijgt een overzicht van hoe vaak je bekeken bent en hoe vaak mensen doorklikten naar je website, telefoon of route. Lees <a href="{site}/uitgelicht-of-partner-op-nijmegenonline-wat-levert-het-op/">wat Uitgelicht en Partner je opleveren</a>.</li>
        </ul>
        <p>Liever eerst gratis beginnen? <a href="{site}/gratis-meer-uit-je-vermelding-op-nijmegenonline/">Zo haal je gratis meer uit je vermelding</a>.</p>
        <!-- bereik -->
{bereik}        <!-- /bereik -->
        <h2>Zo werkt het</h2>
        <ul>
          <li><strong>Gratis</strong>: je bedrijf staat in de bedrijvengids met adres, kaart, openingstijden en een korte tekst. Klopt er iets niet? Laat het ons weten, dan passen we het aan.</li>
          <li><strong>Uitgelicht</strong>: je staat bovenaan je categorie, met foto's, je logo, een actieknop en een uitgebreide tekst die wij voor je schrijven. Per categorie zijn er maximaal drie uitgelichte plekken.</li>
          <li><strong>Partner</strong>: alles van Uitgelicht, plus een banner in je eigen branche, een artikel over je bedrijf en twee keer een plek in de nieuwsbrief.</li>
          <li><strong>Hoofdpartner</strong>: je banner op de hele site, drie artikelen, je logo in elke nieuwsbrief en je naam bij een categorie- of themapagina.</li>
        </ul>
        <h2>Onze pakketten</h2>
        <div class="pakketten">
          <table>
            <thead><tr><td></td>{kop}</tr></thead>
            <tbody>
{rijen}
            </tbody>
          </table>
        </div>
        <p>Prijzen per jaar, exclusief btw. Een pakket loopt twaalf maanden en wordt daarna steeds met een jaar verlengd. Opzeggen kan tot een maand voor de einddatum, met een mail. Zie <a href="{site}/algemene-voorwaarden/">artikel 13 van de algemene voorwaarden</a>.</p>
        <h2>Losse mogelijkheden</h2>
        <div class="pakketten">
          <table>
            <thead><tr><td></td><th scope="col">Prijs<span>excl. btw</span></th></tr></thead>
            <tbody>
{losse}
            </tbody>
          </table>
        </div>
        <h2>Wat je van ons mag verwachten</h2>
        <ul>
          <li>Je pagina staat binnen tien werkdagen online nadat we je gegevens en betaling hebben.</li>
          <li>We schrijven je tekst en houden je pagina actueel. Je ziet alles voordat het online gaat.</li>
          <li>Je krijgt een overzicht van hoe vaak je pagina is bekeken en hoe vaak er is geklikt op je website, telefoonnummer en route.</li>
          <li>Betaalde artikelen en vermeldingen herken je aan een label, en links daarin zijn gemarkeerd als gesponsord. Zo blijft NijmegenOnline betrouwbaar voor lezers en voor Google, en daar heb jij ook wat aan.</li>
          <li>Een vast aantal bezoekers of klanten beloven we niet. Wat we beloven, is wat we zelf in de hand hebben: je plek, je pagina en de aandacht in onze kanalen.</li>
        </ul>
        <h2>Met deze partners werken we al samen</h2>
        <div class="partner-slider" data-plaatsing="blog"></div>
        <h2 id="partner-worden">Meld je aan</h2>
        <p>Laat je gegevens achter, dan nemen we contact met je op. Bellen mag ook: <a href="tel:+31850047701">{tel}</a>.</p>
{formulier}""".format(kop=kop_, rijen="\n".join(rijen), losse=losse, site=SITE, tel=TELEFOON, bereik=bereik.blok(root),
                      formulier=formulier("partner", "Aanmelding partner NijmegenOnline", [
                          ("naam", "Je naam", "text", True, None),
                          ("bedrijf", "Bedrijfsnaam", "text", True, None),
                          ("email", "E-mailadres", "email", True, None),
                          ("telefoon", "Telefoonnummer", "tel", True, None),
                          ("pakket", "Waar heb je interesse in? (meerdere antwoorden mogelijk)", "keuzes", False,
                           [n for n, _, _ in PAKKETTEN[1:]] + ["Een losse mogelijkheid"]),
                          ("bericht", "Toelichting of vraag", "tekst", False, None)], "Verzenden"))
    return pagina("Adverteren bij NijmegenOnline", meta.get("rank_math_description", ""), "adverteren-bij-nijmegenonline",
                  "Adverteren", inhoud, zijbalk=False, afbeelding=UPLOADS + "2024/11/nijmegen-bereik-cijfers.png")


def wat_kost(titel, tekst, meta, fotos):
    # Alles vanaf de eerste kop; de herhaalde "bekijk de prijzen"-knoppen en de vaste voettekst gaan eruit
    tekst = re.sub(r'\[button text="BEKIJK HIER de prijzen van NijmegenOnline"[^\]]*\]', "", tekst)
    inhoud = opgemaakt(tekst, fotos, "../")
    inhoud = re.sub(r"<h2>(<strong>)?Vergelijking met andere adverteerders(</strong>)?</h2>", "", inhoud, count=1)
    inhoud = inhoud.replace("<h2>ADVERTEREN BIJ DE GELDERLANDER</h2>", "<h2>Adverteren bij de Gelderlander</h2>")
    inhoud = inhoud.replace("<h2>Adverteren bij IN DE BUURT NIJMEGEN</h2>", "<h2>Adverteren bij Indebuurt Nijmegen</h2>")
    # Links naar de prijslijsten van anderen: geen reclame voor hen
    inhoud = re.sub(r'(<a href="https://(?:www\.dpgmediagroup|go\.dpgmediagroup)[^"]*" target="_blank") rel="noopener"', r'\1 rel="nofollow noopener"', inhoud)
    inhoud = ("        <h1>%s</h1>\n%s\n        <p class=\"gids-cta\"><a class=\"knop\" href=\"%s/adverteren-bij-nijmegenonline/\">Bekijk de pakketten van NijmegenOnline</a></p>"
              % ("Vergelijking met andere adverteerders", inhoud, SITE))
    return pagina(titel.rstrip("?") + "?", meta.get("rank_math_description", ""), "wat-kost-adverteren-bij-anderen",
                  '<a href="../adverteren-bij-nijmegenonline/">Adverteren</a> › Vergelijking', inhoud)


def vacature(slug, functie, open_, tekst, meta, fotos):
    # De vacaturetekst staat tussen de scheidingslijn en de knop "Terug naar vacatures"
    deel = tekst.split("[divider", 1)[-1]
    deel = deel.split('[button text="Terug naar vacatures"')[0]
    inhoud = opgemaakt("[divider" + deel, fotos, "../../")
    inhoud = re.sub(r"^\s*<h2>.*?</h2>\n", "", inhoud, count=1, flags=re.S)  # oude titel met "(reeds ingevuld)"
    kopje = ['        <p class="gidslabel">Vacature</p>', "        <h1>Vacature %s</h1>" % esc(functie[0].lower() + functie[1:])]
    if not open_:
        kopje.append('        <p class="afgelopen">Deze vacature is ingevuld. <a href="../">Bekijk de andere vacatures</a>.</p>')
    else:
        kopje.append('        <p class="gids-cta"><a class="knop" href="mailto:%s?subject=%s">Solliciteer direct</a></p>'
                     % (EMAIL, esc("Sollicitatie " + functie).replace(" ", "%20")))
    inhoud = "\n".join(kopje) + "\n" + inhoud + '\n        <p class="gids-verder"><a href="../">Terug naar de vacatures</a></p>'
    return pagina("Vacature %s" % functie, meta.get("rank_math_description", ""), "vacatures/" + slug,
                  '<a href="../">Vacatures</a> › %s' % esc(functie), inhoud)


def vacatures(meta):
    kaarten = []
    for slug, functie, open_, kort in VACATURES:
        kaarten.append('          <a class="vacaturekaart%s" href="%s/"><span class="vacaturekaart__status">%s</span><strong>%s</strong><span>%s</span></a>'
                       % ("" if open_ else " vacaturekaart--dicht", slug, "Open" if open_ else "Ingevuld", esc(functie), esc(kort)))
    inhoud = """        <h1>Vacatures</h1>
        <p class="pagina__intro">Werken bij NijmegenOnline? Reageer op een van de vacatures hieronder en wie weet ben jij binnenkort onze nieuwe collega.</p>
        <div class="vacaturelijst">
{kaarten}
        </div>
        <p>Staat je functie er niet bij, maar wil je wel graag meewerken? Stuur een open sollicitatie naar <a href="mailto:{email}">{email}</a>.</p>""".format(
        kaarten="\n".join(kaarten), email=EMAIL)
    return pagina("Vacatures", meta.get("rank_math_description", ""), "vacatures", "Vacatures", inhoud)


# Markten en openingstijden: oude pagina's met veel bezoekers, opnieuw geschreven (gecontroleerd 24-10-2026 bij
# nijmegen.nl: weekmarkt op maandag en zaterdag, de vier wijkmarkten met hun tijden, geen markt in de Vierdaagseweek)
GECONTROLEERD = "oktober 2026"
MARKTEN_CENTRUM = [
    ("Maandag", "Grote Markt, Burchtstraat en Augustijnenstraat", "9.00 tot 17.00 uur (oktober t/m maart tot 16.00 uur)", "warenmarkt met kleding, stoffen en meer"),
    ("Maandag", "Kelfkensbos", "9.00 tot 14.00 uur", "groente, fruit, vis en kaas"),
    ("Maandag", "rond de Stevenskerk", "9.00 tot 14.00 uur", "Lusemert: vlooienmarkt met curiosa"),
    ("Zaterdag", "Grote Markt, Burchtstraat en Augustijnenstraat", "9.00 tot 17.00 uur (oktober t/m maart tot 16.00 uur)", "warenmarkt"),
    ("Zaterdag", "Kelfkensbos", "8.30 tot 14.00 uur", "groente, fruit en biologische boerenmarkt"),
    ("Zaterdag", "Mariënburgplein", "10.00 tot 17.00 uur", "boekenmarkt; de laatste zaterdag van de maand ook kunst en curiosa"),
]
MARKTEN_WIJKEN = [
    ("Dinsdag", "Leuvensbroek", "winkelcentrum Leuvensbroek", "8.30 tot 14.00 uur"),
    ("Woensdag", "Hatert", "bij winkelcentrum Hatert", "ochtend"),
    ("Woensdag", "Lent", "Frankrijkstraat", "8.00 tot 13.00 uur"),
    ("Donderdag", "Heseveld", "Daniëlsplein", "9.00 tot 13.00 uur"),
    ("Vrijdag", "Meijhorst", "winkelcentrum Meijhorst", "9.00 tot 13.00 uur"),
]
MARKTEN_REGIO = [
    ("Bemmel", "Marktplein", "donderdagmiddag"),
    ("Beuningen", "Markt", "dinsdagochtend"),
    ("Gendt", "Julianaplein", "vrijdagmiddag"),
    ("Groesbeek", "Spoorlaan", "dinsdagochtend"),
    ("Huissen", "De Markt", "vrijdagmiddag"),
    ("Wijchen", "Marktplein", "donderdagochtend"),
]
WINKELTIJDEN = [
    ("Maandag", "12.00 tot 18.00 uur"),
    ("Dinsdag t/m vrijdag", "10.00 tot 18.00 uur (een deel van de winkels vanaf 9.30 uur)"),
    ("Donderdag", "koopavond tot 21.00 uur"),
    ("Zaterdag", "10.00 tot 17.00 uur (veel winkels tot 18.00 uur)"),
    ("Zondag", "koopzondag, 12.00 tot 17.00 uur"),
]


def tabel(koppen, rijen):
    regels = ['        <div class="tabel-scroll"><table class="tijdentabel">', "          <tr>%s</tr>" % "".join("<th>%s</th>" % esc(k) for k in koppen)]
    regels += ["          <tr>%s</tr>" % "".join("<td>%s</td>" % esc(x) for x in r) for r in rijen]
    return "\n".join(regels + ["        </table></div>"])


MARKT_PER_DAG = [
    (1, "Maandag", "weekmarkt in de binnenstad (Grote Markt, Burchtstraat en Augustijnenstraat), versmarkt op het Kelfkensbos en de Lusemert, de vlooienmarkt rond de Stevenskerk"),
    (2, "Dinsdag", "markt bij winkelcentrum Leuvensbroek"),
    (3, "Woensdag", "markt in Hatert en in Lent (Frankrijkstraat)"),
    (4, "Donderdag", "markt in Heseveld (Daniëlsplein)"),
    (5, "Vrijdag", "markt bij winkelcentrum Meijhorst"),
    (6, "Zaterdag", "weekmarkt in de binnenstad, boerenmarkt op het Kelfkensbos en de boekenmarkt op het Mariënburgplein"),
    (0, "Zondag", "geen vaste weekmarkt; kijk in de agenda voor rommelmarkten, brocante en makersmarkten"),
]
MARKTEN_FAQ = [
    ("Welke markt is er vandaag in Nijmegen?", "Op maandag en zaterdag is de grote weekmarkt in de binnenstad. Dinsdag is er markt in Leuvensbroek, woensdag in Hatert en Lent, donderdag in Heseveld en vrijdag in Meijhorst. Op zondag is er geen vaste weekmarkt."),
    ("Hoe laat is de markt in Nijmegen?", "De weekmarkt in de binnenstad is op maandag en zaterdag van 9.00 tot 17.00 uur, van oktober tot en met maart tot 16.00 uur. De versmarkt op het Kelfkensbos stopt rond 14.00 uur, de wijkmarkten zijn alleen 's ochtends."),
    ("Is er een rommelmarkt in Nijmegen?", "Ja. Elke maandagochtend is de Lusemert, een vlooienmarkt met curiosa rond de Stevenskerk. Op de laatste zaterdag van de maand staan er op het Mariënburgplein kunst en curiosa bij de boekenmarkt. Grotere rommel- en vlooienmarkten staan in de agenda."),
    ("Is er op zondag markt in Nijmegen?", "Nee, op zondag is er geen vaste weekmarkt. Wel zijn er af en toe rommelmarkten, brocantemarkten en makersmarkten; die staan in de agenda."),
    ("Is er op zaterdag markt in Nijmegen?", "Ja. Op zaterdag is de zaterdagmarkt in de binnenstad: de warenmarkt van de Grote Markt tot de Augustijnenstraat van 9.00 tot 17.00 uur (oktober tot en met maart tot 16.00 uur), de biologische boerenmarkt op het Kelfkensbos van 8.30 tot 14.00 uur en de boekenmarkt op het Mariënburgplein van 10.00 tot 17.00 uur."),
    ("Staat de markt op de Grote Markt?", "Ja. Op maandag en zaterdag loopt de warenmarkt van de Grote Markt via de Burchtstraat tot aan de Augustijnenstraat. Groente, fruit, vis en kaas vind je op het Kelfkensbos."),
]


def markten(meta):
    per_dag = "\n".join('          <li data-dag="%d"><strong>%s:</strong> %s</li>' % (n, d, esc(t)) for n, d, t in MARKT_PER_DAG)
    faq = "".join("          <details><summary>%s</summary><p>%s</p></details>\n" % (esc(v), esc(a)) for v, a in MARKTEN_FAQ)
    ld = json.dumps({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": v, "acceptedAnswer": {"@type": "Answer", "text": a}} for v, a in MARKTEN_FAQ]}, ensure_ascii=False)
    inhoud = """        <h1>Markten in Nijmegen: welke markt is er vandaag?</h1>
        <div class="inhoud-tekst">
        <p class="pagina__intro">Verse groente, een praatje met de visboer of snuffelen tussen oude spullen: in Nijmegen is er bijna elke dag wel ergens een markt. Op maandag en zaterdag staat de grote weekmarkt in de binnenstad, rond de Grote Markt, en door de week zijn er kleinere markten in de wijken.</p>
        <h2 id="vandaag">Welke markt is er vandaag?</h2>
        <ul class="markt-per-dag">
{per_dag}
        </ul>
        <script>(function(){{var li=document.querySelector('.markt-per-dag li[data-dag="'+new Date().getDay()+'"]');if(li){{li.style.fontWeight="600";li.insertAdjacentHTML("beforeend"," <em>(vandaag)</em>");}}}})();</script>
        <h2 id="weekmarkt">Weekmarkt in het centrum: maandag en zaterdag</h2>
        <p>De markt in de binnenstad loopt van de <a href="../grote-markt/">Grote Markt</a> via de Burchtstraat tot aan de Augustijnenstraat. Op het Kelfkensbos staan de kramen met groente, fruit en andere verse producten.</p>
{centrum}
        <p>Tijdens de Vierdaagseweek in juli is er geen warenmarkt in de binnenstad. Door de herinrichting van het Kelfkensbos kan de markt daar af en toe tijdelijk ergens anders staan.</p>
        <h2 id="zaterdagmarkt">Zaterdagmarkt in Nijmegen</h2>
        <p>De zaterdagmarkt is de drukste markt van de week. Op de Grote Markt, in de Burchtstraat en de Augustijnenstraat staan de kramen van de warenmarkt met onder meer kleding en stoffen, van 9.00 tot 17.00 uur (oktober tot en met maart tot 16.00 uur). Op het Kelfkensbos is 's ochtends de biologische boerenmarkt, met groente, fruit en andere verse producten. En op het Mariënburgplein snuffel je op de boekenmarkt; op de laatste zaterdag van de maand staan er ook kunst en curiosa.</p>
        <p>Kom je met de auto? De parkeergarages bij de Grote Markt zijn op zaterdag het eerst vol. Kijk dus even bij <a href="../parkeren-in-nijmegen/">parkeren in Nijmegen</a>, of kom met de fiets of de bus. De winkels in de binnenstad zijn op zaterdag open van 10.00 tot 17.00 uur, veel ook tot 18.00 uur; zie de <a href="../openingstijden-centrum-nijmegen/">openingstijden van het centrum</a>.</p>
        <h2 id="wijken">Markten in de wijken</h2>
        <p>Woon je niet in het centrum? Dan is er misschien een markt bij jou om de hoek. Dit zijn kleine markten met een paar kramen, vaak bij een winkelcentrum.</p>
{wijken}
        <h2 id="rommelmarkt">Rommelmarkt en vlooienmarkt in Nijmegen</h2>
        <p>Zoek je een rommelmarkt in Nijmegen? Elke maandag van 9.00 tot 14.00 uur is de <strong>Lusemert</strong>, een vlooienmarkt met curiosa en oude spullen rond de Stevenskerk, vlak bij de Grote Markt. Op de laatste zaterdag van de maand staan er op het Mariënburgplein naast de boekenmarkt ook kunst en curiosa.</p>
        <p>Daarnaast zijn er door het jaar grotere vlooien- en rommelmarkten, kofferbakmarkten en brocantemarkten, bijvoorbeeld op het evenemententerrein bij Park Winkelsteeg. Die vind je in onze <a href="../nijmegen-evenementen-overzicht/">agenda</a>. Liever het hele jaar door tweedehands? Lees dan onze tips voor <a href="../parels-vinden-in-nijmeegse-kringloopwinkels/">kringloopwinkels in Nijmegen</a>.</p>
        <h2 id="regio">Markten in de buurt van Nijmegen</h2>
        <p>Ook in de dorpen en steden rond Nijmegen is er elke week markt:</p>
{regio}
        <h2 id="bijzonder">Bijzondere markten</h2>
        <p>Naast de weekmarkten zijn er het hele jaar door themamarkten, zoals brocantemarkten, boekenmarkten, makersmarkten en in december de kerstmarkten. Die vind je in onze <a href="../nijmegen-evenementen-overzicht/">agenda</a>. Kijk voor december ook bij de <a href="../kerstmarkten-in-nijmegen/">kerstmarkten in Nijmegen</a>. Combineer de markt met winkelen: lees onze gids <a href="../thema/winkelen-in-nijmegen/">winkelen in Nijmegen</a> of kijk waar je het makkelijkst <a href="../parkeren-in-nijmegen/">parkeert in het centrum</a>.</p>
        <p class="formulier__hint">Tijden en plaatsen gecontroleerd in {datum}. Ze kunnen veranderen, bijvoorbeeld rond feestdagen. Klopt er iets niet meer? <a href="../kom-in-contact/">Laat het ons weten</a>.</p>
        </div>
        <section class="faq" id="veelgestelde-vragen">
          <h2>Veelgestelde vragen over de markt in Nijmegen</h2>
{faq}        </section>""".format(per_dag=per_dag, faq=faq, centrum=tabel(("Dag", "Waar", "Tijd", "Wat"), MARKTEN_CENTRUM),
                         wijken=tabel(("Dag", "Wijk", "Waar", "Tijd"), MARKTEN_WIJKEN),
                         regio=tabel(("Plaats", "Waar", "Wanneer"), MARKTEN_REGIO), datum=GECONTROLEERD)
    return pagina("Markt in Nijmegen vandaag: alle markten per dag (2026)",
                  "Welke markt is er vandaag in Nijmegen? De weekmarkt op maandag en zaterdag rond de Grote Markt, de markten in de wijken, de Lusemert-rommelmarkt en markten in de regio, met tijden.",
                  "markten-nijmegen", "Markten in Nijmegen", inhoud,
                  extra='\n  <script type="application/ld+json">%s</script>' % ld)


OPENINGSTIJDEN_FAQ = [
    ("Hoe laat gaan de winkels in Nijmegen centrum open?", "Van dinsdag tot en met zaterdag gaan de meeste winkels in de binnenstad om 10.00 uur open, een deel al om 9.30 uur. Op maandag openen ze om 12.00 uur en op zondag ook om 12.00 uur."),
    ("Zijn de winkels in Nijmegen op maandag open?", "Ja, maar pas vanaf 12.00 uur. Op maandag zijn de meeste winkels in het centrum open van 12.00 tot 18.00 uur. 's Ochtends is er wel markt op de Grote Markt en het Kelfkensbos."),
    ("Wanneer is de koopavond in Nijmegen?", "Op donderdag. Veel winkels in de binnenstad zijn dan open tot 21.00 uur."),
    ("Is het elke zondag koopzondag in Nijmegen?", "Ja. In Nijmegen is het elke zondag koopzondag. De winkels in de binnenstad zijn dan meestal open van 12.00 tot 17.00 uur."),
    ("Hoe laat gaan de winkels in Nijmegen op zaterdag dicht?", "Op zaterdag zijn de winkels in het centrum open van 10.00 tot 17.00 uur. Veel winkels blijven open tot 18.00 uur."),
    ("Zijn de winkels in Nijmegen open op feestdagen?", "Dat verschilt per feestdag en per winkel. Op de meeste feestdagen is een deel van de winkels open met zondagtijden, op eerste kerstdag en nieuwjaarsdag zijn bijna alle winkels dicht. Per feestdag staat het in ons overzicht van winkels open op feestdagen."),
    ("Wanneer is er markt in het centrum van Nijmegen?", "Op maandag en zaterdag, van 9.00 tot 17.00 uur (van oktober tot en met maart tot 16.00 uur), van de Grote Markt via de Burchtstraat tot de Augustijnenstraat. Groente, fruit, vis en kaas staan op het Kelfkensbos."),
]


def openingstijden(meta):
    faq = "".join("          <details><summary>%s</summary><p>%s</p></details>\n" % (esc(v), esc(a)) for v, a in OPENINGSTIJDEN_FAQ)
    ld = json.dumps({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": v, "acceptedAnswer": {"@type": "Answer", "text": a}} for v, a in OPENINGSTIJDEN_FAQ]}, ensure_ascii=False)
    inhoud = """        <h1>Openingstijden centrum Nijmegen</h1>
        <div class="inhoud-tekst">
        <p class="pagina__intro">Wanneer zijn de winkels in de binnenstad van Nijmegen open? Hier lees je de gewone openingstijden, wanneer de koopavond is en hoe het zit met de koopzondag.</p>
        <h2>Openingstijden winkels in de binnenstad</h2>
{tijden}
        <p>Dit zijn de tijden die de meeste winkels aanhouden. Elke winkel bepaalt zelf zijn tijden, dus kijk voor een bepaalde winkel even op de eigen website. Supermarkten, horeca en grote ketens zijn vaak langer open.</p>
        <h2>Koopavond op donderdag</h2>
        <p>Op donderdagavond is het koopavond. Veel winkels in het centrum zijn dan open tot 21.00 uur.</p>
        <h2>Elke zondag koopzondag</h2>
        <p>Wist je dat het in Nijmegen elke zondag koopzondag is? De winkels in de binnenstad zijn dan meestal open van 12.00 tot 17.00 uur. Lekker shoppen en daarna een terrasje pakken op de Grote Markt of het Plein 1944.</p>
        <h2>Markt in het centrum</h2>
        <p>Op maandag en zaterdag is er markt in de binnenstad, van de Grote Markt tot de Augustijnenstraat en op het Kelfkensbos. Alle dagen en tijden staan in het overzicht van de <a href="../markten-nijmegen/">markten in en om Nijmegen</a>.</p>
        <h2>Handig voor je bezoek</h2>
        <p>Kom je met de auto? Lees dan eerst onze tips over <a href="../parkeren-in-nijmegen/">parkeren in Nijmegen</a>. Op zoek naar leuke winkels? In onze gids <a href="../thema/winkelen-in-nijmegen/">winkelen in Nijmegen</a> lees je welke winkelstraten de moeite waard zijn, van de Broerstraat tot de Lange Hezelstraat. Alle winkels staan in de <a href="../bedrijvengids/">bedrijvengids</a>.</p>
        <h2>Open op feestdagen?</h2>
        <p>Rond feestdagen wijken de tijden vaak af. Op Tweede Paasdag, Hemelvaart, Tweede Pinksterdag en Koningsdag is een groot deel van de binnenstad open, meestal met zondagtijden. Op eerste kerstdag en nieuwjaarsdag zijn bijna alle winkels dicht. Per feestdag lees je het in ons overzicht van <a href="../winkels-open-op-feestdagen-in-nijmegen/">winkels open op feestdagen in Nijmegen</a>.</p>
        <p class="formulier__hint">Gecontroleerd in {datum}. Rond feestdagen kunnen de tijden afwijken.</p>
        </div>
        <section class="faq" id="veelgestelde-vragen">
          <h2>Veelgestelde vragen over de openingstijden in Nijmegen</h2>
{faq}        </section>""".format(tijden=tabel(("Dag", "Openingstijden"), WINKELTIJDEN), datum=GECONTROLEERD, faq=faq)
    return pagina("Openingstijden centrum Nijmegen en koopzondag", "Openingstijden van de winkels in het centrum van Nijmegen: maandag vanaf 12.00 uur, koopavond op donderdag tot 21.00 uur en elke zondag koopzondag van 12.00 tot 17.00 uur.", "openingstijden-centrum-nijmegen",
                  "Openingstijden centrum Nijmegen", inhoud,
                  extra='\n  <script type="application/ld+json">%s</script>' % ld)


def schrijf(pad, tekst):
    map_ = ROOT / pad
    map_.mkdir(parents=True, exist_ok=True)
    (map_ / "index.html").write_text(tekst, encoding="utf-8")


def main(bron):
    bron = pathlib.Path(bron)
    pag = paginas_xml(bron)
    fotos = bijlagen(bron)
    # Mediakit lokaal bewaren als die is opgehaald (de adverteerpagina linkt er nu niet naar)
    pdf = bron / "assets" / "uploads" / MEDIAKIT
    if pdf.is_file():
        doel = ROOT / "assets" / "uploads" / MEDIAKIT
        doel.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(pdf, doel)
    schrijf("kom-in-contact", kom_in_contact(pag["kom-in-contact"][2]))
    schrijf("adverteren-bij-nijmegenonline", adverteren(pag["adverteren-bij-nijmegenonline"][2]))
    titel, tekst, meta = pag["wat-kost-adverteren-bij-anderen"]
    schrijf("wat-kost-adverteren-bij-anderen", wat_kost(titel, tekst, meta, fotos))
    # /vacatures/ zelf bouwt tools/vacatures.py (vacaturebank, besluit Frans 3-11-2026)
    for slug, functie, open_, _ in VACATURES:
        if slug in EIGEN_TEKST:
            continue
        _, tekst, meta = pag[slug]
        schrijf("vacatures/" + slug, vacature(slug, functie, open_, tekst, meta, fotos))
    titel, tekst, meta = pag["algemene-voorwaarden"]
    schrijf("algemene-voorwaarden", algemene_voorwaarden(tekst, meta))
    lijst = (bron / "wp-xml" / "bedrijvengids-listdom.xml").read_text(encoding="utf-8")
    schrijf("bedrijf-aanmelden", bedrijf_aanmelden(sorted({html.unescape(c) for c in re.findall(
        r'<category domain="listdom-category" nicename="[^"]*"><!\[CDATA\[([^\]]*)', lijst)})))
    schrijf("evenement-aanmelden", evenement_aanmelden())
    schrijf("nieuws-insturen", nieuws_insturen())
    schrijf("aanmelden", aanmelden())
    schrijf("markten-nijmegen", markten(pag["markten-nijmegen"][2]))
    schrijf("openingstijden-centrum-nijmegen", openingstijden(pag["openingstijden-centrum-nijmegen"][2]))
    print("Pagina's: kom-in-contact, adverteren, vergelijking, vacatures (%d)%s"
          % (len(VACATURES), "" if pdf.is_file() else "; mediakit nog niet lokaal"))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/mnt/project-files/bron")
