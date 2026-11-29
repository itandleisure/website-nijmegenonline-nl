"""Seizoenskalender: welke seizoensartikelen wanneer worden bijgewerkt.

De kalender staat in data/seizoenskalender.json, wat er al gedaan is in data/seizoenskalender-log.json.
Een geplande taak (1e en 15e van de maand) draait dit script, werkt de rondes bij die aan de beurt zijn en
meldt ze af met --klaar. Werkwijze: zie de README, kopje "Seizoensartikelen".

Gebruik:
  python tools/seizoenskalender.py                   rondes die nu aan de beurt zijn (en nog niet gedaan)
  python tools/seizoenskalender.py --datum 2027-02-15  idem, voor een andere dag
  python tools/seizoenskalender.py --kalender        de hele kalender per maand (Markdown)
  python tools/seizoenskalender.py --controleer      kijkt of alle pagina's bestaan
  python tools/seizoenskalender.py --klaar ID MM-DD "wat er is gedaan"   ronde afmelden
"""
import datetime
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
KALENDER = ROOT / "data" / "seizoenskalender.json"
LOG = ROOT / "data" / "seizoenskalender-log.json"
INHAALDAGEN = 45  # een gemiste ronde (taak niet gedraaid) blijft zo lang aan de beurt
MAANDEN = ["januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus", "september",
           "oktober", "november", "december"]


def laden():
    kalender = json.load(open(KALENDER, encoding="utf-8"))["onderwerpen"]
    log = json.load(open(LOG, encoding="utf-8")) if LOG.exists() else {}
    return kalender, log


def rondedatum(mmdd, vandaag):
    """De laatste keer dat deze maand-dag viel, op of voor vandaag."""
    m, d = (int(x) for x in mmdd.split("-"))
    dag = datetime.date(vandaag.year, m, d)
    return dag if dag <= vandaag else datetime.date(vandaag.year - 1, m, d)


def sleutel(onderwerp_id, dag):
    return "%s %s" % (onderwerp_id, dag.isoformat())


def aan_de_beurt(vandaag):
    kalender, log = laden()
    uit = []
    for o in kalender:
        for r in o["rondes"]:
            dag = rondedatum(r["datum"], vandaag)
            if (vandaag - dag).days <= INHAALDAGEN and sleutel(o["id"], dag) not in log:
                uit.append((dag, o, r))
    return sorted(uit, key=lambda x: x[0])


def kalender_md():
    kalender, _ = laden()
    per_maand = {}
    for o in kalender:
        for r in o["rondes"]:
            per_maand.setdefault(r["datum"], []).append((o, r))
    regels = ["| Datum | Onderwerp | Soort ronde | Pagina's |", "|---|---|---|---|"]
    for mmdd in sorted(per_maand):
        m, d = (int(x) for x in mmdd.split("-"))
        for o, r in per_maand[mmdd]:
            regels.append("| %d %s | %s | %s | %s |" % (d, MAANDEN[m - 1], o["naam"], r["soort"],
                                                       ", ".join(o["paginas"])))
    return "\n".join(regels)


def controleer():
    kalender, _ = laden()
    fout = 0
    ids = set()
    for o in kalender:
        if o["id"] in ids:
            print("Dubbel id: %s" % o["id"]); fout += 1
        ids.add(o["id"])
        for p in o["paginas"]:
            if not (ROOT / p.strip("/") / "index.html").exists():
                print("Pagina bestaat niet: %s (%s)" % (p, o["id"])); fout += 1
        for r in o["rondes"]:
            try:
                rondedatum(r["datum"], datetime.date.today())
            except ValueError:
                print("Verkeerde datum %s bij %s" % (r["datum"], o["id"])); fout += 1
    print("Seizoenskalender: %d onderwerpen, %s" % (len(kalender), "%d fouten" % fout if fout else "alles in orde"))
    return fout


def main(args):
    if "--kalender" in args:
        print(kalender_md()); return 0
    if "--controleer" in args:
        return 1 if controleer() else 0
    if "--klaar" in args:
        i = args.index("--klaar")
        onderwerp_id, mmdd = args[i + 1], args[i + 2]
        notitie = args[i + 3] if len(args) > i + 3 else ""
        kalender, log = laden()
        if onderwerp_id not in {o["id"] for o in kalender}:
            print("Onbekend onderwerp: %s" % onderwerp_id); return 1
        dag = rondedatum(mmdd, datetime.date.today())
        log[sleutel(onderwerp_id, dag)] = {"gedaan": datetime.date.today().isoformat(), "notitie": notitie}
        json.dump(dict(sorted(log.items())), open(LOG, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("Afgemeld: %s" % sleutel(onderwerp_id, dag)); return 0
    vandaag = datetime.date.today()
    if "--datum" in args:
        vandaag = datetime.date.fromisoformat(args[args.index("--datum") + 1])
    rondes = aan_de_beurt(vandaag)
    if not rondes:
        print("Geen seizoensrondes aan de beurt op %s." % vandaag.isoformat()); return 0
    for dag, o, r in rondes:
        print("== %s (%s): %s, ronde %s" % (o["id"], o["naam"], r["soort"], dag.strftime("%m-%d")))
        print("   wanneer: %s" % o["wanneer"])
        print("   pagina's: %s" % " ".join(o["paginas"]))
        if o["bronnen"]:
            print("   bronnen: %s" % " ".join(o["bronnen"]))
        if o.get("let_op"):
            print("   let op: %s" % o["let_op"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
