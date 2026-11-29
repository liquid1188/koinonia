#!/usr/bin/env python3
"""Harvest Catholic institutions from Wikidata (CC0), country by country.

Writes builder/data/places.json: {kind: {cc: [[name, url], ...]}}.
Each kind is a class of institution the Church itself designates or runs,
so the list needs no editorial review. Run by hand; the site build only reads the file.
"""
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

D = Path(__file__).resolve().parent / "data"
UA = {"User-Agent": "KoinoniaBot/1.0 (+https://liquid1188.github.io/koinonia/)"}
# kind: (label, Wikidata class, follow subclasses?)
KINDS = {
    "cathedrals": ("Cathedrals", "Q56242215", True),
    "basilicas": ("Basilicas", "Q120560", False),
    "shrines": ("National shrines", "Q200614", False),
    "churches": ("Churches", "Q1088552", False),
    "universities": ("Universities and colleges", "Q557206", True),
    "seminaries": ("Seminaries", "Q14911880", True),
    "schools": ("Schools", "Q1138671", True),
}
DEAD = re.compile(r"^(former|defunct|ruins of|site of)\b", re.I)


def sparql(q, tries=4):
    url = "https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(q)
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
                return json.load(r)["results"]["bindings"]
        except Exception as e:  # noqa: BLE001
            print(f"    retry after: {str(e)[:60]}", file=sys.stderr)
            time.sleep(15 * (attempt + 1))
    return None


def harvest(qid, deep):
    path = "wdt:P31/wdt:P279*" if deep else "wdt:P31"
    q = f"""SELECT ?c ?name ?iso ?site ?en WHERE {{
      ?c {path} wd:{qid} ; wdt:P17 ?k . ?k wdt:P297 ?iso .
      FILTER NOT EXISTS {{ ?c wdt:P576 ?gone }} FILTER NOT EXISTS {{ ?c wdt:P582 ?ended }}
      ?c rdfs:label ?name FILTER(LANG(?name)='en')
      OPTIONAL {{ ?c wdt:P856 ?site }}
      OPTIONAL {{ ?en schema:about ?c ; schema:isPartOf <https://en.wikipedia.org/> }} }}"""
    rows = sparql(q, 2)
    if rows is None:  # a large class: ask for less
        time.sleep(20)
        rows = sparql(f"""SELECT ?c ?name ?iso ?site WHERE {{ ?c wdt:P31 wd:{qid} ; wdt:P17 ?k . ?k wdt:P297 ?iso .
          ?c rdfs:label ?name FILTER(LANG(?name)='en') OPTIONAL {{ ?c wdt:P856 ?site }} }}""")
    if rows is None:
        return None
    out, seen = {}, set()
    for b in rows:
        qid_, name = b["c"]["value"].rsplit("/", 1)[1], b["name"]["value"].strip()
        if qid_ in seen or DEAD.search(name) or re.fullmatch(r"Q\d+", name):
            continue
        seen.add(qid_)
        url = b.get("site", {}).get("value") or b.get("en", {}).get("value") or f"https://www.wikidata.org/wiki/{qid_}"
        out.setdefault(b["iso"]["value"], []).append([name[:90], url])
    for cc in out:
        out[cc].sort(key=lambda x: re.sub(r"^(the|st\.?|saint)\s+", "", x[0].lower()))
    return out


def main():
    p = D / "places.json"
    data = json.loads(p.read_text()) if p.exists() else {}
    only = [a for a in sys.argv[1:] if a in KINDS] or list(KINDS)
    for kind in only:
        label, qid, deep = KINDS[kind]
        print(f"{label}…")
        got = harvest(qid, deep)
        if got is None:
            print(f"  ! no answer; keeping what was there ({sum(len(v) for v in data.get(kind, {}).values())})")
        else:
            data[kind] = got
            print(f"  {sum(len(v) for v in got.values())} in {len(got)} countries")
        p.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
        time.sleep(8)


if __name__ == "__main__":
    main()
