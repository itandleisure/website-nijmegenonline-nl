# nijmegenonline.nl (testomgeving)

Startpunt voor de nieuwe versie van [nijmegenonline.nl](https://www.nijmegenonline.nl), die nu nog op
WordPress draait. Deze repo is bedoeld om te testen; de live site verandert hierdoor niet.

## Structuur

```
index.html            homepage (testversie met voorbeeldblokken: agenda, nieuws, bedrijvengids)
404.html              pagina voor onbekende URL's
assets/css/site.css   kleuren, lettertypes en opmaak
kerstmarkten-in-nijmegen/  eerste echte pagina (zelfde URL als op WordPress)
partials/zijbalk.html zijbalk voor artikelen (alleen naast de tekst op desktop)
partners/             centrale partnerlijst + roterende slider, zie partners/README.md
<artikel>/            alle 214 artikelen, op dezelfde URL als op WordPress
category/<rubriek>/   overzicht per rubriek (8 rubrieken + partnerbijdragen)
blog/                 "Inspiratie opdoen": alle rubrieken op één pagina
data/indeling-artikelen.csv   welke rubriek elk artikel heeft
data/nieuws-archief.json      nieuwsarchief van nieuwsnijmegen.nl (2006-2024), zie tools/import_nieuwsnijmegen.py
nieuwsberichten/<jaar>/       al het nieuws per jaar (tools/nieuws.py)
data/nieuws-archief-indexeren.json  oud nieuws (vóór 2025) staat op noindex, behalve deze berichten (nog verkeer of top 10)
_redirects            301's van oude WordPress-categoriepagina's (voor Cloudflare Pages)
partials/             gedeelde header, footer en zijbalk
tools/import_wordpress.py     zet de WordPress-export om naar pagina's
tools/build.py        zet de onderdelen uit partials/ in alle pagina's
tools/genoemd.py      bedrijfspagina's linken terug naar de lijstartikelen waarin ze staan (ook in bedrijvengids.py)
tools/bedrijflinks.py  bedrijfsnamen in artikelen en gidsen linken naar de bedrijvengids (data/artikel-bedrijflinks.json,
                      build.py zet ze; --voorstellen geeft nieuwe namen om na te kijken)
dit-weekend/          "Wat te doen in Nijmegen dit weekend", elke nacht door tools/dit_weekend.py (donderdag nieuwe inleiding)
zien-en-doen/, plan-je-bezoek/  bezoekersrubrieken, gemaakt door tools/bezoekers.py uit data/bezoekers.json
en/, de/              Engelse en Duitse pagina's voor toeristen, gemaakt door tools/toerist.py (zie hieronder)
zoeken/               zoekpagina (Pagefind), het zoekveld in de zijbalk stuurt hierheen
pagefind/             zoekindex, gebouwd door tools/zoekindex.py (niet met de hand aanpassen)
robots.txt            blokkeert zoekmachines zolang dit een test is
.nojekyll             zorgt dat GitHub Pages de bestanden ongewijzigd serveert
```

## Bekijken

- **Online:** via GitHub Pages op `https://itandleisure.github.io/website-nijmegenonline-nl/`
  (Settings → Pages → Deploy from a branch → `main` / root).
- **Lokaal:** `python -m http.server 8080` in deze map en ga naar http://localhost:8080.

## Artikelen opnieuw importeren

```bash
python tools/import_wordpress.py /pad/naar/wp-json   # REST-export van WordPress
python tools/build.py
```

Een artikel naar een andere rubriek verplaatsen: pas `data/indeling-artikelen.csv` aan en draai beide
scripts opnieuw. Afbeeldingen komen nog van wp-content/uploads op de live site; die moeten vóór de
livegang naar deze repo of een opslagdienst.

## Zijbalk aanpassen

Pas `partials/zijbalk.html` (of header/footer) aan en draai `python tools/build.py`. Dat zet de nieuwe zijbalk in elke
pagina die `<!-- zijbalk --><!-- /zijbalk -->` bevat. Op desktop staat de zijbalk naast de tekst en
blijven de partners onderaan in beeld tijdens het scrollen; op mobiel komt hij onder het artikel,
zonder partners (die staan daar al in de tekst, en in lange artikelen nog eens halverwege en onderaan, zie partners/README.md).

Zie [LIVEGANG.md](LIVEGANG.md) voor de stappen naar www.nijmegenonline.nl.

## Mobiel en app (PWA)

De opmaak is mobile first: `assets/css/site.css` beschrijft eerst de telefoon en daarna (min-width) wat er op desktop anders is.

- **Onderbalk**: op telefoon en tablet een vaste balk met Agenda, Bedrijven, Nieuws, Vacatures en Zoeken. Staat in
  `partials/footer.html`; een knop toevoegen of wijzigen kan daar, daarna `python tools/build.py`.
- **Op het beginscherm zetten**: `manifest.webmanifest` (naam, kleuren, iconen in `assets/img/icoon-*.png`) en
  `partials/pwa.html`, dat build.py in elke `<head>` zet.
- **Sneller en offline**: `sw.js` bewaart opmaak en foto's en de laatst bekeken pagina's. Pagina's komen altijd eerst
  van het netwerk, dus nieuwe inhoud is meteen zichtbaar. Zonder internet ziet de bezoeker `offline.html`.
- **Na een wijziging in de opmaak**: verhoog `CSS_VERSIE` in `tools/build.py` en draai build.py. Dat zet de nieuwe versie
  in alle pagina's en in `sw.js`, zodat telefoons de nieuwe opmaak meteen ophalen.

## Zoeken

De zoekpagina `zoeken/` gebruikt [Pagefind](https://pagefind.app): een zoekindex van losse bestanden in `pagefind/`,
zonder server of database. `tools/build.py` zet `data-pagefind-body` en een filter "soort" (Artikelen, Bedrijvengids,
Agenda, Nieuws, Gidsen, Vacatures) op elke pagina behalve doorverwijzingen. Zijbalk, kruimelpad, "meer lezen" en
dergelijke tellen niet mee (zie `pagefind.yml`). De index wordt elke nacht opnieuw gebouwd (Agenda bijwerken) en
na elke nieuwe aanmelding. Zelf bouwen:

```bash
pip install "pagefind[bin]"
python tools/build.py && python tools/zoekindex.py
```

## Belangrijk zolang dit een test is

- Geen `CNAME`-bestand toevoegen: dat koppelt het domein en zou de echte site vervangen.
- `robots.txt` en `noindex` laten staan, zodat Google geen dubbele content ziet.
- URL's van de echte site (artikelen, `/events/…`, `/bedrijvengids/…`, `/nieuwsoverzicht/…`) houden we
  straks precies gelijk vanwege de backlinks. Zie het bouwplan in het project.

## SEO per artikel

`data/seo-artikelen.csv` bevat per artikel het zoekwoord, de SEO-titel en de meta description.
`tools/import_wordpress.py` leest dit bestand en zet ze in de `<title>`, `meta description` en Open Graph.
Aanpassen: wijzig de rij en draai `python3 tools/import_wordpress.py && python3 tools/build.py`.
De versie om na te lopen staat als spreadsheet in `advies/seo/seo-artikelen.xlsx` in de projectbestanden.

## Gidsen

`data/gidsen.json` bevat de gidsen (themapagina's op de bestaande WordPress-URL's, zoals `/thema/trouwen-in-nijmegen/`):
naam, SEO-titel, beschrijving, intro, secties met de artikelen die erbij horen, veelgestelde vragen en de link naar de bedrijvengids.
`tools/import_wordpress.py` bouwt daaruit de gidspagina's en het overzicht op `/thema/`, en zet in elk artikel een link naar zijn gids
plus "Meer uit de gids". Een artikel toevoegen aan een gids: zet de slug in de juiste sectie en draai het importscript opnieuw.

## Samengevoegde artikelen

Artikelen die over hetzelfde gingen zijn samengevoegd tot één sterker artikel. `data/samenvoegen.csv`
zegt welk oud artikel in welk nieuw artikel is opgegaan. Het oude artikel krijgt een 301 in `_redirects`
en een doorverwijspagina op de oude URL. De samengevoegde tekst staat in `data/samengevoegd/<slug>.html`
en vervangt bij het importeren de tekst uit WordPress. Partnerbijdragen worden nooit samengevoegd.

## Afbeeldingen

De foto's van de WordPress-site staan als verkleinde webp in `assets/uploads/` (zelfde pad als in `wp-content/uploads/`).
Volgorde bij opnieuw bouwen: `python3 tools/import_wordpress.py && python3 tools/afbeeldingen.py && python3 tools/build.py`.

## Agenda

De agenda staat in `data/evenementen.json` en wordt gebouwd door `tools/agenda.py` (overzicht op
`/nijmegen-evenementen-overzicht/`, een pagina per evenement op `/events/<slug>/`, plus de agenda op de
homepage en in de zijbalk). `.github/workflows/agenda.yml` draait dit elke nacht. Afspraak:

- Een evenement verdwijnt de dag na afloop uit de agenda, de homepage en de zijbalk.
- De pagina blijft nog 3 maanden staan met "Dit evenement is afgelopen" en verwijst daarna met een 301 naar de agenda.
- Terugkerende evenementen (`"terugkerend": true`) houden hun pagina; zet daar elk jaar de nieuwe datum in.
- Elk evenement heeft een `"aanbieder"` (sleutel uit `data/aanbieders.json`). Per aanbieder komt er een
  overzicht op `/event-location/<aanbieder>/` (het oude EventOn-adres) en onder elk evenement "Meer evenementen
  bij …". Aanbieders zonder komende evenementen krijgen noindex; zonder evenementpagina's meer een 301 naar de agenda.

Volgorde bij een volledige herbouw:
`python tools/import_wordpress.py && python tools/agenda.py && python tools/afbeeldingen.py && python tools/build.py`.
De eenmalige import uit WordPress staat in `tools/import_evenementen.py`.

### Bedrijf en plaats koppelen (besluit Frans, 2-11-2026)

De bedrijvengids is de basis: een evenement, nieuwsbericht (en straks een vacature) wijst naar een bedrijf met de sleutel uit
`/bedrijvengids/<sleutel>/`. Zie `tools/koppeling.py`.

- **Evenementen**: veld `"bedrijf"` in `data/evenementen.json`, of `"bedrijf"` bij de aanbieder in `data/aanbieders.json`.
  Plekken (kerken, parken, de binnenstad) krijgen `"bedrijf": ""` en blijven gewoon een locatie.
- **Nieuws**: veld `"bedrijven"` (lijst) in `data/nieuws.json`, of automatisch als de tekst naar de website van het bedrijf linkt.
- **Plaats**: elk evenement en elke aanbieder heeft een plaats (`"plaats"`, anders uit het adres of de postcode). Dorpen
  horen bij hun gemeente (Malden bij Heumen, Beek bij Berg en Dal). Het agenda-overzicht filtert op plaats
  (`assets/js/agendafilter.js`, samen met het filter op datum, ook via `?plaats=Wijchen`), en elke plaatspagina in `/bestemmingen/` toont de agenda van die
  plaats tussen `<!-- agenda-plaats -->` en `<!-- /agenda-plaats -->`.
- **Wat de bezoeker ziet**: op de bedrijfspagina de blokken Agenda en In het nieuws (boven de kaart); op de evenement- en
  nieuwspagina's het kaartje "Over <bedrijf>" en in de gestructureerde gegevens `organizer` / `about`.
- **Formulier**: het evenementformulier heeft een zoekveld "Zoek je bedrijf" (`data/bedrijven-zoek.json`, gemaakt door
  `tools/bedrijvengids.py`). `?bedrijf=<sleutel>` in de url kiest het bedrijf meteen; elke bedrijfspagina linkt zo naar het
  formulier. Op de beoordeelpagina in het Apps Script staat hetzelfde zoekveld, met een voorstel op het domein van de website
  of het e-mailadres. `tools/aanmeldingen.py` neemt `bedrijf` en `plaats` mee.
- **Eenmalig koppelen**: `python tools/koppelen.py` geeft elke aanbieder een plaats, koppelt aanbieders met dezelfde sleutel of
  naam, en zet de rest met een voorstel in `docs/koppellijst-<jaar-maand>.md` voor de redactie.

Na de eerste koppellijst (Frans, 2-11-2026): elke locatie in de agenda heet "naam plus plaats" (Boskapel Nijmegen,
Kleine Kirche Kleve), ook nieuwe uit het formulier. Dubbele locaties worden samengevoegd via
`data/aanbieders-samengevoegd.json` (oud -> nieuw); `python tools/koppelen.py` verwerkt dat en het oude
`/event-location/<oud>/` verwijst door.
Locaties die een bedrijf zijn maar niet in de gids stonden, zet de redactie in `data/bedrijvengids-toegevoegd.json`
(naam, categorie, adres, website, ligging); `tools/bedrijvengids.py` neemt ze op in die categorie. Zonder eigen tekst
staan ze als concept (noindex) online tot de websitescan een tekst heeft.

## Nieuwsbrief (MailerLite)

`python tools/nieuwsbrief.py` maakt elke nacht drie RSS-feeds waar MailerLite met een RSS-campagne zelf de
wekelijkse nieuwsbrief van vult, in deze volgorde: `/nieuwsbrief/uitgelicht.xml` (uitgelichte evenementen van de
komende 30 dagen, met foto), `/nieuwsbrief/nieuws.xml` (nieuwste berichten) en `/nieuwsbrief/agenda.xml` (overige
evenementen van de komende 2 weken, met foto). De foto's staan als jpg in `assets/nieuwsbrief/`,
omdat Outlook geen webp toont. Tot de livegang wijzen de feeds naar de testsite.

**Wekelijks concept (sinds week 49).** De nieuwsbrief gaat op donderdag om 07.00 uur naar de groep Wekelijkse
Nieuwsbrief. Elke woensdagochtend zet `tools/nieuwsbrief_concept.py` (workflow *Nieuwsbrief klaarzetten*) de inhoud
klaar in `data/nieuwsbrief-week.json`: uitgelichte evenementen van partners, dit weekend, volgende week, nieuws en
nieuwe artikelen van de afgelopen week, vacatures, elke week een andere partner in de spotlight
(`data/nieuwsbrief-geschiedenis.json`) en helemaal onderaan hooguit drie nieuwe of bijgewerkte bedrijven uit de bedrijvengids die nog
niet eerder in de nieuwsbrief stonden, met hun foto's naast elkaar in `b1.jpg`. Foto's komen als jpg in `assets/nieuwsbrief/<jaar>-<week>/` en worden niet
opgeruimd. Woensdagmiddag bouwt Claude daar in MailerLite een concept van in de opmaak van week 48 (eenvoudige
editor, eigen HTML kan niet op het abonnement) en meldt het aan Frans. Evenementen die niet bij Uitgelicht of niet in
de nieuwsbrief horen staan in `data/nieuwsbrief-instellingen.json`.

Aanmelden: een knop in de zijbalk opent het pop-upformulier `qG49m3` van MailerLite (het MailerLite-script,
account 364874, staat in `partials/footer.html`). Tekst en kleuren van het formulier pas je aan in MailerLite zelf.

## Nieuws

De nieuwsberichten staan in `data/nieuws.json`; `python tools/nieuws.py` bouwt daaruit `/nieuwsoverzicht/<slug>/`,
het overzicht `/nieuwsberichten/` en het nieuwsblok op de homepage (daarna `tools/build.py`).
`tools/import_nieuws.py` maakt die lijst opnieuw uit de WordPress-export en overschrijft dan ook nieuwere berichten.

Nieuw nieuws komt binnen via het formulier op `/nieuws-insturen/` (formulier `nieuws` in `tools/google-formulier/Code.gs`;
Claude herschrijft het net als een mail, daarna gaat het verder vanaf stap 3 hieronder) of per mail:

1. De redactie stuurt een ingezonden mail door naar **nieuws@nijmegenonline.nl** (Vimexx).
2. Elke 15 minuten haalt GitHub die mails op (`.github/workflows/nieuws-ophalen.yml`, `tools/nieuws_ophalen.py`):
   tekst (ook uit pdf- en Word-bijlagen) en foto's gaan naar het Google Apps Script.
3. Het script zet het bericht in het tabblad Nieuws, laat Claude het in eigen woorden schrijven (titel, SEO-titel, intro,
   samenvatting, fotobijschrift) en zet het meteen op Akkoord als het door de automatische controle komt (zie
   Automatisch plaatsen). Anders mailt het de redactie de knop "Bekijken en beoordelen".
4. Na "Opslaan en publiceren" zet de uurlijkse taak (`tools/aanmeldingen.py`) het op de site en krijgt de inzender
   een mail met de link.

Zitten er meer foto's in de mail, dan wordt de grootste de hoofdfoto en staan de andere op de beoordeelpagina, elk met
een eigen bijschrift (fotograaf of bron), een vinkje "Niet op de site" en een knop "Hoofdfoto maken". Die andere foto's
komen onder de tekst op de pagina.

Is het eigenlijk een evenement, zet dan bij het doorsturen **Agenda** vooraan in het onderwerp ("Agenda: Fwd: …"). Claude
haalt dan datum, tijden, locatie en adres uit de mail en schrijft de agendatekst; het komt in het tabblad Evenementen
en gaat verder als een aangemeld evenement.

### Berichten en evenementen zonder foto

Komt er geen foto mee, dan krijgt het bericht of evenement een foto van Nijmegen uit `assets/img/standaard/` (op de
kaart, als deelafbeelding en op de pagina met het bijschrift "Archieffoto NijmegenOnline"). Een foto erbij zetten
is genoeg: een .webp van ongeveer 1200 px breed in die map, en bij de volgende bouw doet hij mee.

### Welk Claude-model per stroom

Besluit Frans (27-10-2026): Sonnet 5.5 voor het lopende werk, Opus 5.5 alleen op afroep. Per stroom in te stellen
zonder nieuwe code:

| Stroom | Standaard | Anders instellen |
|---|---|---|
| Nieuwsmails herschrijven | Sonnet 5.5 | scripteigenschap `MODEL_NIEUWS` |
| Evenementen uit mails | Sonnet 5.5 | scripteigenschap `MODEL_EVENEMENT` |
| Aangemelde bedrijven en evenementen (knoppen op de beoordeelpagina) | Sonnet 5.5 | scripteigenschap `MODEL_FORMULIER` |
| Knop "Nieuwe tekst laten schrijven" | Opus 5.5 | scripteigenschap `MODEL_OPNIEUW` |
| Bedrijvengids-scan | Sonnet 5.5 | GitHub-variabele `MODEL_BEDRIJVENGIDS` |

Scripteigenschappen staan in Apps Script onder Projectinstellingen (tandwiel); een GitHub-variabele onder Settings →
Secrets and variables → Actions → Variables. Waarde bijvoorbeeld `claude-opus-5-5` of `claude-sonnet-5-5`. Dit alles
loopt via de API-sleutel (API-tegoed op console.anthropic.com), los van het Claude-abonnement.

Instellen (eenmalig): secrets `NIEUWS_MAIL_SERVER`, `NIEUWS_MAIL_GEBRUIKER`, `NIEUWS_MAIL_WACHTWOORD` en
`NIEUWS_SLEUTEL` in GitHub. De sleutel maakt de functie `maakNieuwsSleutel` in het Apps Script. Alleen mails van
`nijmegenonline.nl`-adressen worden verwerkt; andere gaan naar de map Genegeerd. Een extra afzender kan erbij via de
variabele `NIEUWS_AFZENDERS` (komma's ertussen). Testen of inloggen lukt: Actions → Nieuwsmails ophalen → Run
workflow met test = ja.

## Losse pagina's en formulieren

`tools/paginas.py` maakt Kom in contact, Aanmelden (`/aanmelden/`: één pagina met doorklikkaarten naar alle formulieren), Nieuws insturen, Adverteren (met de vergelijking), de vacatures, Algemene voorwaarden,
Bedrijf aanmelden en Evenement aanmelden, met de teksten uit de
WordPress-export. Een vacature open of dicht zetten: pas `VACATURES` bovenin dat script aan en draai
`python tools/paginas.py && python tools/build.py`.

De formulieren werken zoals bij Badass Rentals: ze gaan naar het Google Apps Script `tools/google-formulier/Code.gs`.
Dat zet elke inzending in een Google Sheet (tabbladen Contact, Partners, Bedrijven en Evenementen) en mailt
redactie@nijmegenonline.nl. Meegestuurde foto's komen in de Drive-map "NijmegenOnline formulierfoto's".
Zolang `GOOGLE_FORM_URL` leeg is, opent het formulier het mailprogramma van de bezoeker.

Eenmalig instellen:
1. Maak een Google Sheet, bijv. "NijmegenOnline formulieren". Extensies > Apps Script: plak `Code.gs`.
2. Kies de functie `installeer` en klik Uitvoeren (toestemming geven).
3. Implementeren > Nieuwe implementatie > Web-app, uitvoeren als: ik, toegang: iedereen.
4. Zet de /exec-URL in `GOOGLE_FORM_URL` in `tools/paginas.py`, draai `python tools/paginas.py && python tools/build.py`, commit en push.

### Automatisch plaatsen (nieuws en evenementen)

Besluit Frans (29-11-2026): persberichten en evenementen komen zonder redacteur online. Dat geldt voor `/nieuws-insturen/`,
`/evenement-aanmelden/` en mails aan nieuws@ (ook "Agenda: …"). Claude schrijft de tekst (nieuws ook een SEO-titel van
hooguit 60 tekens, evenementen uit een mail ook de rubriek, toegang en prijs) en zegt meteen of het zonder redacteur mag
(`KEURING` in `Code.gs`). Daar komen vaste regels overheen (`regelcontrole`): genoeg tekst, een geldige datum binnen een jaar
en niet voorbij, een locatie, geen titel in hoofdletters, niet te veel links, niet al eerder ingestuurd (60 dagen) en hooguit
3 automatische plaatsingen per e-mailadres per etmaal.

- **Alles in orde**: de status wordt meteen Akkoord, dus het staat binnen het uur op de site en de inzender krijgt de mail
  met de link. Past de foto niet (alleen een logo, een flyer vol tekst), dan komt er een archieffoto en staat de foto in
  de kolom Controle.
- **Twijfel** (reclame, embargo, buiten de regio, datum voorbij, dubbel, Claude onbereikbaar): de redactie krijgt de
  gewone mail "Goedkeuren: …" met de reden bovenaan.
- **Duidelijke spam** via een formulier: status Spam, geen mail. Doorgestuurde mails van de redactie worden nooit spam.
- **Dagoverzicht** om 18 uur (alleen als er iets was): wat automatisch is geplaatst, met per regel **Offline halen**, en
  wat als spam is herkend, met **Toch bekijken**. Offline halen zet de status op "Offline halen"; het uurlijkse
  `tools/aanmeldingen.py` haalt de pagina weg (evenement naar `data/evenementen-verwijderd.txt`, nieuws naar
  `data/nieuws-verwijderd.json`, met een 301 naar het overzicht) en meldt het terug als "Offline".
- Een evenement met dezelfde titel op dezelfde dag dat al in de agenda staat, plaatst `tools/aanmeldingen.py` niet nog eens.
- **Uitzetten** zonder nieuwe code: scripteigenschap `AUTOMATISCH_PLAATSEN` = `uit` (of `nieuws` of `evenement` voor
  alleen die stroom). Bedrijven en vacatures blijven altijd langs de redactie gaan (pakketten en betalingen).

Na het plakken van de nieuwe `Code.gs`: voer `installeer` één keer uit (zet de taak voor het dagoverzicht aan) en maak een
nieuwe versie van de implementatie.

### Aanmeldingen goedkeuren (evenementen en bedrijven)

Een aangemeld evenement of bedrijf komt niet meteen online. De redactie krijgt een mail met de knoppen
**Bekijken en beoordelen** (of zet zelf "Akkoord" in de kolom Status van de Sheet).
Afwijzen opent een pagina waarop je de reden aanvinkt; de inzender krijgt dan een mail met die reden. Bewerken opent een pagina waarop je titel, datum, tijden, locatie, adres, de tekst en de foto aanpast, en dan
publiceert. Met een Anthropic API-sleutel in de scripteigenschap `ANTHROPIC_API_KEY` staan op de bewerkpagina
ook de knoppen "Nieuwe tekst laten schrijven" (Claude schrijft een eigen, unieke tekst in de kolom "Tekst site",
die online gaat, met opmerkingen in de kolom "Controle") en "Staat het al ergens anders?" (zoekt op internet of
andere sites het al hebben). Claude doet alleen iets als je op zo'n knop drukt. Elk uur haalt
`.github/workflows/aanmeldingen.yml` met `tools/aanmeldingen.py` de goedgekeurde aanmeldingen op: evenementen
gaan in `data/evenementen.json` (foto in `assets/uploads/aangemeld/`), bedrijven in `data/bedrijven-aangemeld.json`
(met de ligging via de Locatieserver van PDOK). `tools/bedrijvengids.py` zet ze bij de categorie die past bij de "Soort bedrijf" uit het formulier (`aangemeld_categorie`); past die nergens bij (zoals "Staat er niet tussen"), dan kiest `tools/categorie_kiezen.py` bij het binnenkomen zelf de best passende categorie (met Claude, anders op woorden), zet die als `gidscategorie` en maakt na de publicatie een issue dat aan Frans is toegewezen. Anders indelen: pas `gidscategorie` bij het bedrijf in dat bestand aan. Een evenement komt bij een bestaande aanbieder als de naam overeenkomt (los van café/het/'t, leestekens en accenten) of als straat en huisnummer gelijk zijn aan die van een eerder evenement; op de beoordeelpagina kies je de aanbieder ook zelf in een keuzelijst. Heeft de gekozen aanbieder een bekend adres (`adres` in `data/aanbieders.json`, bijgewerkt bij elke publicatie) en vulde de inzender een andere straat in, dan blijft het adres van de inzender staan en toont de beoordeelpagina beide adressen, met een knop om het bekende adres over te nemen. Een organisator kan op een andere plek staan dan zijn vaste locatie; een andere straat betekent meestal een andere aanbieder (of Nieuwe aanbieder). Alleen als de inzender geen adres invulde, komt het bekende adres er vanzelf in. Postcodes: 1234 AB, of 5 cijfers voor Duitsland. Daarna wordt de site gebouwd en zet het script de status in de Sheet op "Gepubliceerd".
Meteen publiceren in plaats van op het hele uur: Actions > Aanmeldingen publiceren > Run workflow.

### Vacaturebank (fase 1, besluit Frans 3-11-2026)

- Werkgevers plaatsen gratis een vacature via `/vacature-plaatsen/` (formulier `vacature` in `tools/google-formulier/Code.gs`, tab Vacatures in de Sheet). Beoordelen gaat net als bij evenementen en bedrijven.
- Een vacature staat standaard 45 dagen online (`LOOPTIJD` in `tools/vacatures.py`), of korter als de werkgever een eerdere sluitdatum kiest. Daarna krijgt de pagina noindex en "Deze vacature is gesloten"; na nog 90 dagen volgt een 301 naar `/vacatures/`.
- Uitzend-, wervings- en selectiebureaus geven dat aan met een ja/nee-vraag; die plaatsing kost €19. Uitgelicht kost €49. Er is geen startactie.
- Betaalde vacatures (Uitgelicht en bureaus) staan 90 dagen online in plaats van 45, ook bij verlengen (gratis is niet te verlengen), en komen elke week in de nieuwsbrief via de feed `/nieuwsbrief/vacatures.xml` (besluit Frans, 3-11-2026). Die feed moet in MailerLite als blok aan de RSS-campagne worden toegevoegd.
- Open vacatures krijgen JobPosting-gegevens voor Google for Jobs. Een vacature staat ook op de bedrijfspagina van de werkgever in de bedrijvengids.
- Data: `data/vacatures.json`. Bouwen: `python3 tools/vacatures.py` (draait mee in de workflows agenda en aanmeldingen). De eigen NijmegenOnline-vacatures (`eigen_pagina`) houden hun eigen pagina.
- Werkgebied: Nijmegen en omgeving, plus Kleve. Arnhem valt erbuiten.
- Verlengen en sluiten (fase 2): de plaatsingsmail heeft een link om de vacature te sluiten. Een week voor de sluitdatum vraagt `tools/aanmeldingen.py` de verlengmail aan; daarin kiest de werkgever verlengen (90 dagen erbij) of sluiten. Alleen betaalde vacatures (Uitgelicht en bureaus) kun je verlengen; een gratis vacature staat maximaal 45 dagen online (besluit Frans, 3-11-2026), en de mail biedt dan Uitgelicht aan. De keuze komt in de Sheet (kolom "Verlengen of sluiten") en de workflow past `data/vacatures.json` binnen een uur aan (`ingevuld`, `sluit`, `herinnerd`). Verlengen van Uitgelicht (€ 49) of door een bureau (€ 19) wordt opnieuw gefactureerd; de redactie krijgt daar een mail over.
- Voorwaarden: `/voorwaarden-vacatures/` (gemaakt door `tools/vacatures.py`).
- Filters op `/vacatures/`: soort werk (knoppen), en zoeken, plaats, dienstverband, uren, jouw opleiding en thuiswerken. Een keuzelijst staat er alleen als er iets te kiezen valt.
- Het formulier vraagt geen KvK-nummer (besluit Frans, 3-11-2026).
- Nog niet gebouwd: pagina's per soort werk en plaats, blok op de homepage, Indexing API.

### Bedrijvengids (in opbouw)

`python tools/bedrijvengids.py` bouwt de startpagina `/bedrijvengids/` (kaart met alle bedrijven, Leaflet + OpenStreetMap),
de categoriepagina's en een pagina per bedrijf. Bronnen: de oude Listdom-gids (WordPress-export) en OpenStreetMap/Overture
(`/mnt/project-files/advies/osm-bedrijvengids/`). Bedrijven zonder eigen tekst krijgen een pagina met `noindex`, tot er een
eigen beschrijving is. Teksten, openingstijden en kenmerken komen uit de websitescan (`tools/bedrijven_scan.py`, workflow *Bedrijven scannen*) in `data/bedrijvengids-scan.json`: status `voorstel` staat als concept online (noindex), `goedgekeurd` gaat Google in, `verwijderd` haalt het bedrijf uit de gids.

Betaalde pakketten staan in `data/bedrijvengids-pakketten.json` (pakket, betaald_tot, logo, fotos, knop, actie). Foto's van Uitgelicht en Partner (tot 10) komen per mail binnen (afspraak met Frans, okt 2026): zet ze in `assets/uploads/bedrijvengids/<slug>/` en de paden in `fotos`; de eerste wordt de hoofdfoto, de rest staat in een carrousel op de bedrijfspagina. Uitgelicht = bovenaan de categorie, maximaal 3, volgorde wisselt per dag; na `betaald_tot` valt het bedrijf bij de nachtelijke herbouw (workflow *Agenda*) terug naar gratis. Elke gratis pagina heeft een knop *Dit is mijn bedrijf* naar het aanmeldformulier met de gegevens al ingevuld. Zo'n aanmelding is een wijziging van een bestaande vermelding: de mail aan de redactie zet de huidige gegevens (`data/bedrijvengids-vermeldingen.json`) naast de ingestuurde en zegt of het e-mailadres bij de website hoort. Na akkoord zet `tools/aanmeldingen.py` de wijziging in `data/bedrijvengids-wijzigingen.json`; die gaat voor op scan en oude gids. Voorstel voor de categorieën:
`/mnt/project-files/advies/bedrijvengids-categorieen.md`.

### Bedrijvengids: beslissingen en de jaarlijkse herscan

Alle beslissingen van de redactie staan in bestanden, zodat een nieuwe scan ze niet ongedaan maakt:

- `data/bedrijvengids-scan.json`: per bedrijf de status. `voorstel` = tekst uit de scan, staat sinds de livegang (26-10-2026) gewoon in Google; `goedgekeurd` = tekst en kenmerken akkoord, `verwijderd` = uit de gids, met `reden` (wie en wanneer). Een verwijderd bedrijf komt nooit vanzelf terug, ook niet via een nieuwe scan of een claim; alleen door de status met de hand te veranderen.
- `data/bedrijvengids-correcties.json`: adressen en ligging die de redactie heeft verbeterd (gaan voor op oude gids en OpenStreetMap).
- `data/bedrijvengids-websites.json`: uitkomst van de wekelijkse websitecontrole; zonder werkende website valt een bedrijf vanzelf uit de gids.
- `data/bedrijvengids-wijzigingen.json`: goedgekeurde claims (*Dit is mijn bedrijf*), gaan voor op alles.

Jaarlijkse herscan (bijvoorbeeld oktober 2027): Actions > *Bedrijven scannen* met categorie `sportschool` en `opnieuw` = `ja`. Goedgekeurde bedrijven krijgen dan een nieuw voorstel (de pagina toont het als concept tot de redactie het goedkeurt), verwijderde blijven weg, nieuwe bedrijven uit OpenStreetMap worden meegenomen. Daarna een datacheck zoals in `docs/datacheck-sportscholen-2026-10.md`: adres op de eigen site, geen sportschool, twijfel of open, twijfelachtige kenmerken.

### Bedrijvengids: standaard voor elke nieuwe categorie (afgesproken met Frans, 23-10-2026)

Zo is de categorie sportscholen opgezet; elke volgende categorie gaat op dezelfde manier, zodat Frans niet meerdere rondes hoeft te doen:

1. **Verzamelen** (`tools/bronnen_verzamelen.py <categorie>`): de bedrijven uit de oude gids plus OpenStreetMap en Overture Maps voor die categorie. Dubbelen worden samengevoegd. Meteen eruit, met de reden in `advies/osm-bedrijvengids/<categorie>-uitgefilterd.csv`: permanent gesloten volgens Overture, geen (eigen) website (alleen Facebook, Thuisbezorgd e.d.), onzekere bron, of een naam die bij een andere categorie hoort (bakkerij, cafetaria). Voeg de categorie toe aan `BRONNEN` in dat script en aan `CATEGORIEEN` in `tools/bedrijvengids.py`.
2. **Websitecontrole** (`tools/websites_controleren.py`): geen website of een dode website = automatisch uit de gids.
3. **Scan** van de eigen website (`tools/bedrijven_scan.py`, workflow *Bedrijven scannen* met de categorie): tekst in de afgesproken stijl (warm, je/jij, tip van een lokale vriend, geen claims die niet te controleren zijn), kenmerken alleen als de site ze noemt (eigen lijst per categorie in `PER_CATEGORIE`), openingstijden alleen als ze leesbaar op de site staan.
4. **Automatisch uitfilteren, met reden in de scan** (gebeurt in de scan zelf): site niet uit te lezen, gestopt volgens de eigen site of te weinig informatie = status `verwijderd` met een reden die met "automatisch:" begint. Past het niet in de categorie (een cafetaria tussen de restaurants), dan komt het in `niet_in` en verschijnt het later bij de juiste categorie. Betalende bedrijven worden nooit automatisch verwijderd.
5. **Datacheck** voor Frans, één lijst (`docs/datacheck-<categorie>-<jaar-maand>.md`): adres op de eigen site wijkt af, twijfelachtige kenmerken, wat er is uitgefilterd en waarom. Frans beslist alles in één keer; de besluiten gaan in de databestanden en in `docs/`.

**Google als tweede bron (besluit Frans, 23-10-2026):** geen Google Places API. De voorwaarden van Google Maps Platform (artikel 3.2.3) verbieden gebruik "in a listings or directory service", het bewaren van gegevens, teksten maken op basis van Google-content (zoals reviews) en Places-gegevens naast een niet-Google-kaart. In plaats daarvan heeft elke bedrijfspagina een gewone link "Bekijk de reviews op Google Maps" (zonder API of sleutel), en gebruiken we voor "permanent gesloten" het veld `operating_status` van Overture Maps.

6. **Daarna** de goedgekeurde teksten live, plus de indeling van de categoriepagina (alles gelijk, alleen Uitgelicht valt op) en het blok onder de blogs over dat onderwerp.

**Subpagina's (besluit Frans, 25-10-2026):** veelgezochte onderwerpen binnen een categorie (binnenuitjes, sushi, pizza, Chinees, ontbijt en brunch, high tea, tapas, all-you-can-eat, sauna en spa, barbershops) krijgen een eigen pagina onder `/bedrijvengids-categorie/<onderwerp>/`. Ze staan in `SUBCATEGORIEEN` in `tools/bedrijvengids.py` en tonen de bedrijven van de oudercategorieën die op naam, keuken of kenmerk passen; er is geen eigen verzameling of scan voor nodig. Een nieuw onderwerp toevoegen = een regel in die lijst. Bowlen, escape rooms, lasergamen en trampolineparken blijven bij Uitjes, ook als de scan ze een eigen soort geeft.


## IndexNow (Bing)

Nieuwe en gewijzigde pagina's worden automatisch gemeld bij [IndexNow](https://www.indexnow.org), zodat Bing (en
Yandex, Seznam, Naver) ze snel opnieuw ophalen. De workflow `IndexNow melden` draait na elke publicatie van GitHub Pages
en meldt de pagina's uit `sitemap.xml` die sinds de tag `indexnow-gemeld` zijn gewijzigd (`tools/indexnow.py`). De
sleutel staat in `9bfe479a53559268de2f355760b6383c.txt` in de hoofdmap: niet verwijderen of hernoemen. Handmatig
proberen zonder te melden: `python tools/indexnow.py --droog`.

`tools/build.py` houdt daarnaast elke `<title>` op hoogstens 70 tekens en meldt pagina's in de sitemap met meer of
minder dan één `<title>` of `<h1>`, of zonder meta description.

## Webshop (eerste versie, nog dicht)

`python tools/webshop.py` bouwt `/webshop/` (overzicht), `/webshop/<categorie>/`, `/webshop/<product>/`, de winkelwagen,
een bedankpagina en `/webshop/voorwaarden/` uit `data/webshop.json`. Zolang `"open": false` staat in de instellingen
heeft elke pagina noindex, staat de winkel niet in de sitemap of de zoekfunctie en is er geen link in het menu.

- **Soorten producten:** `eigen` (wij versturen het, bijv. een poster), `dienst` (voor ondernemers, bijv. vacature
  uitgelicht; prijs ook excl. btw) en `partner` (affiliatelink naar bol.com e.d., knop met `rel="sponsored nofollow"`,
  klik telt als `partnerlink` in Google Analytics). De producten die er nu in staan zijn voorbeelden (`"voorbeeld": true`).
- **Beheer:** tabblad *Webshop* in de Google Sheet van de formulieren (kopregel maakt `installeer`). Eén product per regel:
  naam, soort, categorie, prijs incl. btw, btw %, korte tekst, tekst, foto's (Drive-links of internetadressen), opties
  (`Papier: Mat, Glans` voor een keuzelijst, of alleen een vraag voor een tekstveld), voorraad (leeg = onbeperkt),
  verzenden, partner, partnerlink, volgorde en actief. Elk uur zet `python tools/webshop.py --ophalen` (workflow
  *Aanmeldingen publiceren*) het tabblad in `data/webshop.json`, met de foto's als webp in `assets/uploads/webshop/`.
  Is het tabblad leeg, dan blijft `data/webshop.json` zoals het is.
- **Bestellen en betalen:** de winkelwagen staat in de browser. Afrekenen gaat naar het Apps Script (`form=bestelling`),
  dat de prijzen narekent met `data/webshop.json` op GitHub, de bestelling in het tabblad *Bestellingen* zet en een
  betaling bij Mollie maakt (iDEAL, Bancontact, creditcard). Scripteigenschappen: `MOLLIE_API_KEY` (live, als de winkel
  open is) en `MOLLIE_TEST_API_KEY` (testbetalingen zolang hij dicht is). Zonder sleutel krijgen klant en redactie een
  mail en stuurt de redactie zelf een betaalverzoek. Na betaling: status *Betaald*, voorraad in het tabblad omlaag,
  bevestiging aan de klant, mail aan de redactie. Bestellingen worden niet opgeruimd (7 jaar bewaarplicht).
- **Open zetten:** voorwaarden nalopen, voorbeeldproducten vervangen, Mollie live-sleutel instellen, `"open": true`,
  en een link in het menu of de footer.

## Engels en Duits voor toeristen (/en/ en /de/)

Geen vertaling van de hele site, maar een eigen set pagina's voor bezoekers, met een eigen homepage per taal.
`tools/toerist.py` bouwt ze uit `data/toerist/en.json` en `data/toerist/de.json` (homepage, groepen, praktische info en per
pagina titel, omschrijving, foto's, FAQ en vertalingen) en de tekst per pagina in `data/toerist/<taal>/<slug>.html`.
Foto's komen uit `data/toerist/fotos.json`; `<!-- foto 1 -->` in de tekst wordt de eerste foto uit `fotos`.

- **Nieuwe pagina**: voeg hem toe aan `paginas` en aan een groep op de homepage, schrijf de tekst, en draai
  `python3 tools/toerist.py && python3 tools/build.py`. toerist.py waarschuwt voor kapotte links en pagina's die niet
  op de homepage staan.
- **Koppelen aan een Nederlandse pagina**: zet `"vertalingen": {"nl": "/pad/", "de": "<slug>"}` bij de pagina. toerist.py
  schrijft `data/toerist/hreflang.json` en build.py zet de hreflang-links op alle pagina's van die groep, ook de
  Nederlandse. De taalkeuze in de kop springt dan naar de vertaling, anders naar /en/ of /de/.
- Kop en voet (`partials/header-en.html` enz.) maakt toerist.py uit de Nederlandse; pas die niet met de hand aan.
- De zoekwoorden staan in `advies/seo/zoekwoorden-toeristen-en-de.md` in de projectmap.

## Seizoensartikelen

Artikelen over terugkerende momenten (kerst, oud en nieuw, carnaval, Koningsdag, de Vierdaagse en de Vierdaagsefeesten,
schoolvakanties enzovoort) worden op vaste momenten bijgewerkt naar de data en feiten van dat jaar. De kalender staat in
`data/seizoenskalender.json`: per onderwerp de pagina's (Nederlands, Engels, Duits), de officiële bronnen en de rondes
(`voorbereiden` ruim voor het seizoen, `controle` vlak ervoor, `na afloop` om de verleden tijd eruit te halen).
Een geplande taak draait op de 1e en 15e van elke maand. Wat er gedaan is, staat in `data/seizoenskalender-log.json`.

```bash
python3 tools/seizoenskalender.py              # welke rondes nu aan de beurt zijn
python3 tools/seizoenskalender.py --kalender   # de hele kalender per datum
python3 tools/seizoenskalender.py --controleer # bestaan alle pagina's nog?
python3 tools/seizoenskalender.py --klaar kerst 11-15 "data Winterburg en kerstmarkten 2027 nagekeken (PR #123)"
```

**Jaarwissel in de titels.** Veel gidsen hebben het jaar tussen haakjes in de titel, zoals "De 10 beste bakkers in
Nijmegen (2026)". Op 27 december zet `.github/workflows/jaarwissel.yml` dat met `tools/jaarwissel.py` op het nieuwe jaar
(titel, og:title en de bronnen in `data/seo-artikelen.csv`, `data/gidsen.json`, `tools/paginas.py` en `llms.txt`).
Alleen het jaar tussen haakjes verandert; een jaar dat over de inhoud gaat schrijf je dus zonder haakjes ("Kermis
Nijmegen 2027") of zet je in `UITZONDERINGEN` in het script. Proberen kan met `python3 tools/jaarwissel.py --proef`.

Werkwijze per ronde:

1. **Feiten alleen uit officiële bronnen**: de site van de organisator, de gemeente (nijmegen.nl, lokaleregelgeving.overheid.nl)
   of de Rijksoverheid. Nieuwssites gelden alleen als aanvulling. Is een datum nog niet bekend gemaakt, schrijf dan
   "de data worden meestal in <maand> bekend" en laat het oude jaar niet staan als nieuwe datum. Niets verzinnen.
2. **Waar de tekst staat**: heeft het artikel een `data/nieuwe-artikelen/<slug>.json`, pas dan dat bestand aan en draai
   `python3 tools/import_wordpress.py && python3 tools/build.py`. Engelse en Duitse pagina's staan in
   `data/toerist/<taal>/<slug>.html` (titel en omschrijving in `data/toerist/<taal>.json`): draai daarna
   `python3 tools/toerist.py && python3 tools/build.py`. De overige artikelen zijn met de hand gemaakt: pas
   `<slug>/index.html` aan (de tekst in `<article>`, plus titel, meta description, Open Graph en structured data) en draai
   `python3 tools/build.py`.
3. **Ook elders**: zoek het oude jaar en de oude data ook in `data/seo-artikelen.csv`, `data/gidsen.json`,
   `data/bezoekers.json` en de andere pagina's van hetzelfde onderwerp, en zet de veelgestelde vragen bij.
4. **Afmelden** met `--klaar`, zodat de ronde niet nog een keer komt. Een gemiste ronde blijft 45 dagen aan de beurt.
