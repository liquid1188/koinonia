"""Build the book library from the two vetted lists.

A book enters only through builder/data/book_authors.tsv (an author's books, whole) or
builder/data/book_picks.tsv (single titles chosen by hand). Records come from Open Library.
Run by hand when the lists change:  python3 builder/books.py   (about ten minutes, it is polite to the API)
Writes builder/data/library.json. The site build reads that file and never calls the API itself.
"""
import json
import math
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

D = Path(__file__).parent / "data"
CACHE = Path("/tmp/olcache")
CACHE.mkdir(exist_ok=True)
UA = {"User-Agent": "koinonia-site-build/1.0 (book library)"}
FIELDS = "key,title,author_name,author_key,first_publish_year,cover_i,edition_count,readinglog_count,language"
WORK_FIELDS = FIELDS + ",subject,publisher"
SMALL = {"a", "an", "the", "and", "but", "or", "for", "nor", "on", "at", "to", "from", "by", "of", "in", "with", "as", "is"}
FOREIGN = {"el", "los", "las", "del", "le", "les", "des", "du", "une", "et", "der", "die", "das", "und", "il", "di", "della", "dello",
           "em", "para", "por", "con", "sin", "sobre", "dios", "dieu", "gott", "amour", "vida", "y", "zur", "zum", "im", "ein", "eine",
           "nella", "nel", "gli", "het", "een", "wiara", "nie", "jest", "aux", "sur", "dans", "pour", "avec", "mit", "von", "vom", "uber",
           "dalla", "sulla", "che", "nos", "na", "ao", "da", "do", "dos", "das", "um", "uma", "la", "lo", "al", "un", "una", "o", "e", "en", "de"}
STRONG_FOREIGN = {"para", "por", "sobre", "dios", "vida", "hechos", "los", "las", "del", "und", "der", "das", "les", "des", "du", "et",
                  "della", "nella", "gli", "het", "een", "zur", "zum", "mit", "von", "pour", "avec", "dans", "sur", "aux", "uma", "dos", "adentro"}
CORPORATE = re.compile(r"press|institute|teen|publish|ministr|staff|society|conference|church|books", re.I)
JUNK = re.compile(r"study guide|workbook|leader'?s? (guide|kit)|participant|\bjournal\b(?! of a soul)|planner|calendar|\bdvd\b|\bcd\b|audio|"
                  r"box(ed)? set|bundle|\bpack\b|sampler|magazine|quarterly|catalog|coloring|spanish edition|large print|\bset\b|"
                  r"teacher'?s? (manual|edition)|answer key|student (book|edition|workbook)|facilitator|\bvol(ume)?\.? ?\d|\bno\. ?\d|"
                  r"selections from|excerpts|\bposter\b|bookmark|pamphlet|\[sound|\[video|homil(y|ies) for|grade \d|encyclop|"
                  r"\bvolume [ivx]+\b|(advent|lent)[a-z ]* \d{4}|reflections \d{4}|reflections english|companion, vol|recipes|\bgift\b", re.I)
# Open Library sometimes files two people of the same name under one author record. A work by an
# author taken whole must look like a religious book, by its subjects, its title or its publisher.
REL = re.compile(r"cathol|christ|relig|spiritual|theolog|bibl|pray|\bgod\b|jesus|church|saint|faith|devotion|sacrament|liturg|gospel|"
                 r"rosary|\bmary\b|marian|pope|papal|vatican|monas|mystic|apologetic|doctrin|eucharist|\blent\b|advent|ethic|philosoph|"
                 r"\bmoral|virtue|\bsoul\b|holy|heaven|angel|\bsin\b|convert|conversion|aquinas|augustin", re.I)
PUBS = re.compile(r"ignatius|ascension|sophia institute|our sunday visitor|\bosv\b|ave maria|word on fire|emmaus|servant|catholic|"
                  r"tan books|scepter|pauline|paulist|liturgical press|loyola|franciscan|anthony messenger|marian press|\bimage\b|"
                  r"doubleday|crossroad|eerdmans|baker|brazos|notre dame|augustine|cluny|sapientia|ewtn|beacon pub|harperone|"
                  r"zondervan|intervarsity|\bivp\b|wipf|t ?& ?t clark|orbis|new city|alba house|magnificat|hillenbrand|basilica|"
                  r"en route|sheed|herder|steubenville|lighthouse|liguori|twenty-third|pflaum|life ?teen|christian|plough|regnery", re.I)


def plain(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s or "") if not unicodedata.combining(c)).lower()


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", plain(s)).strip("-")


def norm_title(t):
    t = plain(re.split(r"[:;(\[/]| - ", t or "")[0]).replace("&", " and ")
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    return re.sub(r"^(the|a|an) ", "", re.sub(r"\s+", " ", t).strip())


def nice_title(t):
    t = re.sub(r"\s+", " ", re.sub(r"\s*/.*$|\s*\((spanish|large|revised|second|2nd|new|\d{4} ed)[^)]*\)\s*$", "", t or "", flags=re.I)).strip(" .:")
    out = []
    for n, w in enumerate(t.split(" ")):
        first = n == 0 or out[-1].endswith(":")
        out.append(w if (w.lower() in SMALL and not first) else (w[:1].upper() + w[1:]))
    return " ".join(out)


def get(url, name):
    f = CACHE / (slug(name)[:120] + ".json")
    if f.exists():
        return json.loads(f.read_text())
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=45) as r:
                d = json.load(r)
            f.write_text(json.dumps(d))
            time.sleep(0.75)
            return d
        except Exception as e:  # noqa: BLE001
            time.sleep(4 + attempt * 6)
            err = e
    print("  FAILED", name, repr(err)[:90], flush=True)
    return {"docs": []}


def search(params, name):
    return get("https://openlibrary.org/search.json?" + urllib.parse.urlencode(params), name).get("docs", [])


def rows(name):
    for line in (D / name).read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            yield [c.strip() for c in line.split("|")]


def last(name):
    return plain(re.sub(r"\b(jr|sr|ii|iii)\.?$", "", name.strip(), flags=re.I).split()[-1])


def english(doc):
    langs = doc.get("language")
    t = doc.get("title") or ""
    if set(re.findall(r"[a-z]+", plain(t))) & STRONG_FOREIGN:
        return False
    if langs:
        return "eng" in langs
    if plain(t) != t.lower():
        return False
    return not (set(re.findall(r"[a-z]+", t.lower())) & (FOREIGN - {"a", "o", "e", "en", "de", "la", "da", "do", "un"}))


def score(doc, tier, pick):
    # how widely a book is logged counts, but only so far: a Catholic site should not open on the most famous novels in English
    y = doc.get("first_publish_year") or 0
    s = min(3 * math.log1p(doc.get("readinglog_count") or 0), 10) + min(2 * math.log1p(doc.get("edition_count") or 0), 4)
    s += 4 if doc.get("cover_i") else 0
    s += 5 if tier == "now" else 0
    s += (2 if y >= 2015 else 0) + (1 if y >= 2021 else 0)
    s += 5 if pick else 0
    s -= 6 if tier == "fan" else 0
    return round(s, 1)


def religious(doc):
    return bool(REL.search(" ".join(doc.get("subject") or []) + " " + (doc.get("title") or "")) or PUBS.search(" ".join(doc.get("publisher") or [])))


def shown_as(display, name, doc):
    # a book written with someone else says so
    names = doc.get("author_name") or []
    others = [a for a in names if last(a) != last(name) and last(name) not in plain(a)]
    if len(names) == 2 and len(others) == 1 and not CORPORATE.search(others[0]):
        return f"{display} and {others[0]}"
    return display


def record(doc, display, shelf, tier, pick):
    return {"i": doc["key"].split("/")[-1], "t": nice_title(doc.get("title")), "a": display, "k": slug(display), "y": doc.get("first_publish_year") or 0,
            "c": doc.get("cover_i") or 0, "s": shelf, "n": 1 if tier == "now" else 0, "r": "f" if tier == "fan" else "",
            "p": round(score(doc, tier, pick) - (3 if shelf in ("FI", "KD") else 0), 1)}


def main():
    lib, seen_work, seen_title, report = [], {}, set(), {"authors": {}, "missed_authors": [], "missed_picks": []}
    blocked = {(norm_title(t), slug(a)) for t, a in rows("book_block.tsv")}
    weak = []

    def add(rec, override=False):
        key = (norm_title(rec["t"]), rec["k"])
        # the same title under the same first author is the same book, even where one record names a co-author
        same = [old for old in lib if old["i"] == rec["i"] or (norm_title(old["t"]) == key[0] and (old["k"].startswith(rec["k"]) or rec["k"].startswith(old["k"])))]
        if same or rec["i"] in seen_work or key in seen_title:
            if override:
                for old in same:
                    old.update({"t": rec["t"], "s": rec["s"], "a": rec["a"], "k": rec["k"], "r": rec["r"], "n": rec["n"],
                                "p": max(old["p"], rec["p"]), "c": old["c"] or rec["c"]})
            return False
        seen_work[rec["i"]] = 1
        seen_title.add(key)
        lib.append(rec)
        return True

    # 1. whole authors
    done_keys = {}
    for display, name, hint, shelf, tier, cap in rows("book_authors.tsv"):
        docs = search({"author": name, "title": hint, "fields": "author_key,author_name,title", "limit": 5}, f"resolve-{name}-{hint}")
        key = None
        for d in docs:
            for an, ak in zip(d.get("author_name") or [], d.get("author_key") or []):
                if last(an) == last(name) or last(name) in plain(an):
                    key = ak
                    break
            if key:
                break
        if not key:
            # no match on the known title: take the record that carries this exact name on the most books
            tally = {}
            for d in search({"author": name, "fields": "author_key,author_name", "limit": 40}, f"byname-{name}"):
                for an, ak in zip(d.get("author_name") or [], d.get("author_key") or []):
                    if plain(an).replace(".", "") == plain(name).replace(".", ""):
                        tally[ak] = tally.get(ak, 0) + 1
            key = max(tally, key=tally.get) if tally else None
        if not key:
            report["missed_authors"].append(display)
            print("  no author record:", display, flush=True)
            continue
        if key in done_keys:
            print("  same record as", done_keys[key], "->", display, flush=True)
            continue
        done_keys[key] = display
        works = search({"q": f"author_key:{key}", "fields": WORK_FIELDS, "limit": 300}, f"works2-{key}")
        good, titles = [], set()
        for d in works:
            t = d.get("title") or ""
            if not t or JUNK.search(t) or not english(d) or len(d.get("author_name") or []) > 3 or len(t) > 110:
                continue
            if shelf != "FI" and not religious(d):
                continue
            if any(nt_b and norm_title(t).startswith(nt_b) for nt_b, who in blocked if who == slug(display)):
                continue
            if shelf != "FI" and not PUBS.search(" ".join(d.get("publisher") or [])) and not re.search(
                    r"cathol|christ|relig|theolog|bibl|pray|jesus|church|saint|spiritual", " ".join(d.get("subject") or []), re.I):
                weak.append(f"{display}: {t}")
            nt = norm_title(t)
            if not nt:
                continue
            d["_s"] = score(d, tier, False)
            good.append(d)
        good.sort(key=lambda d: -d["_s"])
        kept = 0
        for rank, d in enumerate(good):
            nt = norm_title(d["title"])
            if nt in titles:
                continue
            thin = not d.get("cover_i") and not d.get("readinglog_count") and (d.get("edition_count") or 0) <= 1
            if thin and kept >= 8:
                continue
            titles.add(nt)
            if add(record(d, shown_as(display, name, d), shelf, tier, False)):
                kept += 1
            if kept >= int(cap):
                break
        report["authors"][display] = [len(works), kept]
        print(f"{display}: {len(works)} works, kept {kept}", flush=True)

    # 2. single titles
    for title, name, display, shelf, tier in rows("book_picks.tsv"):
        docs = search({"title": title, "author": name, "fields": FIELDS, "limit": 8}, f"pick-{title}-{name}")
        want = norm_title(title)
        cands = [d for d in docs if norm_title(d.get("title")) == want] or [d for d in docs if want in norm_title(d.get("title")) or norm_title(d.get("title")) in want]
        cands = [d for d in cands if d.get("title")]
        if not cands:
            short = re.split(r"[:(]", title)[0].strip()
            docs = search({"q": f'title:"{short}" {last(name)}', "fields": FIELDS, "limit": 8}, f"pick2-{title}-{name}")
            cands = [d for d in docs if d.get("title") and norm_title(d["title"]) == norm_title(short)
                     and any(last(name) in plain(a) for a in d.get("author_name") or [])]
        if not cands:
            bare = re.sub(r"^(the|a|an) ", "", re.split(r"[:(]", title)[0].strip(), flags=re.I)
            docs = search({"q": f"title:({bare}) AND author:({last(name)})", "fields": FIELDS, "limit": 8}, f"pick3-{title}-{name}")
            cands = [d for d in docs if d.get("title") and norm_title(d["title"]) == norm_title(bare)]
        if not cands:
            report["missed_picks"].append(f"{title} | {display}")
            rec = {"i": "k-" + slug(title + " " + display)[:60], "t": title, "a": display, "k": slug(display), "y": 0, "c": 0, "s": shelf,
                   "n": 1 if tier == "now" else 0, "r": "f" if tier == "fan" else "", "p": 9.0 + (3 if tier == "now" else 0)}
            add(rec, override=True)
            continue
        best = max(cands, key=lambda d: (bool(d.get("cover_i")), d.get("edition_count") or 0))
        rec = record(best, display, shelf, tier, True)
        rec["t"] = title
        add(rec, override=True)

    lib.sort(key=lambda r: -r["p"])
    (D / "library.json").write_text(json.dumps(lib, ensure_ascii=False, separators=(",", ":")))
    report["total"] = len(lib)
    report["with_cover"] = sum(1 for r in lib if r["c"])
    Path("/tmp/books_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))
    Path("/tmp/books_weak.txt").write_text("\n".join(weak))
    print(f"DONE {len(lib)} books, {report['with_cover']} with covers, {len(report['missed_authors'])} authors missed, {len(report['missed_picks'])} picks missed", flush=True)


if __name__ == "__main__":
    sys.exit(main())
