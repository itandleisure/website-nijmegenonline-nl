"""Wekelijkse SEO-bewaking van www.nijmegenonline.nl (NL, /en/ en /de/).

Vier controles, samen in één rapport:
1. Links in de repo: elke interne link (href/src) in de HTML-pagina's moet naar een bestaand bestand wijzen. Pagina's
   in het nieuwsarchief (/nieuwsoverzicht/, /nieuwsberichten/) tellen mee, maar staan apart in het rapport.
2. Indexering (uit de bestanden): staat elke URL uit sitemap.xml er nog, zonder noindex en met een canonical naar
   zichzelf; wijzen de hreflang-links van de Engelse en Duitse pagina's naar bestaande pagina's; staat robots.txt open.
3. Live: een steekproef uit sitemap.xml (plus de vaste startpagina's) moet op de live site 200 geven.
   Met --extern ook de externe links (<a>) buiten het nieuwsarchief, de bedrijfspagina's (die controleert
   tools/websites_controleren.py al) en de evenementen: alleen een onbekend domein of 404/410 telt als kapot.
4. Posities (DataForSEO Labs, ranked keywords): alle zoekwoorden waarop nijmegenonline.nl in Google staat, voor
   Nederland (Nederlands), Duitsland (Duits) en het Verenigd Koninkrijk (Engels). Vergelijkt met de vorige meting:
   dalers, verdwenen zoekwoorden, nieuwe zoekwoorden en kansen (positie 8 t/m 20 met zoekvolume).

De metingen staan buiten de repo (de repo is openbaar): standaard in /mnt/project-files/advies/seo/bewaking/,
als posities-<datum>.json en rapport-<datum>.md, plus links-<datum>.json met alle kapotte links.
DataForSEO gaat via de proxy van de Claude-omgeving; anders DATAFORSEO_LOGIN en DATAFORSEO_PASSWORD.

Gebruik: python tools/seo_bewaking.py [--uit MAP] [--extern] [--zonder-posities] [--zonder-live]
"""
import argparse
import collections
import concurrent.futures
import datetime
import html
import json
import os
import pathlib
import random
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
SITE = "https://www.nijmegenonline.nl"
DOMEIN = "nijmegenonline.nl"
AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
ARCHIEF = ("nieuwsoverzicht/", "nieuwsberichten/")
GEEN_EXTERN = ARCHIEF + ("bedrijvengids/", "events/")   # bedrijfssites: websites_controleren.py; afgelopen evenementen: geen zin
OVERSLAAN = (".git/", "node_modules/", "pagefind/", "statistiek/", "data/", "docs/", "partials/", "tools/", ".github/")
MARKTEN = [("nl", "Netherlands", "Dutch"), ("de", "Germany", "German"), ("en", "United Kingdom", "English")]
VAST = ["/", "/en/", "/de/", "/agenda/", "/bedrijvengids/", "/nieuwsberichten/", "/thema/", "/sitemap.xml", "/robots.txt"]
VANDAAG = datetime.date.today().isoformat()

LINK = re.compile(r"""<(a|link|img|script|source|iframe)\b[^>]*?\s(href|src)\s*=\s*["']([^"']+)["']""", re.I)
CANONICAL = re.compile(r"""<link[^>]+rel=["']canonical["'][^>]*href=["']([^"']+)["']""", re.I)
HREFLANG = re.compile(r"""<link[^>]+hreflang=["']([^"']+)["'][^>]*href=["']([^"']+)["']""", re.I)
NOINDEX = re.compile(r"""<meta[^>]+name=["']robots["'][^>]+content=["'][^"']*noindex""", re.I)


# ---------- 1 en 2: bestanden ----------

def paginas():
    for pad in ROOT.rglob("*.html"):
        rel = pad.relative_to(ROOT).as_posix()
        if not rel.startswith(OVERSLAAN):
            yield rel, pad


def bestaat(rel):
    """rel is een pad vanaf de hoofdmap, zonder / vooraan."""
    rel = urllib.parse.unquote(rel)
    doel = ROOT / rel
    if rel == "" or rel.endswith("/"):
        return (doel / "index.html").is_file()
    return doel.is_file() or (doel / "index.html").is_file()


def naar_rel(bron, link):
    """Geeft het pad vanaf de hoofdmap voor een interne link, of None voor een externe link."""
    link = html.unescape(link.strip())
    if re.match(r"(mailto|tel|javascript|data|sms|whatsapp):|#", link, re.I) or "{" in link:
        return None
    deel = urllib.parse.urlsplit(link)
    if deel.scheme in ("http", "https") or link.startswith("//"):
        if not deel.netloc.lower().endswith(DOMEIN):
            return None
        pad = deel.path or "/"
        return pad.lstrip("/")
    if deel.scheme:
        return None
    basis = "/" + bron.rsplit("/", 1)[0] + "/" if "/" in bron else "/"
    pad = urllib.parse.urljoin(basis, deel.path) if deel.path else None
    if pad is None:
        return None
    return pad.lstrip("/")


def url_van(rel):
    return SITE + "/" + (rel[:-len("index.html")] if rel.endswith("index.html") else rel)


def bestanden_controleren():
    kapot = collections.defaultdict(set)      # doel -> bronpagina's
    extern = collections.defaultdict(set)     # externe url -> bronpagina's (buiten archief en bedrijvengids)
    canonicals, noindex, hreflang_fout = {}, set(), []
    aantal = 0
    for rel, pad in paginas():
        aantal += 1
        tekst = re.sub(r"<!--.*?-->", "", pad.read_text(encoding="utf-8", errors="replace"), flags=re.S)
        if NOINDEX.search(tekst[:6000]):
            noindex.add(rel)
        c = CANONICAL.search(tekst[:6000])
        if c:
            canonicals[rel] = c.group(1)
        for tag, attr, link in LINK.findall(tekst):
            doel = naar_rel(rel, link)
            if doel is None:
                link = html.unescape(link)
                if (tag.lower() == "a" and link.startswith(("http://", "https://"))
                        and not rel.startswith(GEEN_EXTERN)):
                    extern[link.split("#")[0]].add(rel)
                continue
            if not bestaat(doel):
                kapot[doel].add(rel)
        if rel.startswith(("en/", "de/")) or rel == "index.html":
            for taal, link in HREFLANG.findall(tekst[:8000]):
                doel = naar_rel(rel, link)
                if doel is not None and not bestaat(doel):
                    hreflang_fout.append((rel, taal, link))
    return aantal, kapot, extern, canonicals, noindex, hreflang_fout


def sitemap_controleren(canonicals, noindex):
    locs = re.findall(r"<loc>([^<]+)</loc>", (ROOT / "sitemap.xml").read_text(encoding="utf-8"))
    weg, dicht, ander = [], [], []
    for loc in locs:
        pad = urllib.parse.urlsplit(loc).path.lstrip("/")
        rel = pad + "index.html" if pad == "" or pad.endswith("/") else pad
        if not bestaat(pad):
            weg.append(loc)
        elif rel in noindex:
            dicht.append(loc)
        elif rel in canonicals and canonicals[rel].rstrip("/") != loc.rstrip("/"):
            ander.append((loc, canonicals[rel]))
    robots = (ROOT / "robots.txt").read_text(encoding="utf-8")
    robots_dicht = bool(re.search(r"User-agent:\s*\*\s*\n(?:[^\n]*\n)*?Disallow:\s*/\s*$", robots, re.M))
    return locs, weg, dicht, ander, robots_dicht


# ---------- 3: live ----------

def ophalen(url, methode="GET"):
    """Geeft (status, eind_url) of (None, reden)."""
    try:
        verzoek = urllib.request.Request(url, method=methode, headers={"User-Agent": AGENT, "Accept-Language": "nl"})
        with urllib.request.urlopen(verzoek, timeout=20) as r:
            return r.status, r.geturl()
    except urllib.error.HTTPError as fout:
        return fout.code, url
    except urllib.error.URLError as fout:
        reden = str(fout.reason)
        if isinstance(fout.reason, socket.gaierror) or "Name or service not known" in reden or "getaddrinfo" in reden:
            return None, "domein onbekend"
        return 0, reden
    except Exception as fout:  # time-out, verbroken verbinding
        return 0, str(fout)[:80]


def live_controleren(locs, steekproef):
    urls = [SITE + p for p in VAST] + random.sample(locs, min(steekproef, len(locs)))
    with concurrent.futures.ThreadPoolExecutor(12) as pool:
        uitkomst = dict(zip(urls, pool.map(ophalen, urls)))
    fout = {u: s for u, (s, _) in uitkomst.items() if s != 200}
    for u in list(fout):  # GitHub Pages geeft af en toe een losse 503: nog één keer proberen
        time.sleep(3)
        if ophalen(u)[0] == 200:
            del fout[u]
    return fout, len(urls)


def extern_controleren(extern):
    def een(url):
        # Sommige sites (zoals rijksoverheid.nl) geven bots af en toe een 404: pas kapot na drie keer op rij
        for poging in range(3):
            status, info = ophalen(url)
            if not (status in (404, 410) or status is None):
                return None
            time.sleep(10)
        return url, status, info
    with concurrent.futures.ThreadPoolExecutor(16) as pool:
        return [r for r in pool.map(een, list(extern)) if r]


# ---------- 4: posities ----------

def dataforseo(pad, taak):
    login, wachtwoord = os.environ.get("DATAFORSEO_LOGIN", "x"), os.environ.get("DATAFORSEO_PASSWORD", "x")
    import base64
    verzoek = urllib.request.Request(
        "https://api.dataforseo.com/v3/" + pad, data=json.dumps([taak]).encode(), method="POST",
        headers={"Content-Type": "application/json",
                 "Authorization": "Basic " + base64.b64encode(f"{login}:{wachtwoord}".encode()).decode()})
    with urllib.request.urlopen(verzoek, timeout=120) as r:
        antwoord = json.load(r)
    t = antwoord["tasks"][0]
    if t["status_code"] != 20000:
        raise RuntimeError(f"DataForSEO {pad}: {t['status_message']}")
    return (t.get("result") or [{}])[0] or {}, t.get("cost") or 0


def posities_ophalen():
    uit, kosten = {}, 0.0
    for code, land, taal in MARKTEN:
        rijen, offset = [], 0
        while True:
            r, k = dataforseo("dataforseo_labs/google/ranked_keywords/live", {
                "target": DOMEIN, "location_name": land, "language_name": taal, "limit": 1000, "offset": offset,
                "order_by": ["keyword_data.keyword_info.search_volume,desc"]})
            kosten += k
            for i in r.get("items") or []:
                s = i["ranked_serp_element"]["serp_item"]
                rijen.append({"zoekwoord": i["keyword_data"]["keyword"],
                              "volume": (i["keyword_data"].get("keyword_info") or {}).get("search_volume") or 0,
                              "positie": s.get("rank_group"), "url": s.get("url"), "type": s.get("type")})
            offset += 1000
            if offset >= (r.get("total_count") or 0) or offset >= 10000:
                break
        uit[code] = rijen
    return uit, round(kosten, 4)


def posities_vergelijken(nu, vorig):
    uit = {}
    for code, rijen in nu.items():
        oud = {(r["zoekwoord"]): r for r in (vorig or {}).get(code, [])}
        nieuw = {r["zoekwoord"]: r for r in rijen}
        dalers, stijgers, weg, erbij = [], [], [], []
        for kw, r in nieuw.items():
            o = oud.get(kw)
            if not o:
                if vorig:
                    erbij.append(r)
                continue
            if r["positie"] is None or o["positie"] is None:
                continue
            verschil = r["positie"] - o["positie"]
            if verschil >= 3 and (o["positie"] <= 20 or r["volume"] >= 100):
                dalers.append({**r, "was": o["positie"]})
            elif verschil <= -3 and r["positie"] <= 20:
                stijgers.append({**r, "was": o["positie"]})
        for kw, o in oud.items():
            if kw not in nieuw and (o["positie"] or 99) <= 20:
                weg.append(o)
        kansen = sorted((r for r in rijen if 8 <= (r["positie"] or 99) <= 20 and r["volume"] >= 50
                         and "/bedrijvengids/" not in (r["url"] or "")),
                        key=lambda r: -r["volume"])
        sleutel = lambda r: -r["volume"]
        uit[code] = {"aantal": len(rijen), "aantal_vorig": len(oud),
                     "top3": sum((r["positie"] or 99) <= 3 for r in rijen), "top10": sum((r["positie"] or 99) <= 10 for r in rijen),
                     "top3_vorig": sum((r["positie"] or 99) <= 3 for r in oud.values()),
                     "top10_vorig": sum((r["positie"] or 99) <= 10 for r in oud.values()),
                     "dalers": sorted(dalers, key=sleutel), "stijgers": sorted(stijgers, key=sleutel),
                     "weg": sorted(weg, key=sleutel), "nieuw": sorted(erbij, key=sleutel), "kansen": kansen}
    return uit


# ---------- rapport ----------

def kort(url):
    return url.replace(SITE, "") or "/"


def rapport(r):
    regels = [f"# SEO-bewaking {VANDAAG}", ""]
    p = r.get("posities")
    if p:
        regels += ["## Posities in Google", "", "| Markt | Zoekwoorden | Top 3 | Top 10 |", "|---|---|---|---|"]
        namen = {"nl": "Nederland (NL)", "de": "Duitsland (DE)", "en": "Engelstalig, VK (EN)"}
        for code, v in p.items():
            def met(nu, oud):
                return f"{nu}" + (f" ({nu - oud:+d})" if v["aantal_vorig"] else "")
            regels.append(f"| {namen[code]} | {met(v['aantal'], v['aantal_vorig'])} | {met(v['top3'], v['top3_vorig'])} "
                          f"| {met(v['top10'], v['top10_vorig'])} |")
        regels.append("")
        for code, v in p.items():
            blokken = [("Gedaald", v["dalers"], True), ("Uit de top 20 verdwenen", v["weg"], False),
                       ("Gestegen", v["stijgers"], True), ("Kansen (positie 8-20)", v["kansen"], False)]
            for titel, lijst, was in blokken:
                if not lijst:
                    continue
                regels.append(f"**{titel} ({code.upper()})**")
                for x in lijst[:8]:
                    pos = f"{x['was']} → {x['positie']}" if was else f"positie {x['positie']}"
                    regels.append(f"- {x['zoekwoord']} ({x['volume']}/mnd): {pos}, {kort(x['url'] or '')}")
                regels.append("")
        if not any(v["aantal_vorig"] for v in p.values()):
            regels += ["Dit is de nulmeting; vanaf volgende week staan hier de verschillen.", ""]
    regels += ["## Links en indexering", ""]
    b = r["bestanden"]
    regels.append(f"- {b['paginas']} pagina's gecontroleerd, {b['sitemap']} URL's in sitemap.xml.")
    regels.append(f"- Kapotte interne links: {b['kapot_site']} doelen (site), {b['kapot_archief']} (nieuwsarchief).")
    for doel, bronnen in b["kapot_voorbeelden"][:10]:
        regels.append(f"  - /{doel} ← {', '.join('/' + x for x in bronnen[:3])}{' …' if len(bronnen) > 3 else ''}")
    for label, sleutel in [("In sitemap maar bestaat niet", "sitemap_weg"), ("In sitemap maar noindex", "sitemap_noindex"),
                           ("In sitemap met andere canonical", "sitemap_canonical"), ("Kapotte hreflang", "hreflang")]:
        if b[sleutel]:
            regels.append(f"- {label}: {len(b[sleutel])}, bijv. {', '.join(map(str, b[sleutel][:3]))}")
    if b["robots_dicht"]:
        regels.append("- **robots.txt blokkeert de hele site!**")
    if "live" in r:
        l = r["live"]
        regels.append(f"- Live: {l['gecontroleerd']} URL's opgevraagd, {len(l['fout'])} zonder 200"
                      + (": " + ", ".join(f"{kort(u)} ({s})" for u, s in list(l["fout"].items())[:5]) if l["fout"] else "."))
    if "extern" in r:
        e = r["extern"]
        regels.append(f"- Externe links: {e['gecontroleerd']} gecontroleerd, {len(e['kapot'])} kapot (404/410/domein weg).")
        for url, status, info in e["kapot"][:10]:
            regels.append(f"  - {url} ({status or info}) ← {', '.join('/' + x for x in e['bronnen'][url][:2])}")
    regels.append("")
    return "\n".join(regels)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--uit", default="/mnt/project-files/advies/seo/bewaking")
    ap.add_argument("--extern", action="store_true")
    ap.add_argument("--zonder-posities", action="store_true")
    ap.add_argument("--zonder-live", action="store_true")
    ap.add_argument("--steekproef", type=int, default=150)
    args = ap.parse_args()
    uit = pathlib.Path(args.uit)
    uit.mkdir(parents=True, exist_ok=True)

    aantal, kapot, extern, canonicals, noindex, hreflang_fout = bestanden_controleren()
    locs, weg, dicht, ander, robots_dicht = sitemap_controleren(canonicals, noindex)
    site = {d: sorted(b) for d, b in kapot.items() if any(not x.startswith(ARCHIEF) for x in b)}
    archief = {d: sorted(b) for d, b in kapot.items() if d not in site}
    r = {"datum": VANDAAG, "bestanden": {
        "paginas": aantal, "sitemap": len(locs), "kapot_site": len(site), "kapot_archief": len(archief),
        "kapot_voorbeelden": sorted(site.items(), key=lambda kv: -len(kv[1])),
        "sitemap_weg": weg, "sitemap_noindex": dicht, "sitemap_canonical": ander, "hreflang": hreflang_fout,
        "robots_dicht": robots_dicht}}
    (uit / f"links-{VANDAAG}.json").write_text(json.dumps(
        {"site": site, "archief": archief, "hreflang": hreflang_fout, "sitemap_weg": weg, "sitemap_noindex": dicht,
         "sitemap_canonical": ander}, ensure_ascii=False, indent=1), encoding="utf-8")

    if not args.zonder_live:
        fout, n = live_controleren(locs, args.steekproef)
        r["live"] = {"gecontroleerd": n, "fout": fout}
    if args.extern:
        kapot_extern = extern_controleren(extern)
        r["extern"] = {"gecontroleerd": len(extern), "kapot": kapot_extern,
                       "bronnen": {u: sorted(extern[u]) for u, _, _ in kapot_extern}}
    if not args.zonder_posities:
        vorige = sorted(p for p in uit.glob("posities-*.json") if p.stem != f"posities-{VANDAAG}")
        vorig = json.loads(vorige[-1].read_text(encoding="utf-8")) if vorige else None
        vandaag = uit / f"posities-{VANDAAG}.json"
        if vandaag.exists():  # tweede run op dezelfde dag: niet opnieuw betalen
            nu, kosten = json.loads(vandaag.read_text(encoding="utf-8")), 0
        else:
            nu, kosten = posities_ophalen()
            vandaag.write_text(json.dumps(nu, ensure_ascii=False), encoding="utf-8")
        r["posities"] = posities_vergelijken(nu, vorig)
        r["kosten_dataforseo"] = kosten
        r["vergeleken_met"] = vorige[-1].name if vorige else None

    tekst = rapport(r)
    (uit / f"rapport-{VANDAAG}.md").write_text(tekst, encoding="utf-8")
    (uit / f"rapport-{VANDAAG}.json").write_text(json.dumps(r, ensure_ascii=False, indent=1, default=list),
                                                 encoding="utf-8")
    print(tekst)
    if "kosten_dataforseo" in r:
        print(f"DataForSEO-kosten: ${r['kosten_dataforseo']}, vergeleken met {r['vergeleken_met']}", file=sys.stderr)


if __name__ == "__main__":
    main()
