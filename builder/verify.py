#!/usr/bin/env python3
"""Check every link in the catalog. Prints the ones that need a human to look.

    python3 builder/verify.py            # check catalog.tsv
    python3 builder/verify.py --json out # also write full results

A link passes when the site answers 200. Sites that answer 401/403/405/429
are counted as "blocked": they exist but refuse automated visits.
"""
import concurrent.futures as cf
import html
import json
import re
import ssl
import sys
import urllib.error
import urllib.request
from pathlib import Path

B = Path(__file__).resolve().parent
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36",
      "Accept": "text/html,application/xhtml+xml,*/*;q=0.8", "Accept-Language": "en-US,en;q=0.9"}
BLOCKED = {401, 403, 405, 406, 429, 503, 999}


def entries():
    out = []
    for line in (B / "data/catalog.tsv").read_text().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        p = line.split("|")
        if len(p) != 6:
            print("BAD LINE:", line[:80]); continue
        out.append({"hold": p[0].startswith("!"), "section": p[0].lstrip("!"), "cat": p[1], "name": p[2], "url": p[3], "cc": p[4], "desc": p[5]})
    return out


def check(e):
    r = {"name": e["name"], "url": e["url"], "status": None, "final": "", "title": "", "note": ""}
    try:
        req = urllib.request.Request(e["url"], headers=UA)
        with urllib.request.urlopen(req, timeout=25) as resp:
            r["status"] = resp.status
            r["final"] = resp.geturl()
            body = resp.read(200000).decode("utf8", "ignore")
            m = re.search(r"<title[^>]*>(.*?)</title>", body, re.S | re.I)
            r["title"] = html.unescape(re.sub(r"\s+", " ", m.group(1)).strip())[:90] if m else ""
    except urllib.error.HTTPError as x:
        r["status"] = x.code
    except (urllib.error.URLError, ssl.SSLError, TimeoutError, ConnectionError, OSError) as x:
        r["note"] = str(getattr(x, "reason", x))[:70]
    except Exception as x:  # noqa: BLE001
        r["note"] = str(x)[:70]
    return r


def main():
    es = entries()
    with cf.ThreadPoolExecutor(24) as ex:
        res = list(ex.map(check, es))
    ok = [r for r in res if r["status"] == 200]
    blocked = [r for r in res if r["status"] in BLOCKED]
    bad = [r for r in res if r not in ok and r not in blocked]
    print(f"{len(res)} links: {len(ok)} ok, {len(blocked)} blocked to robots, {len(bad)} failing")
    for r in bad:
        print(f"  FAIL {r['status'] or r['note']} | {r['name']} | {r['url']}")
    for r in blocked:
        print(f"  blocked {r['status']} | {r['name']} | {r['url']}")
    if "--json" in sys.argv:
        Path(sys.argv[sys.argv.index("--json") + 1]).write_text(json.dumps(res, indent=1, ensure_ascii=False))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
