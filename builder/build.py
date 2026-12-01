#!/usr/bin/env python3
"""Koinonia site builder.

Reads the catalog (data/catalog.tsv), the taxonomy, the world layer
(data/world.json, from Wikidata) and the live feeds, then renders static
pages into the repository root. Runs locally (python3 builder/build.py) and
on a schedule in GitHub Actions. A feed that fails keeps its last good copy
from builder/cache.
"""
import concurrent.futures as cf
import datetime as dt
import html
import hashlib
import json
import os
import re
import shutil
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from email.utils import format_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import feedparser
from jinja2 import Environment, FileSystemLoader, select_autoescape

ROOT = Path(__file__).resolve().parent.parent
B = ROOT / "builder"
CACHE = B / "cache"
CACHE.mkdir(exist_ok=True)
TZ = ZoneInfo("America/New_York")
UA = "Mozilla/5.0 (compatible; KoinoniaBot/1.0; +https://liquid1188.github.io/koinonia/)"
SITE_URL = os.environ.get("SITE_URL", "https://liquid1188.github.io/koinonia")
OFFLINE = "--offline" in sys.argv  # rebuild pages from cache only

SRC = json.loads((B / "data/sources.json").read_text())
CHANNELS = json.loads((B / "data/channels.json").read_text())
TAXONOMY = json.loads((B / "data/taxonomy.json").read_text())
WORLD = json.loads((B / "data/world.json").read_text())
IMAGES = json.loads((B / "data/images.json").read_text())
BOOKS = json.loads((B / "data/books.json").read_text())
# the library: built by builder/books.py from the vetted author and title lists
LIBRARY = json.loads((B / "data/library.json").read_text()) if (B / "data/library.json").exists() else []
SHELF_NAMES = {"SC": "Scripture", "AP": "Apologetics and belief", "PR": "Prayer and the spiritual life", "TH": "Theology and ideas",
               "LF": "Love, family and life", "HI": "Church and history", "LV": "Saints and lives", "FI": "Fiction and poetry",
               "KD": "Children and teens"}
CURATED_SHELF = {"Start here": "AP", "Scripture and belief": "SC", "Prayer and the inner life": "PR", "Love, family and work": "LF",
                 "Lives": "LV", "Fiction": "FI", "Big ideas": "TH"}
PODS = json.loads((B / "data/podcasts.json").read_text())
# the apps Catholics use: App Store id, name, kind, website, what it is
APPS = [l.split("|") for l in (B / "data/apps.tsv").read_text().splitlines() if l.strip() and not l.startswith("#")]
DAYS = {k: v for k, v in json.loads((B / "data/days.json").read_text()).items() if not k.startswith("_")}
PLACES = json.loads((B / "data/places.json").read_text())
KINDS = [("cathedrals", "Cathedrals", "church"), ("basilicas", "Basilicas", "church"), ("shrines", "National shrines", "pray"), ("churches", "Churches", "church"),
         ("universities", "Universities and colleges", "learn"), ("seminaries", "Seminaries", "learn"), ("schools", "Schools", "learn")]
# one hue per room: the colour says where you are
HUES = {"apps": 232, "read": 255, "watch": 25, "listen": 300, "pray": 160, "learn": 80, "life": 350, "gather": 200, "serve": 50, "shop": 130, "church": 275, "near": 225, "guide": 185}
CHANNEL_SHOW = {"Bishop Robert Barron": "The Word on Fire Show", "Ascension Presents": "The Fr. Mike Schmitz Catholic Podcast", "Jimmy Akin": "The Jimmy Akin Podcast",
                "Real Life Catholic": "Chris Stefanick Catholic Show", "St. Paul Center": "The Road to Emmaus", "Augustine Institute": "Catholic Bible Study", "EWTN": "Called to Communion"}
COLLECTIONS = [("New to the faith", "A guide to becoming Catholic, and where to ask your questions.", "learn/becoming-catholic/", "guide"),
               ("Getting married", "Preparation, natural family planning and help for couples.", "life/#marriage", "life"),
               ("Raising a family", "Parenting, schools, and faith for children.", "life/#parenting", "learn"),
               ("Find your people", "Young adult groups, campus ministry and movements.", "gather/", "gather"),
               ("Books worth your time", "Popular authors, fiction and the long shelf.", "read/books/", "read"),
               ("Give well", "Charities, missions and places to volunteer.", "serve/", "serve")]
# the hero's light for each liturgical colour: a deep base (also the phone's browser bar), two glows and a warm spark. White days are bright.
THEMES = {
    "violet": {"base": "#1D0F40", "g1": "#7B3FE4", "g2": "#D0389C", "g3": "#F5B25C"},
    "green": {"base": "#08291F", "g1": "#17A673", "g2": "#6FBF2A", "g3": "#F2D45C"},
    "red": {"base": "#3A0A10", "g1": "#E0312B", "g2": "#C41E6A", "g3": "#FFA63D"},
    "rose": {"base": "#4A1136", "g1": "#F0609E", "g2": "#B03FD0", "g3": "#FFC48A"},
    "black": {"base": "#0E0E14", "g1": "#4B3F72", "g2": "#2C3A5C", "g3": "#B7A27A"},
    "white": {"base": "#FBF0D2", "g1": "#F6C552", "g2": "#FFA873", "g3": "#FFFFFF", "light": True},
}
SEASON_WEEKS = {"Advent": 4, "Christmas": 3, "Lent": 6, "Easter": 7, "Ordinary Time": 34}
MYSTERIES = {
    "Joyful": ["The Annunciation", "The Visitation", "The Nativity", "The Presentation in the Temple", "The Finding in the Temple"],
    "Sorrowful": ["The Agony in the Garden", "The Scourging at the Pillar", "The Crowning with Thorns", "The Carrying of the Cross", "The Crucifixion"],
    "Glorious": ["The Resurrection", "The Ascension", "The Descent of the Holy Spirit", "The Assumption", "The Coronation of Mary"],
    "Luminous": ["The Baptism of the Lord", "The Wedding at Cana", "The Proclamation of the Kingdom", "The Transfiguration", "The Institution of the Eucharist"],
}
# the home page features the newest day of a daily show, so the top card is steady and never a one-off guest episode
DAILY_SHOWS = ("The Bible in a Year", "The Catechism in a Year")
# a writer or outlet with no cover gets a steady colour of its own, drawn from the room colours
SOURCE_HUES = (255, 275, 300, 330, 350, 15, 35, 160, 185, 200, 225)
PEOPLE = B / "assets/people"  # a square portrait named <slug>.jpg shows on that creator's card
FEED_GROUPS = ("substacks", "news", "journals", "podcasts", "videos")
# country names that read wrongly without "the"
ARTICLE = {"Philippines", "United States", "United Kingdom", "Netherlands", "Bahamas", "Gambia", "Central African Republic",
           "Dominican Republic", "Comoros", "Cook Islands", "Seychelles", "Solomon Islands"}
EXTRA_NAMES = {"VA": "Vatican City", "KR": "South Korea", "AT": "Austria", "UA": "Ukraine", "PT": "Portugal"}


# ---------------------------------------------------------------- helpers
def get_json(url, timeout=20, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def clean(text, n=220):
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s*The post .{3,200}? (appeared|first appeared) (first )?on .{2,80}$", "", text)  # feed boilerplate
    if len(text) > n:
        text = text[:n].rsplit(" ", 1)[0].rstrip(",.;:") + "…"
    return text


def when(entry):
    for k in ("published_parsed", "updated_parsed"):
        t = entry.get(k)
        if t:
            return dt.datetime.fromtimestamp(time.mktime(t), dt.timezone.utc)
    return None


def fmt_dur(d):
    d = str(d or "").strip()
    if d.isdigit():
        n = int(d)
        h, m, sec = n // 3600, n % 3600 // 60, n % 60
        return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"
    return d


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def monogram(name):
    """The letter on a listing's tile: its first letter, past any leading article or title."""
    n = re.sub(r"^(The|A|An|St\.?|Saint|Fr\.?|Bishop|Dr\.?)\s+", "", name.strip(), flags=re.I)
    m = re.search(r"[^\W_]", n or name)
    return m.group(0).upper() if m else "+"


# Episodes and videos that name someone on the editor's private skip list are left out.
# The list is kept as salted hashes, so no names sit in this repo. To add one, hash the
# lower-case words of the name the same way and add the first 24 hex characters here.
SKIP_SALT = "koinonia-skip-v1:"
SKIP = {"181febe96006950d3b5b5510", "275e9fdc951525be21ba0662", "5407abc9b72bacaaf0c19ff7", "bf8c9454c76d455cbdc5fd2a"}


def skipped(*texts):
    words = re.findall(r"[a-z0-9]+", " ".join(t or "" for t in texts).lower())[:1500]
    for n in (1, 2, 3):
        for i in range(len(words) - n + 1):
            if hashlib.sha256((SKIP_SALT + " ".join(words[i:i + n])).encode()).hexdigest()[:24] in SKIP:
                return True
    return False


def hue_of(name):
    return SOURCE_HUES[int(hashlib.md5(name.encode()).hexdigest()[:6], 16) % len(SOURCE_HUES)]


def rosary_for(today):
    wd, season = today.get("weekday", ""), today.get("season", "")
    if wd == "Sunday" and season in ("Advent", "Christmas"):
        name, when_ = "Joyful", f"Sundays in {season}"
    elif wd == "Sunday" and season == "Lent":
        name, when_ = "Sorrowful", "Sundays in Lent"
    else:
        name = {"Monday": "Joyful", "Saturday": "Joyful", "Tuesday": "Sorrowful", "Friday": "Sorrowful", "Wednesday": "Glorious",
                "Sunday": "Glorious", "Thursday": "Luminous"}.get(wd, "Joyful")
        when_ = f"{wd}s" if wd else "this day"
    return {"name": name, "when": when_, "mysteries": MYSTERIES[name]}


def portrait(name):
    f = PEOPLE / f"{slugify(name)}.jpg"
    return f"assets/people/{f.name}" if f.exists() else ""


def ytid(link):
    m = re.search(r"[?&]v=([\w-]{6,})", link or "")
    return m.group(1) if m else ""


def cached(name, fn):
    """Run fn(); on failure or empty result fall back to the cached copy."""
    path = CACHE / f"{name}.json"
    if not OFFLINE:
        try:
            data = fn()
            if data:
                path.write_text(json.dumps(data, ensure_ascii=False, default=str))
                return data, True
        except Exception as e:  # noqa: BLE001
            print(f"  ! {name}: {e}", file=sys.stderr)
    if path.exists():
        return json.loads(path.read_text()), False
    return [], False


# ---------------------------------------------------------------- catalog
def load_catalog():
    """Return (entries, held names). An entry is listed or it is not; held lines start with '!'."""
    entries, held = [], []
    for line in (B / "data/catalog.tsv").read_text().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        p = line.split("|")
        if len(p) != 6:
            print(f"  ! skipping malformed catalog line: {line[:60]}", file=sys.stderr)
            continue
        if p[0].startswith("!"):
            held.append(p[2])
            continue
        entries.append({"section": p[0], "cat": p[1], "name": p[2], "url": p[3],
                        "cc": [c.strip().upper() for c in p[4].split(",") if c.strip()], "desc": p[5]})
    return entries, held


def the(name):
    return f"the {name}" if name in ARTICLE else name


def country_name(cc):
    c = WORLD["countries"].get(cc)
    return c["name"] if c else EXTRA_NAMES.get(cc, cc)


def build_sections(entries, feeds):
    """Sort every entry into its section and category, adding the feed sources and channels."""
    names = {e["name"].lower() for e in entries}
    auto = []
    for s in SRC["substacks"]:
        if not s.get("hold") and s["name"].lower() not in names:
            auto.append({"section": "read", "cat": "substacks", "name": s["name"], "url": s["site"], "cc": [], "desc": s["note"] + "."})
    sites = {}
    for i in feeds["podcasts"]:
        sites.setdefault(i["source"], i.get("site") or i["link"])
    for p in SRC["podcasts"]:
        if not p.get("hold") and p["name"].lower() not in names and p["name"] in sites:
            auto.append({"section": "listen", "cat": "podcasts", "name": p["name"], "url": sites[p["name"]], "cc": [],
                         "desc": f"{p['kind']}, with {p['host']}."})
    for p in PODS:
        if p["name"].lower() not in names and p["name"] not in sites:
            auto.append({"section": "listen", "cat": "podcasts", "name": p["name"], "url": p["url"], "cc": [], "desc": f"{p['theme']}. By {p['by']}.",
                         "art": p["art"], "theme": p["theme"]})
    for c in CHANNELS:
        auto.append({"section": "watch", "cat": "channels", "name": c["name"], "url": f"https://www.youtube.com/channel/{c['id']}",
                     "cc": c.get("cc", []), "desc": c["desc"]})
    covers = {}
    for i in feeds["podcasts"]:
        covers.setdefault(i["source"], i.get("art") or "")
    allent = auto + entries
    for e in allent:
        e["places"] = ", ".join(country_name(c) for c in e["cc"])
        e["m"] = monogram(e["name"])
        e["img"] = (e.get("art") or covers.get(e["name"], "")) if e["cat"] == "podcasts" else ""
    # a channel that also has a show takes that show's cover
    allcov = {**{p["name"]: p["art"] for p in PODS}, **{k: v for k, v in covers.items() if v}}
    def show_cover(name):
        key = CHANNEL_SHOW.get(name, name)
        return allcov.get(key) or next((v for k, v in allcov.items() if k.lower().startswith(key.lower()) or key.lower() in k.lower()), "")
    for e in allent:
        if e["cat"] == "channels":
            e["img"] = show_cover(e["name"])
            e["person"] = not e["img"]
        e["person"] = e["cat"] in ("channels", "substacks")
        e["photo"] = portrait(e["name"]) if e["person"] else ""
    sections = []
    for t in TAXONOMY:
        cats = []
        for cid, label in t["cats"]:
            es = [e for e in allent if e["section"] == t["id"] and e["cat"] == cid]
            # catalog order is kept, with the feed-backed sources first
            cats.append({"id": cid, "label": label, "entries": es})
        sections.append({**t, "cats": cats, "count": sum(len(c["entries"]) for c in cats), "hue": HUES[t["id"]]})
    known = {(t["id"], c[0]) for t in TAXONOMY for c in t["cats"]}
    for e in allent:
        if (e["section"], e["cat"]) not in known:
            print(f"  ! no such category for {e['name']}: {e['section']}/{e['cat']}", file=sys.stderr)
    return sections, allent


def build_countries(allent):
    out = {}
    for cc, c in WORLD["countries"].items():
        local = [e for e in allent if cc in e["cc"]]
        groups = []
        for t in TAXONOMY:
            es = [e for e in local if e["section"] == t["id"]]
            if es:
                groups.append({"label": t["label"], "id": t["id"], "entries": es})
        out[cc] = {**c, "cc": cc, "slug": cc.lower(), "groups": groups, "listed": len(local), "the": the(c["name"]),
                   "photo": IMAGES["countries"].get(cc),
                   "places": [{"id": k, "label": lab, "items": PLACES.get(k, {}).get(cc, [])} for k, lab, _ in KINDS if PLACES.get(k, {}).get(cc)]}
    for c in out.values():
        c["total"] = len(c["dioceses"]) + c["listed"] + sum(len(g["items"]) for g in c["places"])
    return dict(sorted(out.items(), key=lambda kv: kv[1]["name"]))


# ---------------------------------------------------------------- feeds
def read_feed(src, group, limit=8):
    def run():
        d = feedparser.parse(src["feed"], agent=UA)
        items = []
        for e in d.entries[:limit]:
            t = when(e)
            if not e.get("title"):
                continue
            if group in ("podcasts", "videos") and skipped(e.title, e.get("summary", ""), e.get("description", ""),
                                                          " ".join(c.get("value", "") for c in e.get("content", []) or [])):
                continue
            item = {
                "title": clean(e.title, 160),
                "link": e.get("link") or src.get("site"),
                "date": t.isoformat() if t else None,
                "summary": clean(e.get("summary", ""), 240),
                "source": src["name"],
                "group": group,
                "author": clean(e.get("author", ""), 60),
                "site": d.feed.get("link", ""),
            }
            if group == "podcasts":
                audio = next((l["href"] for l in e.get("links", [])
                              if l.get("rel") == "enclosure" and "audio" in l.get("type", "audio")), None)
                if not audio:
                    continue
                item["audio"] = audio
                item["duration"] = fmt_dur(e.get("itunes_duration", ""))
                item["art"] = (e.get("image") or {}).get("href") or (d.feed.get("image") or {}).get("href")
                item["host"] = src.get("host")
                item["kind"] = src.get("kind")
            if group == "videos":
                # short-form clips are left out: Koinonia is not a reels platform
                if "/shorts/" in item["link"] or "#short" in item["title"].lower():
                    continue
                item["summary"] = ""
                item["views"] = int((e.get("media_statistics") or {}).get("views") or 0)
                item["vid"] = e.get("yt_videoid") or ytid(item["link"])
            items.append(item)
        return items
    items, fresh = cached(f"feed-{group}-{slugify(src['name'])}", run)
    return src["name"], items, fresh


def fetch_feeds():
    jobs = [(s, g, 12 if g == "podcasts" else 8) for g in FEED_GROUPS[:4] for s in SRC[g] if not s.get("hold")]
    jobs += [({"name": c["name"], "feed": f"https://www.youtube.com/feeds/videos.xml?channel_id={c['id']}"}, "videos", 15)
             for c in CHANNELS]
    out, status = {g: [] for g in FEED_GROUPS}, []
    with cf.ThreadPoolExecutor(16) as ex:
        for (s, g, lim), (name, items, fresh) in zip(jobs, ex.map(lambda j: read_feed(*j), jobs)):
            out[g].extend(items)
            status.append({"name": name, "group": g, "count": len(items), "fresh": fresh})
    for g in ("podcasts", "videos"):
        out[g] = [i for i in out[g] if not skipped(i.get("title"), i.get("summary"))]
    for g in out:
        out[g].sort(key=lambda i: i.get("date") or "", reverse=True)
    return out, status


def fetch_saint():
    d = feedparser.parse("https://www.franciscanmedia.org/saint-of-the-day/feed/", agent=UA)
    if not d.entries:
        return {}
    e = d.entries[0]
    t = when(e)
    return {"name": clean(e.title, 80), "link": e.link, "date": t.isoformat() if t else "", "source": "Franciscan Media"}


# ---------------------------------------------------------------- the day on the home page
def plain(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s or "") if not unicodedata.combining(c)).lower()


O_ANTIPHONS = {17: "O Wisdom", 18: "O Lord of Israel", 19: "O Root of Jesse", 20: "O Key of David", 21: "O Rising Sun",
               22: "O King of the Nations", 23: "O Emmanuel"}
SEASON_LINES = {
    "Advent": "Advent begins by looking ahead to Christ's coming in glory at the end of time.",
    "Christmas": "The Church keeps Christmas as a season, until the Baptism of the Lord.",
    "Lent": "Forty days of prayer, fasting and almsgiving on the way to Easter.",
    "Easter": "The fifty days of Easter are kept as one long feast, until Pentecost.",
    "Ordinary Time": "In Ordinary Time the weeks are counted in order and follow the Lord's public ministry.",
}


def line_for(title):
    t = plain(title)
    return next((DAYS[k] for k in sorted(DAYS, key=len, reverse=True) if k in t), "")


def day_line(day):
    """One plain line about the day: the feast or saint if we have a line for it, else the season."""
    d = dt.date.fromisoformat(day["date"]) if day.get("date") else None
    if day.get("rank") != "ferial":
        line = line_for(day.get("title", ""))
        if line:
            return line
    for also in day.get("also") or []:
        line = line_for(also)
        if line:
            name = re.sub(r"^saints? ", "", re.sub(r",.*$", "", also), flags=re.I)
            return f"Also today, St. {name}. {line}" if not also.lower().startswith(("our lady", "the ")) else line
    if d and day.get("season") == "Advent" and d.month == 12 and d.day in O_ANTIPHONS:
        return f"Tonight's antiphon at Evening Prayer calls on Christ as {O_ANTIPHONS[d.day]}. It is one of the seven O Antiphons."
    if d and d.month == 12 and d.day == 24:
        return "The last day of Advent. Tonight the Church keeps the vigil of Christmas."
    if day.get("weekday") == "Sunday":
        return "Sunday is the Lord's Day, the day of the Resurrection."
    return SEASON_LINES.get(day.get("season"), "")


def easter(y):
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    j, k = c // 4, c % 4
    m = (a + 11 * h) // 319
    r = (2 * e + 2 * j - k - h + m + 32) % 7
    month = (h - m + r + 90) // 25
    return dt.date(y, month, (h - m + r + month + 19) % 32)


def season_touch(day):
    """A small mark of the season in the hero: the Advent wreath, or a count of days."""
    if not day.get("date"):
        return None
    d, season = dt.date.fromisoformat(day["date"]), day.get("season")
    if season == "Advent":
        return {"kind": "advent", "lit": max(1, min(4, day.get("week") or 1)), "until": f"{d.year}-12-25", "n": (dt.date(d.year, 12, 25) - d).days,
                "one": "day to Christmas", "many": "days to Christmas"}
    if season == "Lent":
        e = easter(d.year)
        note = "A day of fasting and abstinence" if (e - d).days in (46, 2) else "A day of abstinence from meat" if d.weekday() == 4 else ""
        return {"kind": "count", "until": e.isoformat(), "n": (e - d).days, "one": "day to Easter", "many": "days to Easter", "note": note}
    if season == "Easter":
        n = (d - easter(d.year)).days + 1
        return {"kind": "day", "text": f"Day {n} of the fifty days of Easter"} if 1 <= n <= 50 else None
    if season == "Christmas":
        n = (d - dt.date(d.year if d.month == 12 else d.year - 1, 12, 25)).days + 1
        return {"kind": "day", "text": f"The {word_ordinal(n).lower()} day of Christmas"} if 1 <= n <= 12 else None
    return None


SEASON_BOOKS = {"Advent": r"\badvent\b|o come,? emmanuel|^on the incarnation", "Christmas": r"\bchristmas\b|^on the incarnation|infancy narratives",
                "Lent": r"\blent(en)?\b|way of the cross|stations of the cross|\bfasting\b", "Easter": r"\beaster\b|\bresurrection\b"}
SAINT_AUTHORS = {"teresa of jesus": "teresa of avila", "therese of the child jesus": "therese of lisieux", "pius of pietrelcina": "pio of pietrelcina",
                 "john mary vianney": "john vianney", "teresa benedicta of the cross": "edith stein", "alphonsus mary liguori": "alphonsus liguori",
                 "louis mary de montfort": "louis de montfort", "faustina kowalska": "faustina kowalska", "augustine": "augustine"}


def book_of_day(lib, day):
    """One book for the day: by or about the day's saint when the library has one, else a book for the season, else one from the hand lists."""
    d = dt.date.fromisoformat(day["date"]) if day.get("date") else dt.date.today()
    covered = [r for r in lib if r["c"] and r["s"] != "KD"]
    for title in ([day.get("title", "")] if day.get("rank") != "ferial" else []) + list(day.get("also") or []):
        m = re.match(r"saints? ([^,]+)", plain(title))
        if not m:
            continue
        name = m.group(1).strip()
        if len(name) < 6 or name in ("joseph", "thomas", "andrew", "martha", "monica", "justin", "dominic"):
            continue
        name = SAINT_AUTHORS.get(name, name)
        # the author must be the saint, not someone named after him
        by = [r for r in covered if re.match(r"(st\. |pope |blessed |venerable )?" + re.escape(name) + r"( of [a-z ]+)?$", plain(r["a"]))]
        about = [r for r in covered if re.search(r"\b(saint|st\.?) " + re.escape(name) + r"\b", plain(r["t"]))]
        if by or about:
            pick = (by or about)[0]
            shown = re.sub(r",.*$", "", title)
            shown = re.sub(r"^Saints? ", lambda x: "Sts. " if x.group(0).lower().startswith("saints") else "St. ", shown)
            return {**pick, "why": f"{'By' if by else 'On'} {shown}, whose day this is"}
    season = day.get("season")
    if season in SEASON_BOOKS:
        pool = [r for r in covered if re.search(SEASON_BOOKS[season], plain(r["t"])) and r["p"] >= 3.5 and not r["r"]][:24]
        if len(pool) >= 6:
            return {**pool[d.toordinal() % len(pool)], "why": f"A book for {season}"}
    pool = [r for r in covered if r["p"] >= 15 and not r["r"] and r["s"] != "FI"][:120]
    if not pool:
        return None
    pick = pool[d.toordinal() % len(pool)]
    return {**pick, "why": f"From the shelf {SHELF_NAMES.get(pick['s'], 'of books')}" if pick.get("s") else "From the library"}


# ---------------------------------------------------------------- liturgy
COLOURS = {
    "violet": ("Violet", "#5B2A86", "#F3EEF8"),
    "green": ("Green", "#2E6B3F", "#EEF5F0"),
    "white": ("White", "#7D5F14", "#FAF6EC"),
    "red": ("Red", "#A3231F", "#FBEFEE"),
    "rose": ("Rose", "#B4577F", "#FBF0F5"),
    "black": ("Black", "#2A2A2A", "#F2F2F2"),
}
SEASONS = {"advent": "Advent", "christmas": "Christmas", "lent": "Lent", "easter": "Easter",
           "ordinary": "Ordinary Time"}
WORDS = ("First Second Third Fourth Fifth Sixth Seventh Eighth Ninth Tenth Eleventh Twelfth Thirteenth "
         "Fourteenth Fifteenth Sixteenth Seventeenth Eighteenth Nineteenth Twentieth").split()


def word_ordinal(n):
    n = int(n)
    if n <= 20:
        return WORDS[n - 1]
    tens = {2: "Twenty", 3: "Thirty"}[n // 10]
    return tens if n % 10 == 0 else f"{tens}-{WORDS[n % 10 - 1]}"


def nice_title(t):
    # "Tuesday, 1st week of Advent" -> "Tuesday of the First Week of Advent"
    m = re.match(r"^(\w+day), (\d+)(?:st|nd|rd|th) week (?:of|in) (.+)$", t)
    if m:
        return f"{m.group(1)} of the {word_ordinal(m.group(2))} Week of {m.group(3)}"
    t = re.sub(r"^(\d+)(?:st|nd|rd|th)\b", lambda m: word_ordinal(m.group(1)), t)
    return t[0].upper() + t[1:] if t else t


def also_title(t):
    t = re.sub(r"^The Memorial of (.+) on Saturday$", r"the Saturday memorial of \1", nice_title(t))
    return re.sub(r"^The ", "the ", t)


def day_info(d):
    data = get_json(f"http://calapi.inadiutorium.cz/api/v0/en/calendars/default/{d:%Y/%m/%d}")
    cels = data.get("celebrations") or [{}]
    main = cels[0]
    colour = main.get("colour", "green")
    title = nice_title(main.get("title") or "")
    if re.match(r"(Third Sunday of Advent|Fourth Sunday of Lent)$", title):
        colour = "rose"  # Gaudete and Laetare Sundays
    if not title:
        title = f"{d:%A} in {SEASONS.get(data.get('season'), 'the season')}"
    name, hex_, tint = COLOURS.get(colour, COLOURS["green"])
    return {
        "date": d.isoformat(),
        "weekday": f"{d:%A}",
        "pretty": f"{d:%A, %B} {d.day}, {d:%Y}",
        "short": f"{d:%a} {d.day}",
        "title": title,
        "rank": main.get("rank", ""),
        "colour": colour, "colour_name": name, "hex": hex_, "tint": tint,
        "season": SEASONS.get(data.get("season"), ""),
        "week": data.get("season_week"),
        "also": [also_title(c["title"]) for c in cels[1:] if c.get("title")],
        "readings": f"https://bible.usccb.org/bible/readings/{d:%m%d%y}.cfm",
    }


def fetch_liturgy():
    today = dt.datetime.now(TZ).date()
    days = [today + dt.timedelta(days=i) for i in range(7)]
    with cf.ThreadPoolExecutor(7) as ex:
        return list(ex.map(day_info, days))


# ---------------------------------------------------------------- forum
def fetch_apps():
    """How many people have rated each listed app on the App Store, with its icon and store page. One public request."""
    d = get_json("https://itunes.apple.com/lookup?country=us&id=" + ",".join(a[0] for a in APPS), timeout=30)
    return {str(r["trackId"]): {"n": r.get("userRatingCount") or 0, "stars": round(r.get("averageUserRating") or 0, 1),
                                "icon": (r.get("artworkUrl100") or "").replace("100x100bb", "200x200bb"),
                                "store": (r.get("trackViewUrl") or "").split("?")[0]} for r in d.get("results", [])}


def fetch_chart():
    """Apple Podcasts' Christianity chart for the United States, as it stands now: show id to place and name."""
    d = get_json("https://itunes.apple.com/us/rss/toppodcasts/limit=200/genre=1439/json", timeout=30)
    return {e["id"]["attributes"]["im:id"]: {"rank": n, "name": e["im:name"]["label"]} for n, e in enumerate(d["feed"]["entry"], 1)}


def show_key(name):
    """A show's name without its host or subtitle, for matching one list against another."""
    n = re.sub(r"\(.*?\)|\s[-|:]\s.*$", "", name.lower().replace("’", "'"))
    return re.sub(r"[^a-z0-9]+", " ", n).strip()


def count(n):
    """A big number the short way: 386K, 1.2M."""
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 10_000:
        return f"{round(n / 1000)}K"
    if n >= 1000:
        return f"{n / 1000:.1f}K".replace(".0K", "K")
    return str(n)


def fetch_discussions():
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        raise RuntimeError("no GITHUB_TOKEN, keeping cached threads")
    q = """query{repository(owner:"liquid1188",name:"koinonia"){
      discussions(first:20,orderBy:{field:UPDATED_AT,direction:DESC}){nodes{
        title url updatedAt bodyText author{login} category{name} comments{totalCount}}}}}"""
    req = urllib.request.Request("https://api.github.com/graphql", data=json.dumps({"query": q}).encode(),
                                 headers={"Authorization": f"bearer {token}", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        nodes = json.load(r)["data"]["repository"]["discussions"]["nodes"]
    return {"threads": [{
        "title": n["title"], "url": n["url"], "updated": n["updatedAt"], "category": n["category"]["name"],
        "author": (n.get("author") or {}).get("login", "someone"), "replies": n["comments"]["totalCount"],
        "excerpt": clean(n["bodyText"], 180)} for n in nodes], "checked": True}


# ---------------------------------------------------------------- render
def ago(iso, now):
    if not iso:
        return ""
    t = dt.datetime.fromisoformat(iso)
    s = (now - t).total_seconds()
    if s < 3600:
        return f"{max(1, int(s // 60))} min ago"
    if s < 86400:
        h = int(s // 3600)
        return f"{h} hour{'s' if h > 1 else ''} ago"
    d = int(s // 86400)
    if d < 7:
        return f"{d} day{'s' if d > 1 else ''} ago"
    return t.astimezone(TZ).strftime("%b %-d")


def views(n):
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M views"
    if n >= 1000:
        return f"{round(n / 1000)}K views"
    return f"{n} views"


def spread(items, n):
    """One item per source first, so a prolific feed cannot crowd a list."""
    seen, first, rest = set(), [], []
    for i in items:
        (rest if i["source"] in seen else first).append(i)
        seen.add(i["source"])
    return (first + rest)[:n]


def build():
    t0 = time.time()
    now = dt.datetime.now(dt.timezone.utc)
    today_iso = dt.datetime.now(TZ).date().isoformat()

    print("Liturgy…")
    liturgy, _ = cached("liturgy", fetch_liturgy)
    liturgy = [d for d in liturgy if d["date"] >= today_iso]  # a stale cache never shows a past day as today
    saint, _ = cached("saint", fetch_saint)
    # the feed republishes each saint on his day with the original year, so match on month and day
    local = dt.datetime.now(TZ)
    stamp = dt.datetime.fromisoformat(saint["date"]).astimezone(TZ) if saint and saint.get("date") else None
    if not stamp or (stamp.month, stamp.day) != (local.month, local.day):
        saint = {}

    print("Feeds…")
    feeds, status = fetch_feeds()
    forum, _ = cached("discussions", fetch_discussions)
    if not isinstance(forum, dict):
        forum = {"threads": []}

    print("Catalog…")
    entries, held = load_catalog()
    sections, allent = build_sections(entries, feeds)
    countries = build_countries(allent)
    by_id = {s["id"]: s for s in sections}

    episodes = feeds["podcasts"]
    latest_by_show = {}
    for e in episodes:
        latest_by_show.setdefault(e["source"], e)
    shows = []
    for p in SRC["podcasts"]:
        eps = [e for e in episodes if e["source"] == p["name"]][:6]
        if eps:
            shows.append({**p, "episodes": eps, "art": eps[0].get("art")})

    week_ago = (now - dt.timedelta(days=7)).isoformat()
    recent_videos = [v for v in feeds["videos"] if (v.get("date") or "") >= week_ago]
    most_watched = sorted(recent_videos, key=lambda v: v["views"], reverse=True)[:10]

    print("What is popular…")
    # Video: views for each hour since it went up. A video less than a day old is counted as a full day, so a new upload has to earn its place.
    def heat(v):
        return v["views"] / max(24.0, (now - dt.datetime.fromisoformat(v["date"])).total_seconds() / 3600)
    trending = spread(sorted((v for v in recent_videos if v.get("views")), key=heat, reverse=True), 5)
    # Shows: where each one stands on Apple Podcasts' Christianity chart right now
    chart, _ = cached("chart", fetch_chart)
    chart = chart if isinstance(chart, dict) else {}
    chart_by_name = {show_key(v["name"]): v["rank"] for v in chart.values()}
    def rank_of(name, url=""):
        m = re.search(r"/id(\d+)", url or "")
        if m and m.group(1) in chart:
            return chart[m.group(1)]["rank"]
        return chart_by_name.get(show_key(name), 0)
    pod_url, pod_art = {p["name"]: p["url"] for p in PODS}, {p["name"]: p["art"] for p in PODS}
    pods = by_id["listen"]["cats"][0]["entries"]
    for e in pods:
        e["rank"] = rank_of(e["name"], e["url"]) or rank_of(e["name"], pod_url.get(e["name"], ""))
        e["img"] = e.get("img") or pod_art.get(e["name"], "")  # a show kept by hand in the catalog still gets its cover
    # a show can be listed twice, once from its feed and once from the hand list. Keep the one that can be played here.
    ranked = {}
    for e in sorted((e for e in pods if e["rank"] and e.get("img")), key=lambda e: e["name"] not in latest_by_show):
        ranked.setdefault(e["rank"], e)
    top_shows = [ranked[r] for r in sorted(ranked)][:14]
    # Apps: how many people have rated each one on the App Store
    stats, _ = cached("apps", fetch_apps)
    stats = stats if isinstance(stats, dict) else {}
    apps = []
    for aid, name, kind, site, text in APPS:
        st = stats.get(aid)
        if st and st.get("icon"):
            apps.append({"id": aid, "name": name, "kind": kind, "site": site or st["store"], "text": text, "n": st["n"], "count": count(st["n"]),
                         "stars": st["stars"], "icon": st["icon"], "store": st["store"],
                         "play": "https://play.google.com/store/search?c=apps&q=" + urllib.parse.quote(name + " Catholic")})
    apps.sort(key=lambda a: -a["n"])

    today = liturgy[0] if liturgy else {
        "title": "Koinonia", "pretty": dt.datetime.now(TZ).strftime("%A, %B %-d, %Y"), "weekday": dt.datetime.now(TZ).strftime("%A"),
        "hex": COLOURS["green"][1], "tint": COLOURS["green"][2], "colour_name": "Green", "colour": "green",
        "season": "", "also": [], "readings": "https://bible.usccb.org/"}
    if os.environ.get("KOINONIA_COLOUR") in THEMES:  # for checking each season's look by hand
        today = {**today, "colour": os.environ["KOINONIA_COLOUR"], "colour_name": COLOURS[os.environ["KOINONIA_COLOUR"]][0]}
    theme = THEMES.get(today.get("colour"), THEMES["green"])
    weeks = SEASON_WEEKS.get(today.get("season"), 0)
    wk = today.get("week") or 0
    progress = {"n": wk, "of": weeks, "label": f"Week {wk} of {today['season']}"} if weeks and 1 <= wk <= weeks else None
    for g in ("substacks", "journals", "news"):
        for i in feeds[g]:
            i["m"], i["hue"] = monogram(i["source"]), hue_of(i["source"])
    writing = sorted(feeds["substacks"] + feeds["journals"], key=lambda i: i.get("date") or "", reverse=True)
    season_key = {"Advent": "advent", "Christmas": "christmas", "Lent": "lent", "Easter": "easter"}.get(today.get("season"), "ordinary")
    chan_img = {e["name"]: e["img"] for e in allent if e["cat"] == "channels"}
    for v in feeds["videos"]:
        v.setdefault("vid", ytid(v["link"]))
        v["m"] = monogram(v["source"])
        v["cover"] = chan_img.get(v["source"], "")
        v["hue"] = hue_of(v["source"])
    for e in episodes:
        e["m"] = monogram(e["source"])
    total = len(allent)
    dioceses = sum(len(c["dioceses"]) for c in countries.values())
    kinds = [{"id": k, "label": lab, "room": room, "n": sum(len(v) for v in PLACES.get(k, {}).values()), "countries": len(PLACES.get(k, {}))}
             for k, lab, room in KINDS if PLACES.get(k)]
    n_places = sum(k["n"] for k in kinds)
    # every book, the hand-kept shelves and the library together, has one id and one page on Koinonia
    lib, have = [dict(r) for r in LIBRARY], {r["i"] for r in LIBRARY}
    for b in BOOKS:
        m = re.search(r"/works/(OL\d+W)", b.get("url", ""))
        b["id"] = m.group(1) if m else "k-" + slugify(b["title"] + " " + b["author"])[:60]
        if b["id"] not in have:
            c = re.search(r"/b/id/(\d+)-", b.get("cover", ""))
            have.add(b["id"])
            lib.append({"i": b["id"], "t": b["title"], "a": b["author"], "k": slugify(b["author"]), "y": 0, "c": int(c.group(1)) if c else 0,
                        "s": CURATED_SHELF.get(b["shelf"], ""), "n": 0, "r": "", "p": 14.0})
    lib.sort(key=lambda r: -r["p"])
    lib_now = [r for r in lib if r["n"] and r["c"] and r["s"] not in ("FI", "KD")][:18]
    lib_fiction = [r for r in lib if r["c"] and r["s"] == "FI" and not r["r"]][:18]
    shelves = {}
    for b in BOOKS:
        shelves.setdefault(b["shelf"], []).append(b)
    themes = {}
    for e in by_id["listen"]["cats"][0]["entries"]:
        themes.setdefault(e.get("theme") or "Featured shows", []).append(e)
    themes = dict(sorted(themes.items(), key=lambda kv: kv[0] != "Featured shows"))

    ctx = dict(
        day_line=day_line(today), touch=season_touch(today), bod=book_of_day(lib, today),
        trending=trending, top_shows=top_shows, apps=apps, chart_size=len(chart), count=count, latest=latest_by_show,
        today=today, week=liturgy[1:7], saint=saint, theme=theme, themes_all=THEMES, progress=progress, rosary=rosary_for(today),
        top_ep=next((latest_by_show[n] for n in DAILY_SHOWS if latest_by_show.get(n, {}).get("art")), None) or next((e for e in latest_by_show.values() if e.get("art")), None), sections=sections, by_id=by_id, countries=countries,
        substacks=[s for s in SRC["substacks"] if not s.get("hold")], news=feeds["news"],
        substack_items=feeds["substacks"], journal_items=feeds["journals"],
        front_writing=spread(feeds["substacks"], 6), front_news=spread(feeds["news"], 8),
        front_episodes=list(latest_by_show.values())[:5], shows=shows, forum=forum,
        videos=spread(feeds["videos"], 24), most_watched=most_watched, watch_front=spread(most_watched, 6), channels=CHANNELS,
        status=status, now=now, total=total, dioceses=dioceses, n_countries=len(countries),
        world_fetched=WORLD.get("fetched", ""), art=IMAGES["art"], books=BOOKS, shelves=shelves, lib=lib, lib_now=lib_now,
        lib_fiction=lib_fiction, lib_first=lib[:48], shelf_names=SHELF_NAMES, lib_authors=len({r["k"].split("-and-")[0] for r in lib}), themes=themes, kinds=kinds, n_places=n_places,
        everything=total + dioceses + n_places + len(lib), hues=HUES, collections=COLLECTIONS, new_eps=list(latest_by_show.values())[:14],
        photos=sorted(((c["name"], c["photo"]) for c in countries.values() if c["photo"]), key=lambda x: x[0]),
        updated=now.astimezone(TZ).strftime("%-I:%M %p ET, %B %-d"), year=now.year,
        site_url=SITE_URL, ago=lambda iso: ago(iso, now), views=views, num=lambda n: f"{n:,}",
        sources_count=sum(1 for g in FEED_GROUPS[:3] for s in SRC[g] if not s.get("hold")),
    )

    env = Environment(loader=FileSystemLoader(B / "templates"), autoescape=select_autoescape(["html"]),
                      trim_blocks=True, lstrip_blocks=True)
    env.filters["hue"] = hue_of

    def render(out, tpl, page, title, **extra):
        depth = out.count("/")
        p = ROOT / out
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(env.get_template(tpl).render(**ctx, page=page, title=title, base="../" * depth, **extra))

    render("index.html", "home.html", "", "Today")
    custom = {"read": "read.html", "watch": "watch.html", "listen": "listen.html", "pray": "pray.html", "gather": "gather.html"}
    for s in sections:
        render(f"{s['id']}/index.html", custom.get(s["id"], "section.html"), s["id"], s["label"], sec=s)
    render("ask/index.html", "ask.html", "learn", "Ask")
    render("apps/index.html", "apps.html", "apps", "Apps")
    render("learn/becoming-catholic/index.html", "guide-becoming.html", "learn", "Becoming Catholic",
           becoming=next(c for c in by_id["learn"]["cats"] if c["id"] == "becoming"))
    render("directory/index.html", "directory.html", "directory", "Everything")
    render("about/index.html", "about.html", "about", "About")
    render("near/index.html", "near.html", "near", "Near you")
    render("credits/index.html", "credits.html", "about", "Picture credits")
    render("read/books/index.html", "books.html", "read", "Books")
    render("read/books/book/index.html", "book.html", "read", "Book")
    render("browse/index.html", "browse.html", "browse", "Browse everything")
    render("saved/index.html", "saved.html", "saved", "Saved")
    for c in countries.values():
        for g in c["places"]:
            render(f"near/{c['slug']}/{g['id']}/index.html", "places.html", "near", f"{g['label']} in {c['the']}", c=c, g=g)
    for cc, c in countries.items():
        render(f"near/{c['slug']}/index.html", "country.html", "near", f"The Church in {c['the']}", c=c)

    # the not-found page can be served from any depth, so its links are absolute
    (ROOT / "404.html").write_text(env.get_template("404.html").render(**ctx, page="404", title="Page not found", base=SITE_URL + "/"))
    paths = [""] + [f"{s['id']}/" for s in sections] + ["learn/becoming-catholic/", "read/books/", "browse/", "ask/", "apps/", "directory/", "near/", "about/", "credits/"] \
        + [f"near/{c['slug']}/" for c in countries.values()]
    (ROOT / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                                      + "".join(f"<url><loc>{SITE_URL}/{x}</loc></url>" for x in paths) + "</urlset>")

    # combined RSS of the newest writing
    esc = lambda s: html.escape(s or "", quote=True)
    rss_items = "".join(
        f"<item><title>{esc(i['source'] + ': ' + i['title'])}</title><link>{esc(i['link'])}</link>"
        f"<guid>{esc(i['link'])}</guid><description>{esc(i['summary'])}</description>"
        + (f"<pubDate>{format_datetime(dt.datetime.fromisoformat(i['date']))}</pubDate>" if i.get("date") else "")
        + "</item>" for i in writing[:50])
    (ROOT / "read/feed.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>Koinonia: Read</title>'
        f"<link>{SITE_URL}/read/</link><description>New writing from Catholic Substacks and journals</description>"
        f"{rss_items}</channel></rss>")
    (ROOT / ".nojekyll").write_text("")

    shutil.copytree(B / "assets", ROOT / "assets", dirs_exist_ok=True)
    (ROOT / "assets/countries.json").write_text(json.dumps(
        {cc: {"n": c["name"], "t": c["the"], "d": len(c["dioceses"]), "e": c["listed"],
              **({"p": c["photo"]["src"], "pn": c["photo"]["name"]} if c["photo"] else {})} for cc, c in countries.items()},
        ensure_ascii=False, separators=(",", ":")))
    (ROOT / "assets/search.json").write_text(json.dumps(
        [[f"The Church in {c['the']}", f"{len(c['dioceses'])} dioceses, the bishops' conference and Catholic life.", f"near/{c['slug']}/", "Near you", c["name"]]
         for c in countries.values()]
        + [[e["name"], e["desc"], e["url"], by_id[e["section"]]["label"], e["places"]] for e in allent]
        + [[b["title"], f"By {b['author']}.", f"read/books/book/?id={b['id']}", "Books", ""] for b in BOOKS], ensure_ascii=False, separators=(",", ":")))
    # the library, for the books browser and for search: id, title, author, author slug, year, cover, shelf, flags, rank
    (ROOT / "assets/books.json").write_text(json.dumps(
        {"shelves": SHELF_NAMES, "books": [[r["i"], r["t"], r["a"], r["k"], r["y"], r["c"], r["s"], (1 if r["n"] else 0) + (2 if r["r"] else 0), r["p"]] for r in lib]},
        ensure_ascii=False, separators=(",", ":")))
    curated = {b["id"] for b in BOOKS}
    (ROOT / "assets/search-books.json").write_text(json.dumps(
        [[r["t"], r["a"], r["i"]] for r in lib if r["i"] not in curated], ensure_ascii=False, separators=(",", ":")))
    # the long tail of places loads only when someone searches
    (ROOT / "assets/search-places.json").write_text(json.dumps(
        [[n, lab, u, c["name"]] for c in countries.values() for k, lab, _ in KINDS for n, u in PLACES.get(k, {}).get(c["cc"], [])]
        + [[d["name"], "Dioceses", d["url"] or f"near/{c['slug']}/#dioceses", c["name"]] for c in countries.values() for d in c["dioceses"]],
        ensure_ascii=False, separators=(",", ":")))
    (ROOT / "manifest.webmanifest").write_text(json.dumps({
        "name": "Koinonia", "short_name": "Koinonia", "description": "Everything Catholic, in one place.", "start_url": "./", "scope": "./",
        "display": "standalone", "background_color": "#FFFFFF", "theme_color": "#3340E0",
        "icons": [{"src": "assets/icon-192.png", "sizes": "192x192", "type": "image/png"},
                  {"src": "assets/icon-512.png", "sizes": "512x512", "type": "image/png"}]}, indent=1))
    (ROOT / "status.json").write_text(json.dumps({"built": now.isoformat(), "entries": total, "sources": status}, indent=1))
    ok = sum(1 for s in status if s["count"])
    print(f"Everything: {total + dioceses + n_places:,} ({total} curated, {dioceses} dioceses, {n_places} places)")
    print(f"Built {len(sections) + 10 + len(countries)} pages: {total} catalog entries, {len(countries)} countries, "
          f"{dioceses} dioceses, {ok}/{len(status)} feeds with items, in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    build()
