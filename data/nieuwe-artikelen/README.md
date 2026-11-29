# Nieuwe artikelen

Artikelen die niet uit de WordPress-export komen. Eén JSON-bestand per artikel, in dezelfde vorm als een WordPress-bericht:

- `slug`, `title.rendered`, `date`, `modified`, `content.rendered` (de HTML van de tekst), `categories` (leeg laten)
- optioneel `uitgelicht`: `{"src", "w", "h", "alt"}`. Zonder uitgelichte foto wordt de eerste foto uit de tekst de foto op de kaartjes.
- optioneel `foto_achteraan`: `true` laat dit artikel als laatste een kaartfoto kiezen. Gebruikt het een foto die al bij een ander artikel op het kaartje staat, dan houdt dat andere artikel hem en krijgt dit artikel de volgende vrije foto uit de tekst (of geen).
- optioneel `taal`: `"en"` of `"de"` voor een artikel in een andere taal. Dat zet `lang`, `og:locale`, `hreflang` en `inLanguage` goed. Zonder dit veld is het Nederlands.

`tools/import_wordpress.py` leest ze mee met de berichten uit WordPress. Zet het artikel ook in
`data/indeling-artikelen.csv` (rubriek) en `data/seo-artikelen.csv` (zoekwoord, titel en meta description).
Foto's: zet de webp in `assets/uploads/<jaar>/<maand>/` en verwijs ernaar als
`https://www.nijmegenonline.nl/wp-content/uploads/<jaar>/<maand>/<naam>.jpg`; build.py maakt daar de lokale webp van.
Vermeld de bron van vrije foto's in een `<figcaption>` en in `data/fotoregister.json`.
