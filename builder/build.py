#!/usr/bin/env python3
"""Koinonia site builder.

Fetches the liturgical calendar, Catholic Substacks, news, journals, podcasts
and forum threads, then renders static pages into the repository root.
Runs locally (python3 builder/build.py) and on a schedule in GitHub Actions.
Any source that fails keeps its last good copy from builder/cache.
"""
import concurrent.futures as cf
import datetime as dt
import html
import json
import os
import re
import shutil
import sys
import time
import urllib.request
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
DIRECTORY = json.loads((B / "data/directory.json").read_text())


# ---------------------------------------------------------------- helpers
def get_json(url, timeout=20, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def clean(text, n=220):
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > n:
        text = text[:n].rsplit(" ", 1)[0].rstrip(",.;:") + "…"
    return text


def when(entry):
    for k in ("published_parsed", "updated_parsed"):
        t = entry.get(k)
        if t:
            return dt.datetime.fromtimestamp(time.mktime(t), dt.timezone.utc)
    return None


def first_image(entry):
    for m in entry.get("media_thumbnail", []) + entry.get("media_content", []):
        u = m.get("url", "")
        if u and not u.endswith((".mp3", ".m4a")):
            return u
    for l in entry.get("links", []):
        if l.get("type", "").startswith("image/"):
            return l.get("href")
    body = (entry.get("content") or [{}])[0].get("value", "") or entry.get("summary", "")
    m = re.search(r'<img[^>]+src="([^"]+)"', body)
    return m.group(1) if m else None


def fmt_dur(d):
    d = str(d or "").strip()
    if d.isdigit():
        n = int(d)
        h, m, sec = n // 3600, n % 3600 // 60, n % 60
        return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"
    return d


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


# ---------------------------------------------------------------- feeds
def read_feed(src, group, limit=8):
    def run():
        d = feedparser.parse(src["feed"], agent=UA)
        items = []
        for e in d.entries[:limit]:
            t = when(e)
            if not e.get("title"):
                continue
            item = {
                "title": clean(e.title, 160),
                "link": e.get("link") or src.get("site"),
                "date": t.isoformat() if t else None,
                "summary": clean(e.get("summary", ""), 240),
                "source": src["name"],
                "group": group,
                "author": clean(e.get("author", ""), 60),
                "image": first_image(e),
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
            items.append(item)
        return items
    slug = re.sub(r"[^a-z0-9]+", "-", src["name"].lower()).strip("-")
    items, fresh = cached(f"feed-{group}-{slug}", run)
    return src["name"], items, fresh


def fetch_feeds():
    jobs = [(s, g, 12 if g == "podcasts" else 8) for g in ("substacks", "news", "journals", "podcasts") for s in SRC[g]]
    out, status = {g: [] for g in ("substacks", "news", "journals", "podcasts")}, []
    with cf.ThreadPoolExecutor(16) as ex:
        for (s, g, lim), (name, items, fresh) in zip(jobs, ex.map(lambda j: read_feed(*j), jobs)):
            out[g].extend(items)
            status.append({"name": name, "group": g, "count": len(items), "fresh": fresh})
    for g in out:
        out[g].sort(key=lambda i: i.get("date") or "", reverse=True)
    return out, status


# ---------------------------------------------------------------- liturgy
COLOURS = {
    "violet": ("Violet", "#5B2A86", "#F3EEF8"),
    "green": ("Green", "#2E6B3F", "#EEF5F0"),
    "white": ("White", "#9C7A2B", "#FAF6EC"),
    "red": ("Red", "#A3231F", "#FBEFEE"),
    "rose": ("Rose", "#B4577F", "#FBF0F5"),
    "black": ("Black", "#2A2A2A", "#F2F2F2"),
}
SEASONS = {"advent": "Advent", "christmas": "Christmas", "lent": "Lent", "easter": "Easter",
           "ordinary": "Ordinary Time"}
ORD = {"1st": "First", "2nd": "Second", "3rd": "Third", "4th": "Fourth", "5th": "Fifth", "6th": "Sixth", "7th": "Seventh"}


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


def day_info(d):
    data = get_json(f"http://calapi.inadiutorium.cz/api/v0/en/calendars/default/{d:%Y/%m/%d}")
    cels = data.get("celebrations") or [{}]
    main = cels[0]
    # Gaudete and Laetare Sundays may be rose
    colour = main.get("colour", "green")
    title = nice_title(main.get("title") or "")
    if re.match(r"(Third Sunday of Advent|Fourth Sunday of Lent)$", title):
        colour = "rose"
    if not title:
        title = f"{d:%A} of the {ordinal(data.get('season_week'))} week of {SEASONS.get(data.get('season'), '')}"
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
        "also": [re.sub(r"^The ", "the ", re.sub(r"^The Memorial of (.+) on Saturday$", r"the Saturday memorial of \1", nice_title(c["title"]))) for c in cels[1:] if c.get("title")],
        "readings": f"https://bible.usccb.org/bible/readings/{d:%m%d%y}.cfm",
    }


def ordinal(n):
    n = int(n or 0)
    return {1: "first", 2: "second", 3: "third", 4: "fourth"}.get(n, f"{n}th")


def fetch_liturgy():
    today = dt.datetime.now(TZ).date()
    days = [today + dt.timedelta(days=i) for i in range(7)]
    with cf.ThreadPoolExecutor(7) as ex:
        return list(ex.map(day_info, days))


# ---------------------------------------------------------------- forum
def fetch_discussions():
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        raise RuntimeError("no GITHUB_TOKEN, keeping cached threads")
    q = """query{repository(owner:"liquid1188",name:"koinonia"){
      discussionCategories(first:20){nodes{name emoji slug}}
      discussions(first:20,orderBy:{field:UPDATED_AT,direction:DESC}){nodes{
        title url createdAt updatedAt bodyText author{login}
        category{name} comments{totalCount} upvoteCount}}}}"""
    req = urllib.request.Request("https://api.github.com/graphql", data=json.dumps({"query": q}).encode(),
                                 headers={"Authorization": f"bearer {token}", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        repo = json.load(r)["data"]["repository"]
    threads = [{
        "title": n["title"], "url": n["url"], "updated": n["updatedAt"], "category": n["category"]["name"],
        "author": (n.get("author") or {}).get("login", "someone"), "replies": n["comments"]["totalCount"],
        "excerpt": clean(n["bodyText"], 180)} for n in repo["discussions"]["nodes"]]
    return {"threads": threads, "categories": repo["discussionCategories"]["nodes"]} if threads else {"threads": [], "categories": repo["discussionCategories"]["nodes"]}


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


def build():
    t0 = time.time()
    now = dt.datetime.now(dt.timezone.utc)
    print("Fetching liturgy…")
    liturgy, _ = cached("liturgy", fetch_liturgy)
    if liturgy and liturgy[0]["date"] != dt.datetime.now(TZ).date().isoformat():
        # stale cache: drop past days so 'today' is never wrong
        liturgy = [d for d in liturgy if d["date"] >= dt.datetime.now(TZ).date().isoformat()]
    print("Fetching feeds…")
    feeds, status = fetch_feeds()
    print("Fetching discussions…")
    forum, _ = cached("discussions", fetch_discussions)
    if isinstance(forum, list):
        forum = {"threads": [], "categories": []}

    # one item per source first, so a prolific feed can't crowd the front page
    def spread(items, n):
        seen, first, rest = set(), [], []
        for i in items:
            (rest if i["source"] in seen else first).append(i)
            seen.add(i["source"])
        return (first + rest)[:n]

    writing = sorted(feeds["substacks"] + feeds["journals"], key=lambda i: i.get("date") or "", reverse=True)
    episodes = feeds["podcasts"]
    latest_by_show = {}
    for e in episodes:
        latest_by_show.setdefault(e["source"], e)
    shows = []
    for p in SRC["podcasts"]:
        eps = [e for e in episodes if e["source"] == p["name"]][:6]
        if eps:
            shows.append({**p, "episodes": eps, "art": eps[0].get("art")})

    cats = []
    for e in DIRECTORY:
        if e["cat"] not in cats:
            cats.append(e["cat"])
    cat_order = ["Church", "News and commentary", "Journals and theology", "Universities and institutes", "Publishers",
                 "Formation and apologetics", "Prayer and liturgy", "Sacred music and art", "Young adults and community",
                 "Charity and public life", "Dating"]
    cats.sort(key=lambda c: cat_order.index(c) if c in cat_order else 99)

    today = liturgy[0] if liturgy else {"title": "Koinonia", "pretty": dt.datetime.now(TZ).strftime("%A, %B %-d, %Y"),
                                        "hex": COLOURS["green"][1], "tint": COLOURS["green"][2], "colour_name": "Green",
                                        "colour": "green", "season": "", "also": [], "readings": "https://bible.usccb.org/"}
    ctx = dict(
        today=today, week=liturgy[1:7], substacks=SRC["substacks"], news=feeds["news"], writing=writing,
        substack_items=feeds["substacks"], journal_items=feeds["journals"],
        front_writing=spread(feeds["substacks"], 6), front_news=spread(feeds["news"], 8),
        front_episodes=list(latest_by_show.values())[:5], shows=shows, forum=forum,
        directory=DIRECTORY, cats=cats, status=status, now=now,
        updated=now.astimezone(TZ).strftime("%-I:%M %p ET, %B %-d"), year=now.year,
        site_url=SITE_URL, ago=lambda iso: ago(iso, now),
        sources_count=len(SRC["substacks"]) + len(SRC["news"]) + len(SRC["journals"]),
    )

    env = Environment(loader=FileSystemLoader(B / "templates"), autoescape=select_autoescape(["html"]),
                      trim_blocks=True, lstrip_blocks=True)
    pages = {
        "index.html": ("home.html", "", "Today"),
        "read/index.html": ("read.html", "read", "Read"),
        "listen/index.html": ("listen.html", "listen", "Listen"),
        "ask/index.html": ("ask.html", "ask", "Ask"),
        "pray/index.html": ("pray.html", "pray", "Pray"),
        "gather/index.html": ("gather.html", "gather", "Gather"),
        "directory/index.html": ("directory.html", "directory", "Directory"),
        "about/index.html": ("about.html", "about", "About"),
    }
    for out, (tpl, slug, title) in pages.items():
        depth = out.count("/")
        html_out = env.get_template(tpl).render(**ctx, page=slug, title=title, base="../" * depth)
        p = ROOT / out
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(html_out)
    # combined RSS of the newest writing
    from email.utils import format_datetime
    esc = lambda s: html.escape(s or "", quote=True)
    rss_items = "".join(
        f"<item><title>{esc(i['source'] + ': ' + i['title'])}</title><link>{esc(i['link'])}</link>"
        f"<guid>{esc(i['link'])}</guid><description>{esc(i['summary'])}</description>"
        + (f"<pubDate>{format_datetime(dt.datetime.fromisoformat(i['date']))}</pubDate>" if i.get('date') else "")
        + "</item>" for i in writing[:50])
    (ROOT / "read/feed.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>Koinonia: Read</title>'
        f"<link>{SITE_URL}/read/</link><description>New writing from Catholic Substacks and journals</description>"
        f"{rss_items}</channel></rss>")
    (ROOT / ".nojekyll").write_text("")
    # static assets
    shutil.copytree(B / "assets", ROOT / "assets", dirs_exist_ok=True)
    (ROOT / "status.json").write_text(json.dumps({"built": now.isoformat(), "sources": status}, indent=1))
    ok = sum(1 for s in status if s["count"])
    print(f"Built {len(pages)} pages, {ok}/{len(status)} sources with items, in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    build()
