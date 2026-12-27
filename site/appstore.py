"""App Store links, version facts and the rating line for unbubble.my.

store(page) gives every page its own campaign token, so App Store Connect > App Analytics >
Campaigns can say which page an install came from. The address names no country: Apple sends
each visitor to their own storefront.
"""
import datetime, json, os, pathlib, re, urllib.request

APP_NUMBER = "6829522001"
APP_URL = f"https://apps.apple.com/app/unbubble-export-text-messages/id{APP_NUMBER}"
PROVIDER = "129228956"  # the public "pt" token Apple puts in this account's campaign links
SOURCE = "https://github.com/justlayme/unbubble"
WINDOWS = "https://github.com/justlayme/unbubble/releases/latest"

# What the App Store serves today. Change these with a release.
VERSION, VERSION_DATE, MIN_IOS = "1.3.2", "2026-12-24", "26"
# What GitHub Releases serves today: Windows only, no Mac build.
WINDOWS_VERSION, WINDOWS_DATE = "1.3.0", "2026-12-27"

# Custom product pages whose screenshots match the guide the visitor came from.
PRODUCT_PAGES = {
    "text-messages-for-court": "4d667bef-2589-4604-87cd-7d3662abef6e",
    "print-text-messages-from-iphone": "fb52b53a-3d10-4b01-a5ec-15fb5bb64108",
    "export-imessage-without-computer": "15cf4993-887d-41bc-ba9e-a089cd591e90",
}
# Apple cuts a campaign token at 40 characters.
SHORT = {"": "home", "best-free-way-to-export-iphone-texts-to-pdf": "best-free-way"}


def store(page):
    token = SHORT.get(page, page)
    assert re.fullmatch(r"[A-Za-z0-9-]{1,40}", token), token
    product_page = f"&ppid={PRODUCT_PAGES[page]}" if page in PRODUCT_PAGES else ""
    return f"{APP_URL}?pt={PROVIDER}&ct={token}&mt=8{product_page}"


def day(iso):
    return datetime.date.fromisoformat(iso).strftime("%B %-d, %Y")


# The rating is read from the public US product page, at most once a day, and kept in
# store-rating.json with the day it was read. A read that fails or looks wrong keeps the last
# good figure and its date; one older than MAX_AGE days is not shown at all. It is a line of
# text only: Google does not allow review markup for ratings collected on another site.
RATING_FILE = pathlib.Path(__file__).resolve().parent / "store-rating.json"
MAX_AGE = 45


def _read_rating():
    request = urllib.request.Request(f"https://apps.apple.com/us/app/unbubble-export-text-messages/id{APP_NUMBER}",
                                     headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Safari/605.1.15"})
    with urllib.request.urlopen(request, timeout=15) as response:
        page = response.read().decode("utf-8", "replace")
    found = re.search(r'"ratingAverage":([\d.]+),"totalNumberOfRatings":(\d+),"context":"productPage"', page)
    return float(found[1]), int(found[2])


def rating():
    """{"average", "count", "read"}, or None when there is nothing recent enough to show."""
    today = datetime.date.today()
    try:
        kept = json.loads(RATING_FILE.read_text())
    except (OSError, ValueError):
        kept = None
    if not os.environ.get("UNBUBBLE_OFFLINE") and (not kept or kept["read"] != today.isoformat()):
        try:
            average, count = _read_rating()
            if 1 <= average <= 5 and count > (kept["count"] // 2 if kept else 0):
                kept = {"average": average, "count": count, "read": today.isoformat()}
                RATING_FILE.write_text(json.dumps(kept) + "\n")
        except Exception as error:
            print("rating not read, keeping the last one:", error)
    if not kept or (today - datetime.date.fromisoformat(kept["read"])).days > MAX_AGE:
        return None
    return kept


def rating_line():
    """Marked, so a new count never counts as new content (content_dates.py)."""
    kept = rating()
    if not kept:
        return "<!--rating--><!--/rating-->"
    return (f'<!--rating--><span class="rating">Rated {kept["average"]:.1f} out of 5 from {kept["count"]:,} ratings on the US App Store, '
            f'read <time datetime="{kept["read"]}">{day(kept["read"])}</time></span><!--/rating-->')
