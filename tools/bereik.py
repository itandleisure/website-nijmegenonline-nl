"""Bereik van NijmegenOnline voor adverteerders (besluit Frans 30-11-2026): drie cijfers voor de hele site.

  - bezoekers per maand  (Google Analytics, totalUsers over de laatste 30 dagen)
  - bezoekers per jaar   (Google Analytics, totalUsers over de laatste 365 dagen) en paginaweergaven per jaar
  - vertoningen in Google per maand (Search Console, laatste 28 dagen met gegevens)

Alles wordt naar beneden afgerond ("ruim 11.000"), want een deel van het verkeer is van bots. Lukt een meting niet
(bijv. geen toegang tot Search Console), dan blijft het vorige cijfer staan; zonder cijfer verdwijnt die tegel.
Eerder waren er cijfers per bedrijvengids-categorie (tools/gidsbezoek.py); die vond Frans te klein, dus die zijn weg.

Schrijft data/bereik.json en vult de adverteerpagina (tussen <!-- bereik --> en <!-- /bereik -->). De gidspagina's
krijgen de regel met bezoekers per maand bij de nachtelijke herbouw (bedrijvengids.py leest data/bereik.json).
Draait op de 1e van elke maand via .github/workflows/bereik.yml.

Omgeving: GA_SERVICE_ACCOUNT_JSON of GSC_SERVICE_ACCOUNT_JSON (Lezer op GA4-property 337370292, en voor de
vertoningen ook gebruiker van de Search Console-property).
Gebruik: python tools/bereik.py            # meten en de adverteerpagina vullen
         python tools/bereik.py --invullen # alleen de adverteerpagina vullen uit data/bereik.json
"""
import datetime
import json
import os
import pathlib
import re
import sys
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parent.parent
BESTAND = ROOT / "data" / "bereik.json"
ADVERTEREN = ROOT / "adverteren-bij-nijmegenonline" / "index.html"
MAANDEN = ["januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus", "september",
           "oktober", "november", "december"]


def laden():
    return json.loads(BESTAND.read_text(encoding="utf-8")) if BESTAND.exists() else {}


def afgerond(n):
    """Naar beneden: 11.463 -> 11.000, 72.124 -> 70.000, 95.857 -> 95.000, 191.000 -> 190.000."""
    stap = 100 if n < 10000 else 1000 if n < 50000 else 5000 if n < 100000 else 10000
    return n // stap * stap


def getal(n):
    return "{:,}".format(n).replace(",", ".")


def ruim(n):
    """'ruim 11.000', of None zonder cijfer."""
    if not n:
        return None
    r = afgerond(n)
    return ("ruim " if r < n else "") + getal(r)


def ga_meten(tok, api, van, tot):
    import requests
    body = {"dateRanges": [{"startDate": van.isoformat(), "endDate": tot.isoformat()}],
            "metrics": [{"name": "totalUsers"}, {"name": "screenPageViews"}]}
    r = requests.post(api, headers={"Authorization": "Bearer " + tok}, json=body, timeout=120)
    r.raise_for_status()
    rij = r.json()["rows"][0]["metricValues"]
    return int(rij[0]["value"]), int(rij[1]["value"])


def gsc_vertoningen(van, tot):
    import requests
    from google.auth.transport.requests import Request
    from google.oauth2 import service_account
    info = os.environ.get("GSC_SERVICE_ACCOUNT_JSON") or os.environ.get("GA_SERVICE_ACCOUNT_JSON") or ""
    prop = json.loads((ROOT / "data" / "statistiek-instellingen.json").read_text(encoding="utf-8"))["search_console_property"]
    cred = service_account.Credentials.from_service_account_info(
        json.loads(info[info.find("{"):info.rfind("}") + 1]), scopes=["https://www.googleapis.com/auth/webmasters.readonly"])
    cred.refresh(Request())
    url = "https://www.googleapis.com/webmasters/v3/sites/%s/searchAnalytics/query" % urllib.parse.quote(prop, safe="")
    r = requests.post(url, headers={"Authorization": "Bearer " + cred.token}, timeout=120,
                      json={"startDate": van.isoformat(), "endDate": tot.isoformat()})
    r.raise_for_status()
    rijen = r.json().get("rows", [])
    return int(rijen[0]["impressions"]) if rijen else None


def meten():
    sys.path.insert(0, str(ROOT / "tools"))
    import klantrapport as k  # token() en API voor GA4
    data = laden()
    vandaag = datetime.date.today()
    gisteren = vandaag - datetime.timedelta(days=1)
    tok = k.token()
    maand, _ = ga_meten(tok, k.API, gisteren - datetime.timedelta(days=29), gisteren)
    jaar, weergaven = ga_meten(tok, k.API, gisteren - datetime.timedelta(days=364), gisteren)
    data.update({"bezoekers_maand": maand, "bezoekers_jaar": jaar, "weergaven_jaar": weergaven,
                 "gemeten": vandaag.isoformat()})
    try:
        tot = vandaag - datetime.timedelta(days=3)   # Search Console loopt een paar dagen achter
        v = gsc_vertoningen(tot - datetime.timedelta(days=27), tot)
        if v:
            data.update({"vertoningen_google_maand": v, "vertoningen_gemeten": vandaag.isoformat()})
    except Exception as e:  # geen toegang of geen sleutel: vorig cijfer houden
        print("Search Console overgeslagen: %s" % str(e)[:200], file=sys.stderr)
    data["_uitleg"] = ("Bereik van de hele site, gemaakt door tools/bereik.py. Op de site naar beneden afgerond.")
    BESTAND.write_text(json.dumps(dict(sorted(data.items())), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("Bereik: %s bezoekers per maand, %s per jaar, %s weergaven per jaar, %s vertoningen in Google per maand"
          % (maand, jaar, weergaven, data.get("vertoningen_google_maand", "-")))
    return data


def regel(root, data=None):
    """Voor de gidspagina's: 'Ruim 11.000 bezoekers per maand ...', of '' zonder cijfer."""
    data = laden() if data is None else data
    n = ruim(data.get("bezoekers_maand"))
    if not n:
        return ""
    return ('          <p class="bereik-regel"><strong>NijmegenOnline trekt %s bezoekers per maand.</strong> '
            '<a href="%sadverteren-bij-nijmegenonline/#bereik">Bekijk ons bereik</a></p>' % (n, root))


def blok(root="../", data=None):
    """Drie tegels voor de adverteerpagina. Leeg zonder metingen."""
    data = laden() if data is None else data
    tegels = []
    if data.get("bezoekers_maand"):
        tegels.append((ruim(data["bezoekers_maand"]), "bezoekers per maand"))
    if data.get("bezoekers_jaar"):
        tegels.append((ruim(data["bezoekers_jaar"]), "bezoekers per jaar, samen goed voor %s paginaweergaven"
                       % ruim(data["weergaven_jaar"])))
    if data.get("vertoningen_google_maand"):
        tegels.append((ruim(data["vertoningen_google_maand"]), "keer per maand te zien in Google"))
    if not tegels:
        return ""
    d = datetime.date.fromisoformat(data["gemeten"])
    li = "\n".join('          <li><strong>%s</strong><span>%s</span></li>' % t for t in tegels)
    return ('        <h2 id="bereik">Ons bereik</h2>\n        <ul class="bereik">\n%s\n        </ul>\n'
            '        <p class="bron">Gemeten met Google Analytics%s, bijgewerkt in %s %d. Afgerond naar beneden. '
            'Dit zijn cijfers van de hele site, geen belofte voor jouw pagina.</p>\n'
            % (li, " en Google Search Console" if data.get("vertoningen_google_maand") else "", MAANDEN[d.month - 1], d.year))


def invullen(data=None):
    if not ADVERTEREN.exists():
        return
    s = ADVERTEREN.read_text(encoding="utf-8")
    nieuw = re.sub(r"<!-- (?:bereik|gidsbezoek) -->.*?<!-- /(?:bereik|gidsbezoek) -->",
                   lambda m: "<!-- bereik -->\n%s        <!-- /bereik -->" % blok("../", data), s, flags=re.S)
    if "<!-- bereik -->" not in nieuw:
        print("Let op: geen <!-- bereik -->-plek op de adverteerpagina gevonden", file=sys.stderr)
    ADVERTEREN.write_text(nieuw, encoding="utf-8")


if __name__ == "__main__":
    invullen(None if "--invullen" in sys.argv else meten())
