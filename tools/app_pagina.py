"""Pagina /nijmegenonline-app/: zo zet je NijmegenOnline als app op je telefoon (verzoek Frans 29-11-2026).

Er is geen app in de App Store of Play Store: de site zelf is een web-app (PWA, zie manifest.webmanifest en sw.js).
Bezoekers zetten hem op hun beginscherm en openen hem dan zonder adresbalk, met snelkoppelingen naar de agenda en
het nieuws. Deze pagina legt de stappen uit voor iPhone en Android. De knop "Installeren" verschijnt alleen als de
browser dat aanbiedt (Chrome en Edge op Android); het script daarvoor staat in partials/footer.html, net als de
kleine tip onderaan het scherm die op telefoons naar deze pagina wijst.

Gebruik: python tools/app_pagina.py && python tools/build.py
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from paginas import pagina  # noqa: E402

PAD = "nijmegenonline-app"

# Pictogrammen zoals de knoppen er op de telefoon uitzien, zodat bezoekers ze herkennen
DEEL = ('<svg class="app-pictogram" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v12M8 7l4-4 4 4"/>'
        '<path d="M8.5 10H6.5A1.5 1.5 0 0 0 5 11.5v8A1.5 1.5 0 0 0 6.5 21h11a1.5 1.5 0 0 0 1.5-1.5v-8A1.5 1.5 0 0 0 17.5 10h-2"/></svg>')
PLUS = ('<svg class="app-pictogram" viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="4" width="16" height="16" rx="3.5"/>'
        '<path d="M12 8.5v7M8.5 12h7"/></svg>')
PUNTJES = ('<svg class="app-pictogram" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="5.5" r="1.3"/>'
           '<circle cx="12" cy="12" r="1.3"/><circle cx="12" cy="18.5" r="1.3"/></svg>')

INHOUD = """        <h1>Zet NijmegenOnline op je telefoon</h1>
        <div class="inhoud-tekst">
          <p class="app-intro">Met één tik op je beginscherm zie je wat er vandaag te doen is en lees je het laatste nieuws uit Nijmegen. Je hebt er geen app uit de App Store of Play Store voor nodig: je zet de site zelf op je telefoon. Het kost niets, je hoeft geen account te maken en het neemt bijna geen ruimte in.</p>

          <p class="app-knop" data-installeer hidden><button type="button" class="knop">NijmegenOnline installeren</button></p>

          <section class="app-stappen" id="iphone" data-platform="ios">
            <h2>iPhone en iPad</h2>
            <ol>
              <li>Open <strong>www.nijmegenonline.nl</strong> in <strong>Safari</strong>.</li>
              <li>Tik op de knop <strong>Deel</strong> {deel}. Die staat onderaan het scherm, of bovenaan op een iPad. Zie je hem niet? Tik dan eerst op de drie puntjes <strong>&middot;&middot;&middot;</strong> naast het adres.</li>
              <li>Scroll een stukje omlaag en tik op <strong>Zet op beginscherm</strong> {plus}.</li>
              <li>Tik rechtsboven op <strong>Voeg toe</strong>.</li>
            </ol>
            <p>Het blauwe NijmegenOnline-icoon staat nu tussen je apps. Gebruik je Chrome of een andere browser op je iPhone? Dan werkt het ook: tik op de deelknop {deel} naast of onder het adres en kies <strong>Zet op beginscherm</strong>.</p>
          </section>

          <section class="app-stappen" id="android" data-platform="android">
            <h2>Android</h2>
            <ol>
              <li>Open <strong>www.nijmegenonline.nl</strong> in <strong>Chrome</strong>.</li>
              <li>Tik rechtsboven op de drie puntjes {puntjes}.</li>
              <li>Tik op <strong>App installeren</strong> of <strong>Toevoegen aan startscherm</strong>.</li>
              <li>Tik op <strong>Installeren</strong>.</li>
            </ol>
            <p>Gebruik je <strong>Samsung Internet</strong>? Tik dan onderaan op het menu (de drie streepjes) en kies <strong>Pagina toevoegen aan</strong> en dan <strong>Startscherm</strong>.</p>
            <p>Tip: houd het icoon even ingedrukt, dan spring je meteen naar de <strong>agenda</strong> of het <strong>nieuws</strong>.</p>
          </section>

          <h2>Wat heb je eraan?</h2>
          <ul>
            <li><strong>Snel bij de agenda en het nieuws:</strong> geen adres meer typen of zoeken, gewoon het icoon aantikken. Onderaan het scherm staan de knoppen Agenda, Bedrijven, Nieuws, Vacatures en Zoeken.</li>
            <li><strong>Altijd actueel:</strong> je ziet steeds de nieuwste versie van de site. Bijwerken via een appwinkel is niet nodig.</li>
            <li><strong>Ook zonder internet:</strong> pagina's die je al hebt bekeken, kun je ook in de trein of zonder bereik teruglezen.</li>
            <li><strong>Privacy:</strong> de app vraagt geen toegang tot je contacten, foto's of locatie. Het is dezelfde site, alleen zonder adresbalk.</li>
          </ul>

          <h2>Weer verwijderen</h2>
          <p>Houd het icoon ingedrukt en kies <strong>Verwijder app</strong> (iPhone) of <strong>Verwijderen</strong> / <strong>Installatie ongedaan maken</strong> (Android), net als bij elke andere app.</p>

          <h2>Lukt het niet?</h2>
          <p>Zie je de knop <strong>Zet op beginscherm</strong> niet, kijk dan of je een recente versie van iOS of Android hebt en of je de site in Safari (iPhone) of Chrome (Android) open hebt. Kom je er niet uit? <a href="../kom-in-contact/">Laat het ons weten</a>, dan helpen we je.</p>
        </div>
  <script>
    /* Zet de stappen voor de telefoon van de bezoeker bovenaan en markeer ze */
    (function () {
      var ua = navigator.userAgent, ios = /iPhone|iPad|iPod/.test(ua) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
      var soort = ios ? "ios" : /Android/.test(ua) ? "android" : "";
      var blok = soort && document.querySelector('.app-stappen[data-platform="' + soort + '"]');
      if (!blok) return;
      blok.classList.add("app-stappen--jouw");
      var eerste = document.querySelector(".app-stappen");
      if (eerste !== blok) eerste.parentNode.insertBefore(blok, eerste);
    })();
  </script>""".replace("{deel}", DEEL).replace("{plus}", PLUS).replace("{puntjes}", PUNTJES)


def main():
    beschrijving = ("Zet NijmegenOnline als app op je iPhone of Android-telefoon, zonder App Store of Play Store. "
                    "Zo heb je de agenda en het nieuws uit Nijmegen met één tik bij de hand.")
    html = pagina("Zet NijmegenOnline op je telefoon", beschrijving, PAD, "App op je telefoon", INHOUD)
    d = ROOT / PAD
    d.mkdir(exist_ok=True)
    (d / "index.html").write_text(html, encoding="utf-8")
    print("App-pagina gemaakt: %s/" % PAD)


if __name__ == "__main__":
    main()
