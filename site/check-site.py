#!/usr/bin/env python3
"""Checks every built page in site/public. Run after build-guides.py, before a deploy.
Fails on: a sitemap URL with no page, a missing or mismatched canonical, a title over 60 or
description over 160 characters, not exactly one h1, missing Open Graph tags, JSON-LD that does
not parse or lacks its required fields, FAQ markup whose question is not on the page, and any
internal link or #anchor that goes nowhere. Also on: two pages sharing a title, description or h1;
a page whose visible date, dateModified and sitemap date differ; an App Store link for Unbubble without
its campaign token or with a country in it; no install banner; an image without alt text or size; and
rating markup, which Google does not allow for ratings collected on another site."""
import html, json, pathlib, re, sys

OUT = pathlib.Path(__file__).resolve().parent / "public"
SITE = "https://unbubble.my"
REQUIRED = {"HowTo": ["name", "step"], "FAQPage": ["mainEntity"], "BreadcrumbList": ["itemListElement"],
            "ItemList": ["itemListElement"], "Article": ["headline", "author", "publisher", "datePublished"],
            "CollectionPage": ["name", "url"], "Offer": ["price", "priceCurrency"], "Question": ["name", "acceptedAnswer"],
            "WebApplication": ["name", "offers", "applicationCategory"], "Organization": ["name"]}
# Lect lives in a private repository; without it linked in, its pages are not here to check.
LECT = {"AI", "AI/app", "make-ai-write-like-you", "chatgpt-writing-style-prompt", "humanize-ai-writing"}
REDIRECTS = {l.split()[0] for l in (OUT / "_redirects").read_text().splitlines() if l.strip()}
problems = []

def file_for(path):
    path = path.strip("/")
    for c in ([OUT / "index.html"] if not path else [OUT / path, OUT / f"{path}.html", OUT / path / "index.html"]):
        if c.is_file():
            return c

def nodes(o):
    if isinstance(o, dict):
        yield o
        for v in o.values(): yield from nodes(v)
    elif isinstance(o, list):
        for v in o: yield from nodes(v)

def one(pat, s):
    m = re.search(pat, s, re.S)
    return html.unescape(m[1]) if m else ""

lastmod = dict(re.findall(rf"<loc>{re.escape(SITE)}/([^<]*)</loc><lastmod>([^<]+)</lastmod>", (OUT / "sitemap.xml").read_text()))
slugs = list(lastmod)
pages = {}
for slug in slugs:
    f = file_for(slug)
    if f: pages[slug] = f.read_text()
    elif slug not in LECT: problems.append(f"/{slug}: in the sitemap, no page")

links = 0
for slug, s in pages.items():
    bad = lambda m: problems.append(f"/{slug}: {m}")
    title, desc = one(r"<title>(.*?)</title>", s), one(r'<meta name="description" content="(.*?)"', s)
    if not 0 < len(title) <= 60: bad(f"title is {len(title)} characters")
    if not 0 < len(desc) <= 160: bad(f"description is {len(desc)} characters")
    if one(r'<link rel="canonical" href="(.*?)"', s) != f"{SITE}/{slug}": bad("canonical is not its own URL")
    if len(re.findall(r"<h1[ >]", s)) != 1: bad("needs exactly one h1")
    for tag in ("title", "description", "url", "image", "type"):
        if f'property="og:{tag}"' not in s: bad(f"no og:{tag}")
    for src in re.findall(r'(?:src|srcset|data-tall)="(/[^"]+)"', s):
        if not file_for(src) and slug not in LECT: bad(f"missing file {src}")
    text = html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"<script.*?</script>", "", s, flags=re.S)))
    types = set()
    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', s, re.S):
        try: data = json.loads(block)
        except ValueError as e: bad(f"JSON-LD does not parse: {e}"); continue
        for n in nodes(data):
            t = n.get("@type"); types.add(t)
            for k in REQUIRED.get(t, []):
                if not n.get(k): bad(f"{t} has no {k}")
            if t == "Question" and n["name"] not in text: bad(f"FAQ markup not on the page: {n['name']}")
    if slug and slug not in LECT and "BreadcrumbList" not in types: bad("no BreadcrumbList")
    if (slug == "film") != ("VideoObject" in types): bad("VideoObject belongs on /film and only there")
    if types & {"AggregateRating", "Review"}: bad("rating markup")
    for i in re.findall(r"<img [^>]*>", s):
        if not re.search(r'\balt="', i) or not re.search(r'\bwidth="\d+" height="\d+"', i): bad(f"image without alt or size: {i[:90]}")
    if slug not in LECT:
        if 'name="apple-itunes-app" content="app-id=6829522001"' not in s: bad("no install banner")
        for u in re.findall(r'href="(https://apps\.apple\.com/[^"]*id6829522001[^"]*)"', s):
            u = html.unescape(u)
            if not re.fullmatch(r"https://apps\.apple\.com/app/unbubble-export-text-messages/id6829522001\?pt=\d+&ct=[A-Za-z0-9-]{1,40}&mt=8(&ppid=[0-9a-f-]{36})?", u): bad(f"App Store link without its token: {u}")
        if slug:
            shown = re.search(r'Updated (?:<!--date-->)?<time datetime="([^"]+)"', s)
            if not shown or shown[1] != lastmod[slug]: bad(f"visible date {shown and shown[1]}, sitemap {lastmod[slug]}")
        for m in set(re.findall(r'"dateModified": "([^"]+)"', s)):
            if m != lastmod[slug]: bad(f"dateModified {m}, sitemap {lastmod[slug]}")
    if slug in ("", "messages") and "MobileApplication" not in types: bad("no MobileApplication")
    for href in re.findall(r'<a [^>]*?href="([^"]+)"', s):
        href = html.unescape(href)
        if href.startswith(SITE): href = href[len(SITE):] or "/"
        if not href.startswith(("/", "#")) or href in REDIRECTS: continue
        links += 1
        path, _, frag = href.partition("#")
        path = path.split("?")[0]
        target = s if not path else (lambda f: f and (f.read_text() if f.suffix == ".html" else ""))(file_for(path))
        if target is None:
            if path.strip("/") not in LECT: bad(f"broken link {href}")
        elif frag and f'id="{frag}"' not in target: bad(f"no #{frag} for {href}")

for what, pat in (("title", r"<title>(.*?)</title>"), ("description", r'<meta name="description" content="(.*?)"'), ("h1", r"<h1[^>]*>(.*?)</h1>")):
    seen = {}
    for slug, s in pages.items():
        text = re.sub(r"<[^>]+>", "", one(pat, s)).strip().lower()
        if text in seen: problems.append(f"/{slug}: same {what} as /{seen[text]}")
        seen[text] = slug

for p in problems: print("FAIL", p)
print(f"{len(pages)} pages, {links} internal links, {len(problems)} problems")
sys.exit(bool(problems))
