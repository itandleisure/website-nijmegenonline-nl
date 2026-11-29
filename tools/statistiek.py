"""Meet hoe NijmegenOnline scoort in Google en in AI-antwoorden en bewaart dat versleuteld voor /statistiek/.

Elke run (wekelijks, zie .github/workflows/statistiek.yml) voegt een meetpunt toe:
1. Search Console: klikken, vertoningen en gemiddelde positie per week (16 maanden terug), plus de beste
   zoekwoorden en pagina's van de laatste 28 dagen. Overgeslagen als GSC_SERVICE_ACCOUNT_JSON ontbreekt.
2. Zoekwoorden: positie in Google (top 50, nl-NL) voor de vaste lijst uit data/statistiek-instellingen.json,
   of NijmegenOnline als bron in het AI-overzicht bovenaan staat, en wie er op 1-3 staan (DataForSEO SERP).
   Daarbij het maandelijkse zoekvolume per zoekwoord (elke 90 dagen ververst), zodat de pagina het geschatte
   zoekverkeer kan uitrekenen, en een controle of de pagina die Google toont nog bestaat en niet doorverwijst.
3. AI-antwoorden: de vaste vragen aan ChatGPT, Gemini, Perplexity en Claude (met zoeken op internet), en of
   NijmegenOnline genoemd of als bron gelinkt wordt (DataForSEO AI Optimization). Alleen als de vorige
   AI-meting ouder is dan "ai_elke_dagen", omdat dit het duurste deel is.
4. Bing Webmaster Tools: klikken en vertoningen in Bing per week, plus de beste zoekwoorden en pagina's en
   hoeveel pagina's Bing in de index heeft. Overgeslagen als BING_WEBMASTER_API_KEY ontbreekt.
5. Microsoft Clarity: per dag het aantal sessies (echte bezoekers en bots apart), scrolldiepte, actieve tijd,
   dead/rage clicks en de meest bezochte pagina's. Clarity geeft maar 1 tot 3 dagen terug per opvraging, dus dit
   draait dagelijks (.github/workflows/clarity.yml). Overgeslagen als CLARITY_API_TOKEN ontbreekt.
6. Google Analytics (GA4): bezoek per apparaat (mobiel, desktop, tablet). Per week de sessies (16 weken terug)
   en over de laatste 28 dagen per apparaat: sessies, betrokkenheid, tijd, pagina's per bezoek, kliks naar
   bedrijven en partners, en de meest bezochte pagina's. Met het serviceaccount uit GA_SERVICE_ACCOUNT_JSON of
   GSC_SERVICE_ACCOUNT_JSON (rol Lezer op de property, net als voor tools/klantrapport.py).

Alles staat in statistiek/data.json, versleuteld met AES-GCM (sleutel via PBKDF2 uit STATISTIEK_WACHTWOORD).
De repo is openbaar, dus zonder wachtwoord is er niets te lezen; de pagina ontsleutelt in de browser.

Omgeving: STATISTIEK_WACHTWOORD (verplicht), DATAFORSEO_LOGIN + DATAFORSEO_PASSWORD, GSC_SERVICE_ACCOUNT_JSON,
BING_WEBMASTER_API_KEY, CLARITY_API_TOKEN.
Gebruik: python tools/statistiek.py [--alleen gsc,zoekwoorden,ai,bing,clarity,apparaten] [--ai-forceren]
"""
import base64
import collections
import concurrent.futures
import datetime
import json
import os
import pathlib
import re
import sys
import urllib.parse

import requests
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

ROOT = pathlib.Path(__file__).resolve().parent.parent
INSTELLINGEN = json.loads((ROOT / "data" / "statistiek-instellingen.json").read_text(encoding="utf-8"))
BESTAND = ROOT / "statistiek" / "data.json"
DOMEIN = INSTELLINGEN["domein"]
NAAM = re.compile(r"nijmegen\s?online", re.I)
API = "https://api.dataforseo.com/v3/"
ITERATIES = 250000
VANDAAG = datetime.date.today()


# ---------- versleuteling (zelfde formaat als de pagina met WebCrypto leest) ----------

def sleutel(wachtwoord, zout, iteraties):
    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=zout, iterations=iteraties).derive(wachtwoord.encode())


def openen(wachtwoord):
    if not BESTAND.exists():
        return {"zoekwoorden": [], "ai": [], "gsc": None, "bing": None, "clarity": []}
    pakket = json.loads(BESTAND.read_text(encoding="utf-8"))
    zout, iv, data = (base64.b64decode(pakket[k]) for k in ("salt", "iv", "data"))
    try:
        return json.loads(AESGCM(sleutel(wachtwoord, zout, pakket["iter"])).decrypt(iv, data, None))
    except InvalidTag:
        sys.exit("statistiek/data.json is met een ander wachtwoord versleuteld dan STATISTIEK_WACHTWOORD. "
                 "Zet het oude wachtwoord terug, of verwijder data.json om opnieuw te beginnen.")


def opslaan(gegevens, wachtwoord):
    zout, iv = os.urandom(16), os.urandom(12)
    data = AESGCM(sleutel(wachtwoord, zout, ITERATIES)).encrypt(iv, json.dumps(gegevens, ensure_ascii=False).encode(), None)
    pakket = {"v": 1, "iter": ITERATIES, "salt": base64.b64encode(zout).decode(), "iv": base64.b64encode(iv).decode(),
              "data": base64.b64encode(data).decode()}
    BESTAND.write_text(json.dumps(pakket) + "\n", encoding="utf-8")


# ---------- DataForSEO ----------

def dataforseo(pad, taak):
    login, wachtwoord = os.environ.get("DATAFORSEO_LOGIN"), os.environ.get("DATAFORSEO_PASSWORD")
    auth = (login, wachtwoord) if login and wachtwoord else None  # zonder: de Claude-proxy vult het in
    for poging in range(3):
        try:
            r = requests.post(API + pad, json=[taak], auth=auth, timeout=180)
            antwoord = r.json()
            if not antwoord.get("tasks"):  # bijv. 40200 Payment Required: tegoed op, opnieuw proberen helpt niet
                fout = "%s %s" % (antwoord.get("status_code"), antwoord.get("status_message"))
                break
            t = antwoord["tasks"][0]
            if t["status_code"] == 20000:
                return t
            fout = t["status_message"]
        except (requests.RequestException, KeyError, ValueError, TypeError) as e:
            fout = str(e)
    print("  mislukt (%s): %s" % (pad, fout), file=sys.stderr)
    return None


def domein_van(url):
    host = urllib.parse.urlsplit(url or "").hostname or ""
    return host[4:] if host.startswith("www.") else host


def alle_zoekwoorden():
    return [(groep, z) for groep, zoekwoorden in INSTELLINGEN["zoekwoorden"].items() for z in zoekwoorden]


def doorverwijzingen():
    """Vaste 301's uit _redirects, zodat we zien als Google nog een pagina toont die inmiddels doorverwijst.
    Les van /webcam-waalkade/: die stond op 1 en verwees na de livegang naar een artikel zonder webcam."""
    kaart = {}
    pad = ROOT / "_redirects"
    for regel in pad.read_text(encoding="utf-8").splitlines() if pad.exists() else []:
        delen = regel.split()
        if len(delen) >= 2 and delen[0].startswith("/") and not any(t in delen[0] for t in "*:") and delen[1].startswith("/"):
            kaart.setdefault(delen[0], delen[1])
    return kaart


def pagina_status(pad, kaart):
    """'ok', 'doorverwijzing' of 'ontbreekt' voor het pad dat Google toont, gezien vanuit deze repo."""
    pad = pad if pad.endswith("/") else pad + "/"
    if pad in kaart:
        return "doorverwijzing", kaart[pad]
    lokaal = ROOT / pad.strip("/") / "index.html" if pad.strip("/") else ROOT / "index.html"
    if not lokaal.is_file():
        return "ontbreekt", None
    if 'http-equiv="refresh"' in lokaal.read_text(encoding="utf-8", errors="ignore")[:3000]:
        return "doorverwijzing", None
    return "ok", None


PADEN = None  # alle paginapaden in deze repo, om een afgekort pad uit Google aan te vullen


def echt_adres(item):
    """(domein, pad) van een zoekresultaat. Sinds eind oktober 2026 verpakt Google veel resultaten in een
    google.com/goto-link; het echte adres staat dan alleen nog (afgekort) in de broodkruimel, bijv.
    'https://www.nijmegenonline.nl › tapas-eten-in-nijmegen...'. Zonder deze stap lijkt elke site 'google.com'."""
    global PADEN
    url = item.get("url") or ""
    d = domein_van(url)
    if d != "google.com" or "/goto" not in url:
        return d, urllib.parse.urlsplit(url).path
    kruimel = (item.get("breadcrumb") or "").strip()
    if kruimel.startswith("http"):
        delen = [x.strip() for x in kruimel.split("›")]
        d = domein_van(delen[0])
        return d, (pad_uit_kruimel(delen[1:]) if d.endswith(DOMEIN) else "/" + "/".join(delen[1:]))
    naam = (item.get("website_name") or "").lower().replace("\xa0", " ").split("·")[0].replace(" ", "")
    if "nijmegenonline" in naam:
        return DOMEIN, None
    return naam or "google.com", None


def pad_uit_kruimel(delen):
    """Het pad op onze site uit de broodkruimel van Google, of None als dat niet te herleiden is.
    Google kort af ('tapas-eten-in-nijmegen...'), laat alleen het laatste deel zien ('› podia' voor
    /bedrijvengids-categorie/podia/) of toont een menulabel ('› Gidsen'); dat laatste is geen pad."""
    global PADEN
    if PADEN is None:
        PADEN = set()
        for p in ROOT.rglob("index.html"):
            delen_p = p.relative_to(ROOT).parts
            if any(x.startswith(".") or x in ("partials", "tools", "node_modules") for x in delen_p):
                continue
            PADEN.add("/" if len(delen_p) == 1 else "/" + "/".join(delen_p[:-1]) + "/")
    segmenten = [s for s in delen if s and s != "."]
    if not segmenten:
        return "/"
    afgekort = segmenten[-1].endswith("...")
    laatste = segmenten[-1][:-3] if afgekort else segmenten[-1]
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", laatste):
        return None  # menulabel zoals 'Gidsen' of 'Inspiratie opdoen'
    pad = "/" + "/".join(segmenten[:-1] + [laatste]) + "/"
    if afgekort:
        kandidaten = sorted((p for p in PADEN if p.startswith(pad[:-1])), key=len)
        return kandidaten[0] if kandidaten else pad[:-1] + "..."
    if pad in PADEN:
        return pad
    if any(p.startswith(pad) for p in PADEN):
        return None  # alleen de map is zichtbaar ('› bedrijvengids-categorie'), de pagina zelf niet
    kandidaten = sorted((p for p in PADEN if p.endswith("/" + laatste + "/")), key=len)
    return kandidaten[0] if kandidaten else pad


def zoekwoord_meten(zoekwoord):
    t = dataforseo("serp/google/organic/live/advanced", {
        "keyword": zoekwoord, "location_code": 2528, "language_code": "nl", "device": "desktop",
        "depth": 50, "load_async_ai_overview": True})
    if not t:
        return zoekwoord, None, 0
    items = (t["result"] or [{}])[0].get("items") or []
    uitslag = {"pos": None, "url": None, "aio": False, "aio_bron": False, "top": []}
    for item in items:
        if item["type"] == "organic":
            d, pad = echt_adres(item)
            if len(uitslag["top"]) < 3:
                uitslag["top"].append(d)
            if d.endswith(DOMEIN) and uitslag["pos"] is None:
                uitslag["pos"] = item["rank_group"]
                uitslag["url"] = pad
        elif item["type"] == "ai_overview":
            uitslag["aio"] = True
            bronnen = [domein_van(b.get("url")) for b in item.get("references") or []]
            uitslag["aio_bron"] = any(b.endswith(DOMEIN) for b in bronnen)
    return zoekwoord, uitslag, t.get("cost", 0)


def zoekwoorden_meten():
    lijst = alle_zoekwoorden()
    groep_van = dict((z, g) for g, z in lijst)
    kaart = doorverwijzingen()
    posities, kosten = {}, 0
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        for zoekwoord, uitslag, prijs in pool.map(zoekwoord_meten, [z for _, z in lijst]):
            kosten += prijs
            if uitslag:
                uitslag["groep"] = groep_van[zoekwoord]
                if uitslag["url"]:
                    uitslag["status"], uitslag["doel"] = pagina_status(uitslag["url"], kaart)
                posities[zoekwoord] = uitslag
    print("Zoekwoorden: %d van %d gemeten, %d in top 10 ($%.2f)" % (
        len(posities), len(lijst), sum(1 for u in posities.values() if u["pos"] and u["pos"] <= 10), kosten))
    return {"datum": VANDAAG.isoformat(), "posities": posities, "kosten": round(kosten, 3)}


def zoekvolumes_meten(oud):
    """Maandelijks zoekvolume (Google Ads, Nederland) per zoekwoord; ververst als er zoekwoorden bij zijn gekomen
    of de vorige keer langer dan zoekvolume_elke_dagen geleden is. Eén aanvraag voor de hele lijst, een paar cent."""
    zoekwoorden = [z for _, z in alle_zoekwoorden()]
    oud = oud or {}
    dagen = (VANDAAG - datetime.date.fromisoformat(oud["datum"])).days if oud.get("datum") else None
    if dagen is not None and dagen < INSTELLINGEN.get("zoekvolume_elke_dagen", 90) and all(z in oud.get("volumes", {}) for z in zoekwoorden):
        return oud
    t = dataforseo("keywords_data/google_ads/search_volume/live", {
        "keywords": zoekwoorden, "location_code": 2528, "language_code": "nl"})
    if not t:
        return oud
    volumes = dict(oud.get("volumes", {}))
    for rij in t["result"] or []:
        volumes[rij["keyword"]] = rij.get("search_volume") or 0
    print("Zoekvolumes: %d zoekwoorden, samen %s zoekopdrachten per maand ($%.2f)" % (
        len(volumes), format(sum(volumes.get(z, 0) for z in zoekwoorden), ","), t.get("cost", 0)))
    return {"datum": VANDAAG.isoformat(), "volumes": volumes}


# Hoeveel procent van de zoekers klikt op plek 1, 2, 3, ...; daarna 1% voor plek 11-20 en 0,3% voor 21-50.
# Grove gemiddelden, maar genoeg om zoekwoorden met veel volume zwaarder te laten wegen dan kleine.
KLIKKANS = [0.28, 0.15, 0.10, 0.07, 0.05, 0.04, 0.03, 0.025, 0.02, 0.018]


def geschat_verkeer(posities, volumes):
    """Geschat aantal bezoekers per maand uit de gemeten zoekwoorden: zoekvolume x klikkans op de positie."""
    totaal = 0.0
    for z, u in posities.items():
        p = u.get("pos")
        if p:
            kans = KLIKKANS[p - 1] if p <= 10 else 0.01 if p <= 20 else 0.003
            totaal += (volumes.get(z) or 0) * kans
    return round(totaal)


def ai_vraag(args):
    vraag, model, (bron, modelnaam) = args
    t = dataforseo("ai_optimization/%s/llm_responses/live" % bron, {
        "user_prompt": vraag, "model_name": modelnaam, "web_search": True})
    if not t:
        return vraag, model, None, 0
    tekst, bronnen = "", []
    for item in ((t["result"] or [{}])[0].get("items") or []):
        if item.get("type") != "message":
            continue
        for sectie in item.get("sections") or []:
            tekst += sectie.get("text") or ""
            for a in sectie.get("annotations") or []:
                # Gemini geeft een doorstuurlink; de echte bron staat dan in direct_url of title
                d = domein_van(a.get("direct_url")) or domein_van(a.get("url"))
                if d.endswith("vertexaisearch.cloud.google.com"):
                    d = (a.get("title") or "").lower().removeprefix("www.")
                if d and d not in bronnen:
                    bronnen.append(d)
    m = NAAM.search(tekst)
    uitslag = {
        "genoemd": bool(m),
        "gelinkt": any(b.endswith(DOMEIN) for b in bronnen),
        "bronnen": bronnen[:15],
        "fragment": " ".join(tekst[max(0, m.start() - 160):m.end() + 160].split()) if m else "",
    }
    return vraag, model, uitslag, t.get("cost", 0)


def ai_meten():
    taken = [(v, m, spec) for v in INSTELLINGEN["ai_vragen"] for m, spec in INSTELLINGEN["ai_modellen"].items()]
    antwoorden, kosten = collections.defaultdict(dict), 0
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        for vraag, model, uitslag, prijs in pool.map(ai_vraag, taken):
            kosten += prijs
            if uitslag:
                antwoorden[vraag][model] = uitslag
    n = sum(len(v) for v in antwoorden.values())
    zichtbaar = sum(1 for v in antwoorden.values() for u in v.values() if u["genoemd"] or u["gelinkt"])
    per_model = collections.Counter(m for v in antwoorden.values() for m, u in v.items() if u["genoemd"] or u["gelinkt"])
    print("AI: %d van %d antwoorden, NijmegenOnline in %d ($%.2f): %s" % (
        n, len(taken), zichtbaar, kosten, ", ".join("%s %d" % (m, per_model.get(m, 0)) for m in INSTELLINGEN["ai_modellen"])))
    return {"datum": VANDAAG.isoformat(), "antwoorden": antwoorden, "kosten": round(kosten, 3)}


# ---------- Bing Webmaster Tools ----------

def bing_meten():
    sleutelwaarde = os.environ.get("BING_WEBMASTER_API_KEY")
    if not sleutelwaarde:
        print("Bing overgeslagen: BING_WEBMASTER_API_KEY ontbreekt")
        return None
    site = INSTELLINGEN["search_console_property"]

    def vraag(methode):
        r = requests.get("https://ssl.bing.com/webmaster/api.svc/json/" + methode,
                         params={"siteUrl": site, "apikey": sleutelwaarde}, timeout=120)
        r.raise_for_status()
        return r.json()["d"]

    def datum(waarde):  # "/Date(1751068800000)/" -> date
        return datetime.datetime.fromtimestamp(int(re.search(r"\d+", waarde).group()) // 1000, datetime.timezone.utc).date()

    weken = collections.OrderedDict()
    for rij in vraag("GetRankAndTrafficStats"):
        dag = datum(rij["Date"])
        maandag = (dag - datetime.timedelta(days=dag.weekday())).isoformat()
        w = weken.setdefault(maandag, {"week": maandag, "klikken": 0, "vertoningen": 0, "dagen": 0})
        w["klikken"] += rij["Clicks"]
        w["vertoningen"] += rij["Impressions"]
        w["dagen"] += 1

    def top(methode, pad=False):  # Bing geeft per zoekwoord of pagina een rij per dag; optellen per naam
        totalen = {}
        for rij in vraag(methode):
            naam = urllib.parse.urlsplit(rij["Query"]).path if pad else rij["Query"]
            t = totalen.setdefault(naam, {"naam": naam, "klikken": 0, "vertoningen": 0, "_pos": 0.0})
            t["klikken"] += rij["Clicks"]
            t["vertoningen"] += rij["Impressions"]
            t["_pos"] += rij["AvgImpressionPosition"] * max(rij["Impressions"], 1)
        uit = []
        for t in sorted(totalen.values(), key=lambda t: (-t["klikken"], -t["vertoningen"]))[:30]:
            t["positie"] = round(t.pop("_pos") / max(t["vertoningen"], 1), 1)
            uit.append(t)
        return uit

    crawl = max(vraag("GetCrawlStats"), key=lambda r: datum(r["Date"]), default={})
    bing = {"bijgewerkt": VANDAAG.isoformat(), "weken": list(weken.values()),
            "zoekwoorden": top("GetQueryStats"), "paginas": top("GetPageStats", pad=True),
            "index": {"datum": datum(crawl["Date"]).isoformat() if crawl else None,
                      "in_index": crawl.get("InIndex"), "gecrawld": crawl.get("CrawledPages"),
                      "fouten": crawl.get("CrawlErrors")}}
    print("Bing: %d weken, %d pagina's in de index" % (len(weken), bing["index"]["in_index"] or 0))
    return bing


# ---------- Microsoft Clarity ----------

def clarity_meten():
    token = os.environ.get("CLARITY_API_TOKEN")
    if not token:
        print("Clarity overgeslagen: CLARITY_API_TOKEN ontbreekt")
        return None

    def vraag(**params):
        r = requests.get("https://www.clarity.ms/export-data/api/v1/project-live-insights",
                         params=dict(numOfDays=1, **params), headers={"Authorization": "Bearer " + token}, timeout=120)
        r.raise_for_status()
        return {m["metricName"]: m["information"] for m in r.json()}

    def eerste(info, sleutelnaam, standaard=None):
        return info[0].get(sleutelnaam, standaard) if info else standaard

    totaal = vraag()
    verkeer = totaal.get("Traffic", [])
    sessies = eerste(verkeer, "totalSessionCount", 0)
    bots = eerste(verkeer, "totalBotSessionCount", 0)
    meting = {
        "datum": (VANDAAG - datetime.timedelta(days=1)).isoformat(),  # de meting van vannacht gaat over gisteren
        # totalSessionCount telt bots niet mee: op 19-11-2026 waren er 289 bots tegen 229 sessies.
        # Bots er nog eens aftrekken gaf negatieve aantallen en telde eerder te weinig echte bezoekers.
        "sessies": sessies, "bots": bots,
        "gebruikers": eerste(verkeer, "distinctUserCount", 0),
        "scrolldiepte": eerste(totaal.get("ScrollDepth"), "averageScrollDepth"),
        "actieve_tijd": eerste(totaal.get("EngagementTime"), "activeTime"),
        "totale_tijd": eerste(totaal.get("EngagementTime"), "totalTime"),
        "dead_clicks": eerste(totaal.get("DeadClickCount"), "sessionsWithMetricPercentage"),
        "rage_clicks": eerste(totaal.get("RageClickCount"), "sessionsWithMetricPercentage"),
        "quick_backs": eerste(totaal.get("QuickbackClick"), "sessionsWithMetricPercentage"),
        "scriptfouten": eerste(totaal.get("ScriptErrorCount"), "sessionsWithMetricPercentage"),
        "apparaten": {d["name"]: d["sessionsCount"] for d in totaal.get("Device", []) if "name" in d},
        "paginas": [],
    }
    per_url = vraag(dimension1="URL")
    scroll = {u["Url"]: u.get("averageScrollDepth") for u in per_url.get("ScrollDepth", []) if "Url" in u}
    tijd = {u["Url"]: u.get("activeTime") for u in per_url.get("EngagementTime", []) if "Url" in u}
    paginas = []
    for u in per_url.get("Traffic", []):
        if "Url" not in u or not u["Url"].startswith(INSTELLINGEN["search_console_property"]):
            continue
        echt = u["totalSessionCount"]
        if echt > 0:
            paginas.append({"naam": urllib.parse.urlsplit(u["Url"]).path, "sessies": echt,
                            "scrolldiepte": scroll.get(u["Url"]), "actieve_tijd": tijd.get(u["Url"])})
    meting["paginas"] = sorted(paginas, key=lambda p: -p["sessies"])[:30]
    print("Clarity: %d echte sessies en %d bots op %s" % (meting["sessies"], bots, meting["datum"]))
    return meting


# ---------- Google Analytics: apparaten ----------

GA4_PROPERTY = os.environ.get("GA4_PROPERTY_ID", "337370292")
BEDRIJF_EVENTS = ["bedrijf_klik"]  # website, telefoon, route enz. op een bedrijfspagina (zie klantrapport.py)


def apparaten_meten():
    info = os.environ.get("GA_SERVICE_ACCOUNT_JSON") or os.environ.get("GSC_SERVICE_ACCOUNT_JSON")
    if not info:
        print("Apparaten overgeslagen: GA_SERVICE_ACCOUNT_JSON ontbreekt")
        return None
    from google.auth.transport.requests import Request
    from google.oauth2 import service_account
    if "{" not in info:
        try:
            info = base64.b64decode(info.strip()).decode()
        except ValueError:
            pass
    cred = service_account.Credentials.from_service_account_info(
        json.loads(info[info.find("{"):info.rfind("}") + 1]),
        scopes=["https://www.googleapis.com/auth/analytics.readonly"])
    cred.refresh(Request())
    api = "https://analyticsdata.googleapis.com/v1beta/properties/%s:runReport" % GA4_PROPERTY

    def vraag(van, tot, dimensies, metrieken, filter=None, limiet=10000, sorteer=None):
        body = {"dateRanges": [{"startDate": van.isoformat(), "endDate": tot.isoformat()}],
                "dimensions": [{"name": d} for d in dimensies], "metrics": [{"name": m} for m in metrieken],
                "limit": limiet}
        if filter:
            body["dimensionFilter"] = filter
        if sorteer:
            body["orderBys"] = [{"metric": {"metricName": sorteer}, "desc": True}]
        r = requests.post(api, headers={"Authorization": "Bearer " + cred.token}, json=body, timeout=120)
        r.raise_for_status()
        return [([v["value"] for v in rij["dimensionValues"]], [float(v["value"]) for v in rij["metricValues"]])
                for rij in r.json().get("rows", [])]

    gisteren = VANDAAG - datetime.timedelta(days=1)
    # Per week (maandag als begin), 16 volle weken terug
    begin = gisteren - datetime.timedelta(days=gisteren.weekday() + 7 * 15)
    weken = collections.OrderedDict()
    for (dag, apparaat), (sessies,) in sorted(vraag(begin, gisteren, ["date", "deviceCategory"], ["sessions"])):
        d = datetime.date(int(dag[:4]), int(dag[4:6]), int(dag[6:]))
        maandag = (d - datetime.timedelta(days=d.weekday())).isoformat()
        w = weken.setdefault(maandag, {"week": maandag})
        w[apparaat] = w.get(apparaat, 0) + int(sessies)

    # Laatste 28 dagen: wie doet wat
    van = gisteren - datetime.timedelta(days=27)
    per = {}
    for (apparaat,), m in vraag(van, gisteren, ["deviceCategory"], [
            "sessions", "totalUsers", "engagementRate", "averageSessionDuration", "screenPageViewsPerSession"]):
        per[apparaat] = {"sessies": int(m[0]), "gebruikers": int(m[1]), "betrokken": round(m[2] * 100, 1),
                         "duur": round(m[3]), "paginas_per_sessie": round(m[4], 2)}
    events = {"partner_vertoning": "partner_vertoningen", "partner_klik": "partner_kliks"}
    events.update({e: "bedrijf_kliks" for e in BEDRIJF_EVENTS})
    for (apparaat, naam), (aantal,) in vraag(van, gisteren, ["deviceCategory", "eventName"], ["eventCount"], filter={
            "filter": {"fieldName": "eventName", "inListFilter": {"values": list(events)}}}):
        if apparaat in per:
            sleutel = events[naam]
            per[apparaat][sleutel] = per[apparaat].get(sleutel, 0) + int(aantal)
    for apparaat in per:
        top = vraag(van, gisteren, ["pagePath"], ["screenPageViews"], limiet=10, sorteer="screenPageViews",
                    filter={"filter": {"fieldName": "deviceCategory", "stringFilter": {"value": apparaat}}})
        per[apparaat]["paginas"] = [{"naam": d[0], "weergaven": int(m[0])} for d, m in top]

    totaal = sum(a["sessies"] for a in per.values()) or 1
    print("Apparaten (28 dagen): " + ", ".join("%s %d%%" % (a, round(100 * v["sessies"] / totaal))
                                                for a, v in sorted(per.items(), key=lambda x: -x[1]["sessies"])))
    return {"bijgewerkt": VANDAAG.isoformat(), "van": van.isoformat(), "tot": gisteren.isoformat(),
            "weken": list(weken.values()), "per_apparaat": per}


# ---------- Search Console ----------

def gsc_meten():
    info = os.environ.get("GSC_SERVICE_ACCOUNT_JSON") or os.environ.get("GA_SERVICE_ACCOUNT_JSON")
    if not info:
        print("Search Console overgeslagen: GSC_SERVICE_ACCOUNT_JSON ontbreekt")
        return None
    from google.auth.transport.requests import Request
    from google.oauth2 import service_account
    # tolerant voor wat er bij het plakken mee kan komen (naam=, aanhalingstekens, base64)
    if "{" not in info:
        try:
            info = base64.b64decode(info.strip()).decode()
        except ValueError:
            pass
    try:
        sleutelinfo = json.loads(info[info.find("{"):info.rfind("}") + 1])
    except ValueError:
        raise RuntimeError("GSC_SERVICE_ACCOUNT_JSON is geen geldige JSON-sleutel (%d tekens, begint met %r)"
                           % (len(info), info.strip()[:1]))
    cred = service_account.Credentials.from_service_account_info(
        sleutelinfo, scopes=["https://www.googleapis.com/auth/webmasters.readonly"])
    cred.refresh(Request())
    url = "https://www.googleapis.com/webmasters/v3/sites/%s/searchAnalytics/query" % urllib.parse.quote(
        INSTELLINGEN["search_console_property"], safe="")

    def vraag(start, eind, dimensie, rijen=25000):
        r = requests.post(url, headers={"Authorization": "Bearer " + cred.token}, timeout=120, json={
            "startDate": start.isoformat(), "endDate": eind.isoformat(), "dimensions": [dimensie], "rowLimit": rijen})
        r.raise_for_status()
        return r.json().get("rows", [])

    eind = VANDAAG - datetime.timedelta(days=3)  # Search Console loopt een paar dagen achter
    weken = collections.OrderedDict()
    for rij in vraag(VANDAAG - datetime.timedelta(days=486), eind, "date"):
        dag = datetime.date.fromisoformat(rij["keys"][0])
        maandag = (dag - datetime.timedelta(days=dag.weekday())).isoformat()
        w = weken.setdefault(maandag, {"week": maandag, "klikken": 0, "vertoningen": 0, "_pos": 0.0, "dagen": 0})
        w["klikken"] += rij["clicks"]
        w["vertoningen"] += rij["impressions"]
        w["_pos"] += rij["position"] * rij["impressions"]
        w["dagen"] += 1
    for w in weken.values():
        w["positie"] = round(w.pop("_pos") / w["vertoningen"], 1) if w["vertoningen"] else None

    def top(dimensie):
        nu = {r["keys"][0]: r for r in vraag(eind - datetime.timedelta(days=27), eind, dimensie, 1000)}
        eerder = {r["keys"][0]: r for r in vraag(eind - datetime.timedelta(days=55), eind - datetime.timedelta(days=28), dimensie, 1000)}
        uit = []
        for sleutelwoord, r in sorted(nu.items(), key=lambda x: -x[1]["clicks"])[:30]:
            oud = eerder.get(sleutelwoord)
            naam = urllib.parse.urlsplit(sleutelwoord).path if dimensie == "page" else sleutelwoord
            uit.append({"naam": naam, "klikken": r["clicks"], "vertoningen": r["impressions"],
                        "positie": round(r["position"], 1), "klikken_eerder": oud["clicks"] if oud else 0})
        return uit

    gsc = {"bijgewerkt": VANDAAG.isoformat(), "tot": eind.isoformat(), "weken": list(weken.values()),
           "zoekwoorden": top("query"), "paginas": top("page")}
    print("Search Console: %d weken, laatste dag met gegevens %s" % (len(weken), max((w["week"] for w in weken.values()), default="-")))
    return gsc


def main():
    wachtwoord = os.environ.get("STATISTIEK_WACHTWOORD")
    if not wachtwoord:
        sys.exit("STATISTIEK_WACHTWOORD ontbreekt")
    alleen = set(sys.argv[sys.argv.index("--alleen") + 1].split(",")) if "--alleen" in sys.argv else {"gsc", "zoekwoorden", "ai", "bing", "clarity", "apparaten"}
    gegevens = openen(wachtwoord)

    if "gsc" in alleen:
        try:
            gsc = gsc_meten()
            if gsc:
                gegevens["gsc"] = gsc
        except Exception as e:  # een Google-storing mag de rest van de meting niet tegenhouden
            print("Search Console mislukt: %s" % e, file=sys.stderr)

    if "bing" in alleen:
        try:
            bing = bing_meten()
            if bing:
                gegevens["bing"] = bing
        except Exception as e:
            print("Bing mislukt: %s" % e, file=sys.stderr)

    if "apparaten" in alleen:
        try:
            apparaten = apparaten_meten()
            if apparaten:
                gegevens["apparaten"] = apparaten
        except Exception as e:
            print("Apparaten (Google Analytics) mislukt: %s" % e, file=sys.stderr)

    if "clarity" in alleen:
        try:
            meting = clarity_meten()
            if meting:
                oud = [m for m in gegevens.get("clarity") or [] if m["datum"] != meting["datum"]]
                gegevens["clarity"] = sorted(oud + [meting], key=lambda m: m["datum"])[-400:]
        except Exception as e:
            print("Clarity mislukt: %s" % e, file=sys.stderr)

    if "zoekwoorden" in alleen:
        gegevens["zoekvolume"] = zoekvolumes_meten(gegevens.get("zoekvolume"))
        meting = zoekwoorden_meten()
        if meting["posities"]:
            gegevens["zoekwoorden"] = [m for m in gegevens["zoekwoorden"] if m["datum"] != meting["datum"]] + [meting]
            volumes = gegevens["zoekvolume"].get("volumes", {})
            print("Geschat zoekverkeer uit deze zoekwoorden: %d bezoekers per maand" % geschat_verkeer(meting["posities"], volumes))
            for z, u in meting["posities"].items():
                if u.get("status") in ("doorverwijzing", "ontbreekt"):
                    print("  let op: '%s' staat op %d met %s, maar die pagina %s" % (
                        z, u["pos"], u["url"], "verwijst door" if u["status"] == "doorverwijzing" else "bestaat niet meer"))

    if "ai" in alleen:
        vorige = max((m["datum"] for m in gegevens["ai"]), default=None)
        dagen = (VANDAAG - datetime.date.fromisoformat(vorige)).days if vorige else None
        if "--ai-forceren" in sys.argv or dagen is None or dagen >= INSTELLINGEN["ai_elke_dagen"]:
            meting = ai_meten()
            if meting["antwoorden"]:
                gegevens["ai"] = [m for m in gegevens["ai"] if m["datum"] != meting["datum"]] + [meting]
        else:
            print("AI-meting overgeslagen: vorige was %d dagen geleden" % dagen)

    gegevens["bijgewerkt"] = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="minutes")
    opslaan(gegevens, wachtwoord)
    print("Opgeslagen in %s" % BESTAND.relative_to(ROOT))


if __name__ == "__main__":
    main()
