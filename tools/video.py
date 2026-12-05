"""Elke week een korte video (9:16, 30 tot 60 seconden) voor Instagram Reels, Facebook Reels en YouTube Shorts.
Draait via .github/workflows/video.yml. Instellingen in data/video-instellingen.json.

Wat er in de video komt: "5 dingen om te doen dit weekend" uit de agenda (dezelfde keuze als de weekendcarrousel van
tools/social.py), met de foto's van de evenementen, tekst in beeld en een ingesproken tekst. Claude schrijft de
gesproken zinnen (alleen feiten uit de agenda, gecontroleerd zoals in social.py); zonder Claude een vaste tekst.
De stem komt van edge-tts (gratis, Nederlandse neurale stem). Staat er een muziekbestand in assets/video/muziek.mp3,
dan klinkt dat zacht onder de stem.

Stappen:
  python tools/video.py maken [--datum 2026-12-03] [--uit pad.mp4]
      Maakt alleen de video (en een json met de teksten ernaast). Plaatst niets.
  python tools/video.py weekend [--datum ...] [--nu]
      Maakt de video van deze week als die er nog niet is en plaatst hem op Instagram, Facebook en YouTube
      (wat aan staat), tussen de uren in plaatsen_tussen. Elk platform één keer per week; een mislukt platform wordt
      de volgende run opnieuw geprobeerd. Logboek: data/video-geplaatst.json.

Geheimen: META_TOKEN (bestaat al, zie docs/social-media-koppelen.md) en voor YouTube YOUTUBE_CLIENT_ID,
YOUTUBE_CLIENT_SECRET en YOUTUBE_REFRESH_TOKEN (zie docs/youtube-koppelen.md en tools/youtube_token.py).
"""
import asyncio
import datetime
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time

from PIL import Image, ImageDraw, ImageFilter, ImageOps

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import social  # noqa: E402
from agenda import DAGEN, MAANDEN, dag  # noqa: E402
from social import (AMSTERDAM, BLAUW, DATA, DONKERBLAUW, GROEN, LICHT, ROOT, VOORBLAD, lees, lettertype,  # noqa: E402
                    passend, regels, schrijf)

INSTELLINGEN = DATA / "video-instellingen.json"
LOG = DATA / "video-geplaatst.json"
B, H, FPS = 1080, 1920, 30
FADE = 0.35            # seconden overvloei tussen scènes
STEM = os.environ.get("VIDEO_STEM") or "nl-NL-FennaNeural"
MODEL = social.MODEL
MUZIEK = ROOT / "assets" / "video" / "muziek.mp3"


# ---------------------------------------------------------------- inhoud

def weekend(vandaag):
    """De vrijdag, zaterdag en zondag van deze week (op zaterdag en zondag: wat er nog over is)."""
    maandag = vandaag - datetime.timedelta(days=vandaag.weekday())
    return max(vandaag, maandag + datetime.timedelta(days=4)), maandag + datetime.timedelta(days=6)


def kies(vandaag):
    van, tot = weekend(vandaag)
    k = social.carrousel("weekend", van, tot, vandaag, [], social.basis())
    if not k:
        return None
    # in de video op volgorde van de dag, dat vertelt makkelijker
    paren = sorted(zip(k["items"], k["bron"]["evenementen"], k["sleutels"]),
                   key=lambda x: (max(dag(evenement(x[2]), "start"), van), evenement(x[2])["start"]))
    k["items"], k["bron"]["evenementen"], k["sleutels"] = [list(x) for x in zip(*paren)]
    for item, bron, sleutel in paren:
        e = evenement(sleutel)
        bron["gesproken_wanneer"] = gesproken_wanneer(e, van)
    k["titel"] = "%d dingen om te doen dit weekend" % len(k["items"])
    return k


_EV = {}


def evenement(sleutel):
    if not _EV:
        _EV.update({e["slug"]: e for e in social.evenementen()})
    return _EV[sleutel.split(":", 1)[1]]


GETAL = ["twaalf", "een", "twee", "drie", "vier", "vijf", "zes", "zeven", "acht", "negen", "tien", "elf"]


def klok(u, m):
    """Tijd zoals je hem zegt (de stem leest '15.15 uur' niet altijd goed): 'om kwart over drie 's middags'."""
    deel = " 's ochtends" if u < 12 else " 's middags" if u < 18 else " 's avonds"
    if u in (0, 12) and not m:
        return "om middernacht" if u == 0 else "om twaalf uur 's middags"
    if m == 0:
        return "om %s uur%s" % (GETAL[u % 12], deel)
    if m == 15:
        return "om kwart over %s%s" % (GETAL[u % 12], deel)
    if m == 30:
        return "om half %s%s" % (GETAL[(u + 1) % 12], deel)
    if m == 45:
        return "om kwart voor %s%s" % (GETAL[(u + 1) % 12], deel)
    return "om %d uur %d" % (u, m)


def gesproken_wanneer(e, van):
    s, t = dag(e, "start"), dag(e, "eind")
    if s == t:
        tekst = "%s %d %s" % (DAGEN[s.weekday()], s.day, MAANDEN[s.month - 1])
        if "T" in e["start"]:
            tekst += " " + klok(int(e["start"][11:13]), int(e["start"][14:16]))
        return tekst
    if s < van:
        return "nog tot en met %s %d %s" % (DAGEN[t.weekday()], t.day, MAANDEN[t.month - 1])
    return "van %s %d tot en met %s %d %s" % (DAGEN[s.weekday()], s.day, DAGEN[t.weekday()], t.day, MAANDEN[t.month - 1])


SYSTEEM = """Je schrijft de ingesproken tekst voor een korte verticale video (Instagram Reel, YouTube Short) van
NijmegenOnline, de stadsgids van Nijmegen. De video heet "{titel}" en toont per evenement een foto met naam, datum en
plaats in beeld. Een computerstem spreekt jouw tekst in.

Schrijf in het Nederlands, informeel (je/jij), warm en lokaal, zonder overdrijving of clickbait.
- intro: één korte zin die nieuwsgierig maakt (hoogstens 12 woorden), noem niet het aantal.
- per evenement één of twee korte zinnen, samen hoogstens 25 woorden: wat het is, wanneer en waar. Gebruik de naam
  zoals je hem hardop zou zeggen (geen lange officiële titel als die stroef klinkt). Gebruik voor het tijdstip de
  vorm uit "gesproken_wanneer" (die is al goed uit te spreken).
- afsluiter: één korte zin die verwijst naar de agenda op nijmegen online punt nl.
Strikte regels: alleen feiten uit de gegevens. Geen prijzen, superlatieven of beloften die er niet staan. Geen emoji,
hashtags, links of afkortingen (schrijf "tot en met", niet "t/m"). Geef ook 3 hashtags (kleine letters, zonder #)."""

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["intro", "evenementen", "afsluiter", "hashtags"],
          "properties": {"intro": {"type": "string"}, "afsluiter": {"type": "string"},
                         "evenementen": {"type": "array", "items": {"type": "string"}},
                         "hashtags": {"type": "array", "items": {"type": "string"}}}}


def controleer(script, k):
    if len(script["evenementen"]) != len(k["items"]):
        return "aantal zinnen klopt niet"
    bron = json.dumps(k["bron"], ensure_ascii=False)
    for zin in [script["intro"], script["afsluiter"], *script["evenementen"]]:
        if not 5 <= len(zin) <= 220:
            return "zin te lang of te kort: %r" % zin[:60]
        if re.search(r"https?://|www\.|#\w|t/m", zin):
            return "link, hashtag of afkorting in %r" % zin[:60]
        vreemd = social.getallen(zin) - social.getallen(bron)
        if vreemd:
            return "getallen die niet in de bron staan: %s" % ", ".join(sorted(vreemd))
    return None


def vast_script(k):
    return {"intro": "Nog geen plannen voor het weekend? Dit zijn onze tips.",
            "evenementen": ["%s. %s, %s." % (b["titel"], b["gesproken_wanneer"][0].upper() + b["gesproken_wanneer"][1:],
                                             b["locatie"]) for b in k["bron"]["evenementen"]],
            "afsluiter": "Alle tijden en meer tips vind je in de agenda op nijmegen online punt nl.",
            "hashtags": ["weekend", "uitgaan", "agenda"]}


def schrijf_script(k):
    if os.environ.get("ANTHROPIC_API_KEY"):
        import anthropic
        client = anthropic.Anthropic()
        bericht = "Gegevens:\n" + json.dumps(k["bron"], ensure_ascii=False, indent=1)
        for poging in range(2):
            try:
                r = client.messages.create(
                    model=MODEL, max_tokens=2000,
                    system=SYSTEEM.format(titel=k["titel"]),
                    messages=[{"role": "user", "content": bericht}],
                    output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}})
                script = json.loads(next(b.text for b in r.content if b.type == "text"))
            except Exception as fout:   # noqa: BLE001  zonder Claude gaat de video gewoon door
                print("video: Claude gaf een fout (%s), vaste tekst" % fout)
                break
            reden = controleer(script, k)
            if not reden:
                script["door"] = "claude"
                return script
            print("video: tekst afgekeurd (%s)" % reden)
            bericht += "\n\nJe vorige tekst werd afgekeurd: %s. Houd je aan de regels." % reden
    script = vast_script(k)
    script["door"] = "sjabloon"
    return script


# ---------------------------------------------------------------- stem

def stem(tekst, doel):
    if os.environ.get("VIDEO_STIL"):   # testen zonder internet: stilte zo lang als de zin ongeveer duurt
        sec = max(1.5, len(tekst.split()) / 2.7)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", "%.2f" % sec,
                        str(doel)], check=True)
        return
    import edge_tts
    for poging in range(3):
        try:
            asyncio.run(edge_tts.Communicate(tekst, STEM, rate="+6%").save(str(doel)))
            if doel.stat().st_size > 1000:
                return
        except Exception as fout:   # noqa: BLE001
            print("video: stem mislukt (%s), poging %d" % (fout, poging + 1))
        time.sleep(3)
    raise RuntimeError("geen stem")


def duur(pad):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                          str(pad)]).decode())


# ---------------------------------------------------------------- beeld

def schaduwtekst(teken, xy, tekst, font, kleur="white", anchor="la"):
    x, y = xy
    teken.text((x + 3, y + 4), tekst, font=font, fill=(0, 0, 0, 120), anchor=anchor)
    teken.text((x, y), tekst, font=font, fill=kleur, anchor=anchor)


def achtergrond(foto):
    """Vage, donkere versie van de foto als vulling van het hele 9:16-beeld."""
    bg = ImageOps.fit(foto, (B // 4, H // 4), Image.LANCZOS).filter(ImageFilter.GaussianBlur(10)).resize((B, H), Image.BICUBIC)
    laag = Image.new("RGB", (B, H), DONKERBLAUW)
    return Image.blend(bg, laag, 0.55)


class Scene:
    """Eén stuk van de video: achtergrond, (bewegende) foto en tekstlaag die in beeld schuift."""

    def __init__(self, duur, foto=None, laag=None, vak=None, vol=False, bg=None):
        self.duur, self.laag, self.vak, self.vol = duur, laag, vak, vol
        self.foto = Image.open(ROOT / foto).convert("RGB") if foto else None
        if bg is not None:
            self.bg = bg
        elif self.foto and not vol:
            self.bg = achtergrond(self.foto)
        else:
            self.bg = Image.new("RGB", (B, H), DONKERBLAUW)
        if self.foto and not vol:
            x0, y0, x1, y1 = vak
            self.vakfoto = ImageOps.fit(self.foto, (x1 - x0, y1 - y0), Image.LANCZOS, centering=(0.5, 0.45))
            self.masker = Image.new("L", self.vakfoto.size, 0)
            ImageDraw.Draw(self.masker).rounded_rectangle((0, 0, *self.vakfoto.size), radius=36, fill=255)

    def frame(self, t):
        p = min(max(t / self.duur, 0), 1)
        img = self.bg.copy()
        if self.foto and self.vol:
            # schermvullend met langzame inzoom (Ken Burns)
            z = 1.0 + 0.10 * p
            vul = ImageOps.fit(self.foto, (B, H), Image.LANCZOS, centering=(0.5, 0.5))
            w, h = B / z, H / z
            img = vul.resize((B, H), Image.BICUBIC, box=((B - w) / 2, (H - h) / 2 - 20 * p, (B + w) / 2, (H + h) / 2 - 20 * p))
            img = Image.blend(img, Image.new("RGB", (B, H), DONKERBLAUW), 0.35)
        elif self.foto:
            vw, vh = self.vakfoto.size
            z = 1.0 + 0.12 * p
            w, h = vw / z, vh / z
            dx = (vw - w) * (0.3 + 0.4 * p)   # zoomt in en schuift een beetje mee
            stuk = self.vakfoto.resize((vw, vh), Image.BICUBIC, box=(dx, (vh - h) / 2, dx + w, (vh + h) / 2))
            img.paste(stuk, self.vak[:2], self.masker)
        if self.laag:
            # tekst schuift in de eerste 0,45 seconde omhoog en wordt zichtbaar
            a = min(max((t - 0.15) / 0.45, 0), 1)
            a = 1 - (1 - a) ** 3
            if a > 0:
                laag = self.laag
                if a < 1:
                    laag = laag.copy()
                    laag.putalpha(laag.getchannel("A").point(lambda v: int(v * a)))
                img.paste(laag, (0, int(40 * (1 - a))), laag)
        return img


def logo_laag(teken_op, hoogte, xy):
    lg = social.logo(hoogte)
    teken_op.paste(lg, xy, lg)


def laag_intro(titel, periode):
    laag = Image.new("RGBA", (B, H), (0, 0, 0, 0))
    t = ImageDraw.Draw(laag)
    logo_laag(laag, 84, ((B - social.logo(84).width) // 2, 230))
    social.label_tekst(t, (90, 700), "DIT WEEKEND", GROEN)
    f, r = passend(t, titel, B - 180, [118, 104, 92], 4)
    y = 790
    for regel in r:
        schaduwtekst(t, (90, y), regel, f)
        y += round(f.size * 1.12)
    schaduwtekst(t, (90, y + 30), periode, lettertype(54, "SemiBold"), LICHT)
    schaduwtekst(t, (90, y + 100), "in en rond Nijmegen", lettertype(54, "SemiBold"), LICHT)
    return laag


VAK = (60, 330, B - 60, 1050)


def laag_item(nummer, totaal, item, uitgelicht):
    laag = Image.new("RGBA", (B, H), (0, 0, 0, 0))
    t = ImageDraw.Draw(laag)
    logo_laag(laag, 60, (60, 150))
    f = lettertype(40, "ExtraBold")
    t.text((B - 60, 182), "%d / %d" % (nummer, totaal), font=f, fill="white", anchor="rm")
    # nummer in een groene cirkel, half over de foto
    cx, cy, r_ = 150, VAK[3], 72
    t.ellipse((cx - r_, cy - r_, cx + r_, cy + r_), fill=GROEN, outline="white", width=6)
    t.text((cx, cy + 4), str(nummer), font=lettertype(84, "ExtraBold"), fill="white", anchor="mm")
    if uitgelicht:
        social.label_tekst(t, (250, cy - 26), "UITGELICHT", BLAUW)
    y = VAK[3] + 110
    f, r = passend(t, item["titel"], B - 140, [76, 68, 60, 54], 3)
    for regel in r:
        schaduwtekst(t, (70, y), regel, f)
        y += round(f.size * 1.16)
    wanneer, _, waar = item["sub"].partition(" · ")
    sub = lettertype(46, "SemiBold")
    for regel in regels(t, wanneer, sub, B - 140, 2):
        schaduwtekst(t, (70, y + 20), regel, sub, LICHT)
        y += 60
    for regel in regels(t, waar, sub, B - 140, 2):
        schaduwtekst(t, (70, y + 20), regel, sub, LICHT)
        y += 60
    return laag


def laag_slot():
    laag = Image.new("RGBA", (B, H), (0, 0, 0, 0))
    t = ImageDraw.Draw(laag)
    lg = social.logo(150)
    laag.paste(lg, ((B - lg.width) // 2, 640), lg)
    schaduwtekst(t, (B // 2, 960), "Alle tijden en meer tips:", lettertype(54, "SemiBold"), LICHT, anchor="mm")
    schaduwtekst(t, (B // 2, 1050), "nijmegenonline.nl", lettertype(84, "ExtraBold"), anchor="mm")
    social.label_tekst(t, ((B - 470) // 2, 1180), "VOLG ONS VOOR MEER TIPS", GROEN)
    return laag


# ---------------------------------------------------------------- video

def maak(vandaag, uit):
    """Maakt de mp4 en geeft (pad, info) of None als er te weinig evenementen zijn."""
    k = kies(vandaag)
    if not k:
        print("video: te weinig evenementen voor dit weekend")
        return None
    script = schrijf_script(k)
    zinnen = [script["intro"]] + ["%s. %s" % (["Eén", "Twee", "Drie", "Vier", "Vijf"][i], z)
                                  for i, z in enumerate(script["evenementen"])] + [script["afsluiter"]]
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="video-"))
    stemmen = []
    for i, z in enumerate(zinnen):
        stem(z, tmp / ("%02d.mp3" % i))
        stemmen.append(duur(tmp / ("%02d.mp3" % i)))
    # elke scène duurt zo lang als zijn zin, plus wat lucht
    duren = [s + 0.7 for s in stemmen]
    duren[0] = max(duren[0], 3.0)
    duren[-1] = stemmen[-1] + 1.4
    van, tot = weekend(vandaag)
    periode = ("%d t/m %d %s" % (van.day, tot.day, MAANDEN[tot.month - 1]) if van.month == tot.month
               else "%d %s t/m %d %s" % (van.day, MAANDEN[van.month - 1][:3], tot.day, MAANDEN[tot.month - 1][:3]))
    if van == tot:
        periode = "%s %d %s" % (DAGEN[van.weekday()], van.day, MAANDEN[van.month - 1])
    voorblad = VOORBLAD[vandaag.toordinal() % len(VOORBLAD)]
    scenes = [Scene(duren[0], voorblad, laag_intro(k["titel"], periode), vol=True)]
    for i, item in enumerate(k["items"]):
        scenes.append(Scene(duren[i + 1], item["foto"], laag_item(i + 1, len(k["items"]), item, item.get("uitgelicht")), VAK))
    slot_bg = achtergrond(Image.open(ROOT / voorblad).convert("RGB"))
    scenes.append(Scene(duren[-1], None, laag_slot(), bg=slot_bg))

    # geluid: elke zin op zijn plek (scènes overlappen FADE seconden)
    starts, t = [], 0.0
    for s in scenes:
        starts.append(t)
        t += s.duur - FADE
    totaal = t + FADE
    filters, invoer = [], []
    for i, st in enumerate(starts):
        invoer += ["-i", str(tmp / ("%02d.mp3" % i))]
        ms = int((st + (0.25 if i else 0.3)) * 1000)
        filters.append("[%d:a]adelay=%d|%d[a%d]" % (i, ms, ms, i))
    mix = "".join("[a%d]" % i for i in range(len(starts)))
    filters.append("%samix=inputs=%d:normalize=0,apad,atrim=0:%.2f[stem]" % (mix, len(starts), totaal))
    if MUZIEK.is_file():
        invoer += ["-stream_loop", "-1", "-i", str(MUZIEK)]
        n = len(starts)
        filters.append("[%d:a]volume=0.12,atrim=0:%.2f,afade=t=out:st=%.2f:d=1.5[muz]" % (n, totaal, totaal - 1.5))
        filters.append("[stem][muz]amix=inputs=2:normalize=0[ruw]")
    else:
        filters.append("[stem]anull[ruw]")
    filters.append("[ruw]loudnorm=I=-14:TP=-1.5:LRA=11[uit]")   # even hard als andere Reels en Shorts
    subprocess.run(["ffmpeg", "-y", "-v", "error", *invoer, "-filter_complex", ";".join(filters), "-map", "[uit]",
                    "-ar", "48000", "-ac", "2", str(tmp / "geluid.wav")], check=True)

    uit.parent.mkdir(parents=True, exist_ok=True)
    ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (B, H),
                           "-r", str(FPS), "-i", "-", "-i", str(tmp / "geluid.wav"), "-c:v", "libx264", "-preset", "medium",
                           "-crf", "21", "-pix_fmt", "yuv420p", "-profile:v", "high", "-c:a", "aac", "-b:a", "160k",
                           "-movflags", "+faststart", "-shortest", str(uit)], stdin=subprocess.PIPE)
    for n in range(int(totaal * FPS)):
        tt = n / FPS
        i = max(j for j, st in enumerate(starts) if st <= tt)
        img = scenes[i].frame(tt - starts[i])
        if i > 0 and tt - starts[i] < FADE:
            a = (tt - starts[i]) / FADE
            img = Image.blend(scenes[i - 1].frame(tt - starts[i - 1]), img, a)
        ff.stdin.write(img.tobytes())
    ff.stdin.close()
    if ff.wait():
        raise RuntimeError("ffmpeg faalde")
    info = {"week": "%d-W%02d" % vandaag.isocalendar()[:2], "titel": k["titel"], "periode": periode,
            "sleutels": k["sleutels"], "script": script, "duur": round(totaal, 1),
            "evenementen": [{"titel": b["titel"], "wanneer": b["wanneer"], "locatie": b["locatie"]} for b in k["bron"]["evenementen"]]}
    uit.with_suffix(".json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    print("video: %s (%.1f s, tekst door %s)" % (uit, totaal, script["door"]))
    return uit, info


# ---------------------------------------------------------------- teksten bij de video

def bijschrift(info, inst, platform):
    s = info["script"]
    lijst = "\n".join("• %s (%s, %s)" % (e["titel"], e["wanneer"], e["locatie"]) for e in info["evenementen"])
    tags = list(dict.fromkeys(inst.get("hashtags", []) + [re.sub(r"[^a-z0-9]", "", t.lower()) for t in s.get("hashtags", [])]))
    tags = [t for t in tags if 2 < len(t) <= 25][:6]
    if platform == "instagram":
        return ("%s\n\n%s\n\nAlle tijden en meer tips via de link in onze bio.\n\n%s"
                % (s["intro"], lijst, " ".join("#" + t for t in tags)))[:2200]
    if platform == "facebook":
        return "%s\n\n%s\n\n👉 %s/dit-weekend/" % (s["intro"], lijst, social.SITE)
    # YouTube: titel apart, hier de beschrijving
    return ("%s\n\n%s\n\nAlle tijden en meer tips: %s/dit-weekend/\n\n%s"
            % (s["intro"], lijst, social.SITE, " ".join("#" + t for t in tags + ["shorts"])))[:4900]


# ---------------------------------------------------------------- plaatsen

class Meta(social.Meta):
    RUPLOAD = "https://rupload.facebook.com"

    def upload(self, url, video, token=None):
        import requests
        data = pathlib.Path(video).read_bytes()
        kop = {"Authorization": "OAuth " + (token or self.token), "offset": "0", "file_size": str(len(data))}
        r = requests.post(url, headers=kop, data=data, timeout=600)
        if r.status_code >= 400:
            raise RuntimeError("upload %s: %s" % (url, r.text[:500]))
        return r.json()

    def bron_facebook(self, video_id):
        """Openbare link naar een Facebook-video (die gebruikt Instagram als de directe upload niet lukt)."""
        for _ in range(30):
            bron = self.vraag("GET", "/" + video_id, fields="source", access_token=self.token).get("source")
            if bron:
                return bron
            time.sleep(10)
        raise RuntimeError("Facebook gaf geen link naar de video")

    def reel_instagram(self, video, tekst, facebook_id=None, link=None):
        """Instagram haalt de video het liefst zelf op van een gewone link (test 5 december: altijd goed). De directe
        upload gaf op 4 en 5 december meestal ProcessingFailedError; die en de Facebook-link blijven als reserve."""
        pogingen = ([("link", None)] if link else []) + [("resumable", self.token), ("resumable", os.environ.get("META_TOKEN"))]
        if facebook_id:
            pogingen.append(("facebook", None))
        fouten = []
        for soort, token in pogingen:
            try:
                if soort == "resumable":
                    c = self.vraag("POST", "/%s/media" % self.ig, media_type="REELS", upload_type="resumable",
                                   caption=tekst, share_to_feed="true", access_token=self.token)
                    self.upload(c.get("uri") or "%s/ig-api-upload/%s/%s" % (self.RUPLOAD, social.GRAPH.rsplit("/", 1)[1],
                                                                            c["id"]), video, token)
                else:
                    url = link if soort == "link" else self.bron_facebook(facebook_id)
                    c = self.vraag("POST", "/%s/media" % self.ig, media_type="REELS", video_url=url,
                                   caption=tekst, share_to_feed="true", access_token=self.token)
                break
            except RuntimeError as fout:
                print("video: Instagram via %s lukt niet (%s)" % (soort, str(fout)[:200]))
                fouten.append(str(fout))
        else:
            raise RuntimeError("Instagram: " + " | ".join(fouten))
        for _ in range(60):   # video's verwerken duurt langer dan foto's
            status = self.vraag("GET", "/" + c["id"], fields="status_code,status", access_token=self.token)
            if status.get("status_code") == "FINISHED":
                break
            if status.get("status_code") in ("ERROR", "EXPIRED"):
                raise RuntimeError("Instagram kon de video niet verwerken: %s" % status.get("status"))
            time.sleep(10)
        else:
            raise RuntimeError("Instagram bleef bezig met de video")
        media = self.vraag("POST", "/%s/media_publish" % self.ig, creation_id=c["id"], access_token=self.token)["id"]
        link = self.vraag("GET", "/" + media, fields="permalink", access_token=self.token).get("permalink")
        return media, link

    def reel_facebook(self, video, tekst):
        start = self.vraag("POST", "/%s/video_reels" % self.pagina, upload_phase="start", access_token=self.token)
        self.upload(start.get("upload_url") or "%s/video-upload/%s/%s" % (self.RUPLOAD, social.GRAPH.rsplit("/", 1)[1],
                                                                          start["video_id"]), video)
        self.vraag("POST", "/%s/video_reels" % self.pagina, upload_phase="finish", video_id=start["video_id"],
                   video_state="PUBLISHED", description=tekst, access_token=self.token)
        return start["video_id"]


def openbare_link(pad):
    """Zet de video als enige bestand op de branch video-bestanden (die wordt elke keer vervangen, zodat de
    repository niet groeit) en geeft de raw-link. Vraagt GITHUB_TOKEN; zonder token None."""
    import base64
    import requests
    if not os.environ.get("GITHUB_TOKEN") or not os.environ.get("GITHUB_REPOSITORY"):
        return None
    repo = os.environ["GITHUB_REPOSITORY"]

    def api(methode, pad_, **data):
        r = requests.request(methode, "https://api.github.com/repos/%s/git/%s" % (repo, pad_), json=data or None, timeout=120,
                             headers={"Authorization": "Bearer " + os.environ["GITHUB_TOKEN"],
                                      "Accept": "application/vnd.github+json"})
        return r
    try:
        blob = api("POST", "blobs", content=base64.b64encode(pathlib.Path(pad).read_bytes()).decode(), encoding="base64")
        blob.raise_for_status()
        boom = api("POST", "trees", tree=[{"path": "video.mp4", "mode": "100644", "type": "blob", "sha": blob.json()["sha"]}])
        boom.raise_for_status()
        commit = api("POST", "commits", message="Video %s" % pathlib.Path(pad).stem, tree=boom.json()["sha"], parents=[])
        commit.raise_for_status()
        sha = commit.json()["sha"]
        r = api("PATCH", "refs/heads/video-bestanden", sha=sha, force=True)
        if r.status_code == 422 or r.status_code == 404:
            r = api("POST", "refs", ref="refs/heads/video-bestanden", sha=sha)
        r.raise_for_status()
    except requests.RequestException as fout:
        print("video: geen openbare link (%s)" % fout)
        return None
    link = "https://raw.githubusercontent.com/%s/%s/video.mp4" % (repo, sha)
    for _ in range(12):   # even wachten tot GitHub hem serveert
        try:
            if requests.head(link, timeout=20).status_code == 200:
                break
        except requests.RequestException:
            pass
        time.sleep(10)
    return link


class YouTube:
    def __init__(self):
        import requests
        self.s = requests.Session()
        r = self.s.post("https://oauth2.googleapis.com/token", data={
            "client_id": os.environ["YOUTUBE_CLIENT_ID"], "client_secret": os.environ["YOUTUBE_CLIENT_SECRET"],
            "refresh_token": os.environ["YOUTUBE_REFRESH_TOKEN"], "grant_type": "refresh_token"}, timeout=30)
        if r.status_code >= 400:
            raise RuntimeError("YouTube-token werkt niet (%s); zie stap 3 in docs/youtube-koppelen.md" % r.text[:300])
        self.s.headers["Authorization"] = "Bearer " + r.json()["access_token"]

    def kanaal(self):
        r = self.s.get("https://www.googleapis.com/youtube/v3/channels", params={"part": "snippet", "mine": "true"}, timeout=30)
        r.raise_for_status()
        items = r.json().get("items", [])
        return items[0]["snippet"]["title"] if items else None

    def upload(self, video, titel, beschrijving, tags, zichtbaar):
        meta = {"snippet": {"title": titel[:100], "description": beschrijving, "tags": tags, "categoryId": "19",
                            "defaultLanguage": "nl", "defaultAudioLanguage": "nl"},
                "status": {"privacyStatus": zichtbaar, "selfDeclaredMadeForKids": False}}
        data = pathlib.Path(video).read_bytes()
        r = self.s.post("https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
                        json=meta, headers={"X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(len(data))},
                        timeout=60)
        if r.status_code >= 400:
            raise RuntimeError("YouTube: %s" % r.text[:500])
        r = self.s.put(r.headers["Location"], data=data, headers={"Content-Type": "video/mp4"}, timeout=900)
        if r.status_code >= 400:
            raise RuntimeError("YouTube upload: %s" % r.text[:500])
        return r.json()["id"]


def plaatsen(vandaag):
    inst = lees(INSTELLINGEN, {})
    if not inst.get("aan"):
        print("video: staat uit (aan: false in data/video-instellingen.json)")
        return
    if vandaag.weekday() not in inst.get("dagen", [3, 4]):
        print("video: vandaag geen videodag")
        return
    nu = datetime.datetime.now(AMSTERDAM)
    van, tot = inst.get("plaatsen_tussen", [11, 21])
    if "--nu" not in sys.argv and not van <= nu.hour < tot:
        print("video: buiten de plaatsingstijd (%d tot %d uur)" % (van, tot))
        return
    log = lees(LOG, [])
    week = "%d-W%02d" % vandaag.isocalendar()[:2]
    regel = next((r for r in log if r["week"] == week), None)
    platforms = [p for p in ("instagram", "facebook", "youtube") if inst.get(p)]
    if regel and all(regel.get(p + "_id") for p in platforms):
        print("video: deze week al geplaatst")
        return
    gemaakt = maak(vandaag, ROOT / "_video" / ("%s.mp4" % week))
    if not gemaakt:
        return
    pad, info = gemaakt
    if not regel:
        regel = {"week": week, "datum": vandaag.isoformat(), "titel": info["titel"], "sleutels": info["sleutels"],
                 "tekst_door": info["script"]["door"]}
        log.append(regel)
    fouten = []
    if ("instagram" in platforms or "facebook" in platforms) and os.environ.get("META_TOKEN"):
        meta = Meta()
        # eerst Facebook: de link naar die video is de reserveroute voor Instagram
        if "facebook" in platforms and not regel.get("facebook_id"):
            try:
                regel["facebook_id"] = meta.reel_facebook(pad, bijschrift(info, inst, "facebook"))
            except RuntimeError as fout:
                fouten.append(str(fout))
        if "instagram" in platforms and meta.ig and not regel.get("instagram_id"):
            try:
                regel["instagram_id"], regel["instagram_link"] = meta.reel_instagram(
                    pad, bijschrift(info, inst, "instagram"), regel.get("facebook_id"), openbare_link(pad))
            except RuntimeError as fout:
                fouten.append(str(fout))
    if "youtube" in platforms and not regel.get("youtube_id"):
        if os.environ.get("YOUTUBE_REFRESH_TOKEN"):
            try:
                yt = YouTube()
                titel = "%s in Nijmegen (%s) #shorts" % (info["titel"][0].upper() + info["titel"][1:], info["periode"])
                tags = ["Nijmegen", "NijmegenOnline", "uitgaan", "weekend", "agenda"]
                regel["youtube_id"] = yt.upload(pad, titel, bijschrift(info, inst, "youtube"), tags,
                                                inst.get("youtube_zichtbaar", "public"))
                regel["youtube_link"] = "https://youtube.com/shorts/" + regel["youtube_id"]
            except RuntimeError as fout:
                fouten.append(str(fout))
        else:
            fouten.append("YOUTUBE_REFRESH_TOKEN ontbreekt, zie docs/youtube-koppelen.md")
    regel["fouten"] = fouten
    schrijf(LOG, log)
    print("video: %s" % json.dumps({k: v for k, v in regel.items() if k.endswith(("_link", "_id"))}))
    if fouten:
        print("::error::" + " | ".join(fouten))
        sys.exit(1)


if __name__ == "__main__":
    args = sys.argv[1:]
    stap = args[0] if args else ""
    datum = (datetime.date.fromisoformat(args[args.index("--datum") + 1]) if "--datum" in args
             else datetime.datetime.now(AMSTERDAM).date())
    if stap == "maken":
        doel = pathlib.Path(args[args.index("--uit") + 1]) if "--uit" in args else ROOT / "_video" / ("%s.mp4" % datum)
        maak(datum, doel.resolve())
    elif stap == "weekend":
        plaatsen(datum)
    else:
        print(__doc__)
        sys.exit(2)
