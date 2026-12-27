"""The day each page's own words last changed, kept in content-dates.json.

The visible "Updated" date, dateModified in the JSON-LD and lastmod in the sitemap all come from
here, so they always agree. A page's date moves only when its title, description or text changes.
Parts shared by many pages (navigation, link lists, the film, the rating) are marked
<!--shared--> or sit outside the hashed text, so a template edit moves no dates.
"""
import datetime, hashlib, html, json, pathlib, re

FILE = pathlib.Path(__file__).resolve().parent / "content-dates.json"
_kept = json.loads(FILE.read_text()) if FILE.exists() else {}
_seen = {}


def _words(body):
    for mark in ("shared", "rating", "date"):
        body = re.sub(rf"<!--{mark}-->.*?<!--/{mark}-->", " ", body, flags=re.S)
    body = re.sub(r"<!-- film -->.*?<!-- /film -->|<(script|style)\b.*?</\1>", " ", body, flags=re.S)
    images = " ".join(re.findall(r'<img[^>]*\balt="([^"]*)"', body))
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", body) + " " + images).split())


def date_for(slug, *text):
    """The page's date: today if its words differ from the last build's, else the day kept."""
    digest = hashlib.sha256("\n".join(map(_words, text)).encode()).hexdigest()[:16]
    old = _kept.get(slug)
    date = old["date"] if old and old["words"] == digest else datetime.date.today().isoformat()
    _seen[slug] = {"date": date, "words": digest}
    return date


def published(slug):
    """The date of a page built in this run."""
    return _seen[slug]["date"]


def save():
    FILE.write_text(json.dumps(dict(sorted(_seen.items())), indent=1) + "\n")
