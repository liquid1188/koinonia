#!/usr/bin/env python3
"""Build the worldwide skeleton of the Church from Wikidata (open data, CC0).

Writes builder/data/world.json: for every country, its bishops' conference,
its dioceses and eparchies, and its Catholic universities, each with a website
where Wikidata has one. Run by hand (or monthly); the site build reads the file.

    python3 builder/world.py
"""
import collections
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent / "data" / "world.json"
UA = {"User-Agent": "KoinoniaBot/1.0 (+https://liquid1188.github.io/koinonia/)"}

# Kinds of circumscription that no longer exist or have no people in them.
DEAD = re.compile(r"titular|defunct|suppressed|former|imperial abbey", re.I)

RENAME = {
    "United States of America": "United States", "People's Republic of China": "China",
    "Kingdom of the Netherlands": "Netherlands", "Republic of Ireland": "Ireland",
    "The Gambia": "Gambia", "The Bahamas": "Bahamas", "Kingdom of Denmark": "Denmark",
    "State of Palestine": "Palestine", "Federated States of Micronesia": "Micronesia",
    "Democratic Republic of the Congo": "DR Congo", "Republic of the Congo": "Congo",
    "East Timor": "Timor-Leste", "Czech Republic": "Czechia", "Ivory Coast": "Côte d'Ivoire",
}


def sparql(q, timeout=180):
    url = "https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(q)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return json.load(r)["results"]["bindings"]
        except Exception as e:  # noqa: BLE001
            print(f"  retrying after: {e}", file=sys.stderr)
            time.sleep(8 * (attempt + 1))
    raise SystemExit("Wikidata did not answer; world.json left unchanged")


def val(b, k):
    return b.get(k, {}).get("value", "")


def site(u):
    return u if u.startswith(("http://", "https://")) and " " not in u else ""


def clean(name):
    name = re.sub(r"^Roman Catholic ", "", name)
    name = re.sub(r"^Catholic (Diocese|Archdiocese|Eparchy|Archeparchy)", r"\1", name)
    return name[0].upper() + name[1:]


def patch(countries):
    """Fixes for places the ISO-code join misses."""
    # Dutch dioceses sit under "Kingdom of the Netherlands", which carries no ISO code in Wikidata.
    nl = countries.setdefault("NL", {"name": "Netherlands", "conferences": [], "dioceses": [], "universities": []})
    nl["name"] = "Netherlands"
    if not nl["dioceses"]:
        time.sleep(2)
        seen = set()
        for b in sparql("""SELECT DISTINCT ?d ?name ?site ?typeName WHERE {
          ?d wdt:P31 ?type . ?type wdt:P279* wd:Q3146899 . { ?d wdt:P17 wd:Q29999 } UNION { ?d wdt:P17 wd:Q55 }
          ?d rdfs:label ?name FILTER(LANG(?name)='en') ?type rdfs:label ?typeName FILTER(LANG(?typeName)='en')
          OPTIONAL { ?d wdt:P856 ?site } FILTER NOT EXISTS { ?d wdt:P576 ?e } }"""):
            if DEAD.search(val(b, "typeName")) or val(b, "d") in seen:
                continue
            seen.add(val(b, "d"))
            nl["dioceses"].append({"name": clean(val(b, "name")), "url": site(val(b, "site")), "east": False})
    if not nl["conferences"]:
        nl["conferences"].append({"name": "Bishops' Conference of the Netherlands", "url": "https://www.rkkerk.nl/"})
    # Territories with their own time zone and their own local Church get their own page.
    for cc, name, parent, names in (("HK", "Hong Kong", "CN", ["Diocese of Hong Kong"]), ("MO", "Macau", "CN", ["Diocese of Macau"]),
                                    ("GU", "Guam", "US", ["Archdiocese of Agaña"])):
        if parent not in countries:
            continue
        moved = [d for d in countries[parent]["dioceses"] if d["name"] in names]
        countries[parent]["dioceses"] = [d for d in countries[parent]["dioceses"] if d["name"] not in names]
        countries[cc] = {"name": name, "conferences": [], "dioceses": moved, "universities": []}


def main():
    print("Countries…")
    countries = {}
    for b in sparql("SELECT ?iso ?name WHERE { ?c wdt:P297 ?iso ; rdfs:label ?name FILTER(LANG(?name)='en') "
                    "FILTER NOT EXISTS { ?c wdt:P576 ?e } }"):
        n = val(b, "name")
        countries.setdefault(val(b, "iso"), {"name": RENAME.get(n, n), "conferences": [], "dioceses": [], "universities": []})
    time.sleep(2)

    print("Dioceses…")
    rows = sparql("""SELECT ?d ?name ?iso ?site ?typeName WHERE {
      ?d wdt:P31 ?type . ?type wdt:P279* wd:Q3146899 .
      ?d wdt:P17 ?c . ?c wdt:P297 ?iso .
      ?d rdfs:label ?name FILTER(LANG(?name)='en')
      ?type rdfs:label ?typeName FILTER(LANG(?typeName)='en')
      OPTIONAL { ?d wdt:P856 ?site }
      FILTER NOT EXISTS { ?d wdt:P576 ?e } }""")
    ent = collections.OrderedDict()
    for b in rows:
        e = ent.setdefault(val(b, "d"), {"name": val(b, "name"), "cc": set(), "types": set(), "url": ""})
        e["cc"].add(val(b, "iso"))
        e["types"].add(val(b, "typeName"))
        e["url"] = e["url"] or site(val(b, "site"))
    kept = 0
    for e in ent.values():
        if any(DEAD.search(t) for t in e["types"]) or re.match(r"^Q\d+$", e["name"]):
            continue
        east = any(re.search(r"eparch|exarch|Greek|Eastern|armenian|Melkite|Byzantine", t, re.I) for t in e["types"])
        for cc in e["cc"]:
            if cc in countries:
                countries[cc]["dioceses"].append({"name": clean(e["name"]), "url": e["url"], "east": east})
        kept += 1
    print(f"  kept {kept} of {len(ent)}")
    time.sleep(2)

    print("Bishops' conferences…")
    seen = set()
    for b in sparql("""SELECT ?x ?name ?iso ?site WHERE { ?x wdt:P31/wdt:P279* wd:Q637017 ; wdt:P17 ?c . ?c wdt:P297 ?iso .
      ?x rdfs:label ?name FILTER(LANG(?name)='en') OPTIONAL { ?x wdt:P856 ?site }
      FILTER NOT EXISTS { ?x wdt:P576 ?e } }"""):
        key = (val(b, "iso"), val(b, "name"))
        if key in seen or val(b, "iso") not in countries:
            continue
        seen.add(key)
        countries[val(b, "iso")]["conferences"].append({"name": val(b, "name"), "url": site(val(b, "site"))})
    time.sleep(2)

    print("Catholic universities…")
    seen = set()
    for b in sparql("""SELECT ?u ?name ?iso ?site WHERE { ?u wdt:P31/wdt:P279* wd:Q557206 ; wdt:P17 ?c ; wdt:P856 ?site .
      ?c wdt:P297 ?iso . ?u rdfs:label ?name FILTER(LANG(?name)='en')
      FILTER NOT EXISTS { ?u wdt:P576 ?e } }"""):
        key = val(b, "u")
        if key in seen or val(b, "iso") not in countries or not site(val(b, "site")):
            continue
        seen.add(key)
        countries[val(b, "iso")]["universities"].append({"name": val(b, "name"), "url": site(val(b, "site"))})

    patch(countries)
    out = {}
    for cc, c in countries.items():
        if not (c["dioceses"] or c["conferences"]):
            continue
        for k in ("dioceses", "universities", "conferences"):
            c[k].sort(key=lambda x: re.sub(r"^(Arch)?(diocese|eparchy) of ", "", x["name"], flags=re.I))
        out[cc] = c
    OUT.write_text(json.dumps({"fetched": time.strftime("%Y-%m-%d"), "source": "Wikidata (CC0)", "countries": out},
                              ensure_ascii=False, indent=0))
    d = sum(len(c["dioceses"]) for c in out.values())
    u = sum(len(c["universities"]) for c in out.values())
    f = sum(len(c["conferences"]) for c in out.values())
    print(f"Wrote {len(out)} countries, {d} dioceses, {f} conferences, {u} universities")


if __name__ == "__main__":
    main()
