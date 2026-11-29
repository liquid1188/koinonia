#!/usr/bin/env python3
"""Resolve the site's pictures on Wikimedia Commons.

Writes builder/data/images.json. Nothing is downloaded: the site loads each
picture from Wikimedia, and this file records its address, size, author and
licence so that every picture can be credited. Run by hand when the list changes.

    python3 builder/images.py            # art and country photos
    python3 builder/images.py --art      # art only
"""
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

D = Path(__file__).resolve().parent / "data"
UA = {"User-Agent": "KoinoniaBot/1.0 (+https://liquid1188.github.io/koinonia/)"}

# slot: (Commons file, caption, focal point as CSS object-position)
ART = {
    "advent": ("File:La Anunciación, by Fra Angelico, from Prado in Google Earth.jpg", "Fra Angelico, The Annunciation, about 1426. Museo del Prado, Madrid", "60% 40%"),
    "christmas": ("File:Gerard van Honthorst - Adoration of the Shepherds (1622).jpg", "Gerard van Honthorst, Adoration of the Shepherds, 1622", "50% 45%"),
    "lent": ("File:Cristo crucificado.jpg", "Diego Velázquez, Christ Crucified, about 1632. Museo del Prado, Madrid", "50% 22%"),
    "easter": ("File:Piero della Francesca - Resurrection - WGA17609.jpg", "Piero della Francesca, The Resurrection, 1460s. Museo Civico, Sansepolcro", "50% 25%"),
    "ordinary": ("File:Carl Bloch - The Sermon on the Mount.jpg", "Carl Bloch, The Sermon on the Mount, 1877. Frederiksborg Castle, Denmark", "50% 30%"),
    "read": ("File:Saint Jerome Writing-Caravaggio (1605-6).jpg", "Caravaggio, Saint Jerome Writing, about 1605. Galleria Borghese, Rome", "50% 50%"),
    "watch": ("File:Santa Capilla, París, Francia, 2022-11-01, DD 80-82 HDR.jpg", "The upper chapel of the Sainte-Chapelle, Paris", "50% 40%"),
    "listen": ("File:Da Forli - Angel With Lute fragment.jpg", "Melozzo da Forlì, Angel with a Lute, about 1480. Pinacoteca Vaticana", "50% 30%"),
    "pray": ("File:Jean-François Millet - The Angelus - Google Art Project.jpg", "Jean-François Millet, The Angelus, 1857 to 1859. Musée d'Orsay, Paris", "50% 55%"),
    "learn": ("File:\"Disputation of the Holy Sacrament\" by Raphael, Raphael Rooms, Vatican Museum (48466326127).jpg", "Raphael, Disputation of the Holy Sacrament, 1509 to 1510. Vatican Museums", "50% 40%"),
    "life": ("File:Sagrada Familia del pajarito (Murillo).jpg", "Bartolomé Esteban Murillo, The Holy Family with a Little Bird, about 1650. Museo del Prado, Madrid", "45% 40%"),
    "gather": ("File:Les Noces de Cana - Paolo Veronese - Musée du Louvre Peintures INV 142 ; MR 384.jpg", "Paolo Veronese, The Wedding Feast at Cana, 1563. Musée du Louvre, Paris", "50% 60%"),
    "serve": ("File:Vincent van Gogh - The Good Samaritan, 1890 - Google Art Project.jpg", "Vincent van Gogh, The Good Samaritan, after Delacroix, 1890. Kröller-Müller Museum, Otterlo", "50% 45%"),
    "shop": ("File:Francisco de Zurbarán - Still Life with Lemons, Oranges and a Rose.jpg", "Francisco de Zurbarán, Still Life with Lemons, Oranges and a Rose, 1633. Norton Simon Museum, Pasadena", "50% 50%"),
    "church": ("File:Perugino - Entrega de las llaves a San Pedro (Capilla Sixtina, 1481-82).jpg", "Pietro Perugino, The Delivery of the Keys, 1481 to 1482. Sistine Chapel, Vatican City", "50% 55%"),
    "near": ("File:1572 Typus Orbis Terrarum Ortelius.jpg", "Abraham Ortelius, map of the world, 1572", "50% 50%"),
    "becoming": ("File:Piero della Francesca - Battesimo di Cristo (National Gallery, London).jpg", "Piero della Francesca, The Baptism of Christ. National Gallery, London", "50% 30%"),
    "ask": ("File:Saint Thomas Aquinas (Crivelli, 15th-century).jpg", "Carlo Crivelli, Saint Thomas Aquinas, 1476. National Gallery, London", "50% 22%"),
}


# Auto-picked photos that are wrong for the purpose (no longer Catholic, ruined, or in another country) and clearer names.
DROP = {"GB", "NO", "CY", "GL", "PS", "LY", "SO", "EH"}
NAMES = {"CH": "Basilica of Valère, Sion", "FI": "St. Henry's Cathedral, Helsinki", "IS": "Landakot Cathedral, Reykjavík",
         "US": "St. Patrick's Cathedral, New York", "AU": "St Patrick's Cathedral, Melbourne", "JP": "St. Mary's Cathedral, Tokyo",
         "IL": "Church of the Holy Sepulchre, Jerusalem", "IN": "San Thome Basilica, Chennai", "KE": "Holy Family Basilica, Nairobi"}


def get(url, tries=5):
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90) as r:
                return json.load(r)
        except Exception as e:  # noqa: BLE001
            print(f"  waiting after: {e}", file=sys.stderr)
            time.sleep(8 * (attempt + 1))
    raise SystemExit("Wikimedia did not answer; images.json left unchanged")


def plain(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def commons(titles, width):
    """Address, size, author and licence for each file title."""
    out = {}
    for i in range(0, len(titles), 40):
        q = urllib.parse.urlencode({"action": "query", "format": "json", "titles": "|".join(titles[i:i + 40]), "prop": "imageinfo",
                                    "iiprop": "url|size|extmetadata", "iiurlwidth": width,
                                    "iiextmetadatafilter": "Artist|LicenseShortName|LicenseUrl"})
        d = get("https://commons.wikimedia.org/w/api.php?" + q)["query"]
        back = {n["to"]: n["from"] for n in d.get("normalized", [])}
        for p in d["pages"].values():
            if "imageinfo" not in p:
                continue
            ii = p["imageinfo"][0]
            m = ii.get("extmetadata", {})
            out[back.get(p["title"], p["title"])] = {
                "src": ii.get("thumburl") or ii["url"], "w": ii.get("thumbwidth") or ii["width"], "h": ii.get("thumbheight") or ii["height"],
                "page": ii["descriptionurl"], "by": plain(m.get("Artist", {}).get("value", ""))[:80],
                "licence": m.get("LicenseShortName", {}).get("value", ""), "licence_url": m.get("LicenseUrl", {}).get("value", "")}
        time.sleep(3)
    return out


def art():
    files = [v[0] for v in ART.values()]
    big, small = commons(files, 1280), commons(files, 500)
    out = {}
    for slot, (f, caption, focus) in ART.items():
        if f not in big:
            print(f"  ! not found: {f}", file=sys.stderr)
            continue
        out[slot] = {**big[f], "small": small.get(f, big[f])["src"], "caption": caption, "focus": focus,
                     "pd": big[f]["licence"].lower().startswith(("public domain", "pd", "cc0"))}
    return out


def cathedrals():
    """One cathedral with a photo for each country: the seat of a Catholic diocese, the one most written about."""
    q = """SELECT ?iso ?c ?name ?img ?links WHERE {
      { ?d wdt:P31/wdt:P279* wd:Q3146899 ; wdt:P1885 ?c ; wdt:P17 ?k . FILTER NOT EXISTS { ?d wdt:P576 ?e } }
      UNION { VALUES (?c ?k) { (wd:Q12512 wd:Q237) } }
      ?c wdt:P18 ?img ; wikibase:sitelinks ?links . ?k wdt:P297 ?iso .
      ?c rdfs:label ?name FILTER(LANG(?name)='en') }"""
    rows = get("https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(q))["results"]["bindings"]
    best = {}
    for b in rows:
        iso, n = b["iso"]["value"], int(b["links"]["value"])
        if iso not in best or n > best[iso][0]:
            f = "File:" + urllib.parse.unquote(b["img"]["value"].rsplit("/", 1)[1]).replace("_", " ")
            best[iso] = (n, b["name"]["value"], f)
    info = commons([v[2] for v in best.values()], 960)
    out = {}
    for iso, (_, name, f) in best.items():
        if f in info and info[f]["licence"] and iso not in DROP:
            out[iso] = {**info[f], "name": NAMES.get(iso, name)}
    return out


def main():
    p = D / "images.json"
    old = json.loads(p.read_text()) if p.exists() else {}
    print("Art…")
    data = {"art": old.get("art", {}) if "--cathedrals" in sys.argv else art(), "countries": old.get("countries", {})}
    if "--art" not in sys.argv:
        print("Cathedrals…")
        data["countries"] = cathedrals()
    p.write_text(json.dumps(data, ensure_ascii=False, indent=0))
    print(f"Wrote {len(data['art'])} artworks and {len(data['countries'])} country photos")


if __name__ == "__main__":
    main()
