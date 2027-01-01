"""HotUKDeals keyword bot: posts matching deals to a Discord webhook.

    python bot.py            check once (what GitHub runs)
    python bot.py --test     post the newest deal, ignoring keywords
    python bot.py --dry-run  print matches, post nothing
    python bot.py --loop     check every 2 minutes until stopped (own PC/server)

Needs only Python 3.9+. Set DISCORD_WEBHOOK_URL to your channel's webhook.
"""

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlencode

HERE = Path(__file__).resolve().parent
KEYWORDS_FILE = HERE / "keywords.txt"
STATE_FILE = HERE / "state" / "posted.json"

# The first feed is every new deal. The second catches popular deals that
# dropped off the first one (it only holds 30) between two checks.
FEEDS = ["https://www.hotukdeals.com/rss/new", "https://www.hotukdeals.com/rss/trending"]
USER_AGENT = "deal-keyword-bot/1.0"
LOOP_SECONDS = 120
REMEMBER = 3000  # how many posted deal ids to keep

PEPPER = "{http://www.pepper.com/rss}"
MEDIA = "{http://search.yahoo.com/mrss/}"


# ---------- keywords ----------

def parse_rule(line):
    """Turn one keywords.txt line into a rule, or None for blanks/comments."""
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    rule = {"text": line, "include": [], "exclude": [], "max": None}
    for minus, phrase, word in re.findall(r'(-?)(?:"([^"]+)"|(\S+))', line):
        term = phrase or word
        limit = re.fullmatch(r"max:£?(\d+(?:\.\d+)?)", term, re.I)
        if limit and not minus:
            rule["max"] = float(limit.group(1))
        else:
            rule["exclude" if minus else "include"].append(term)
    return rule if rule["include"] or rule["max"] is not None else None


def load_rules():
    # KEYWORDS is an optional secret, for keywords you don't want in a public repo.
    text = os.environ.get("KEYWORDS", "")
    if KEYWORDS_FILE.exists():
        text = KEYWORDS_FILE.read_text(encoding="utf-8-sig") + "\n" + text
    return [rule for rule in map(parse_rule, text.splitlines()) if rule]


def has_term(term, title):
    """Whole-word match that also accepts a simple plural."""
    pattern = r"\s+".join(re.escape(part) for part in term.split())
    return re.search(rf"(?<!\w){pattern}(?:s|es)?(?!\w)", title, re.I) is not None


def matches(rule, deal):
    title = deal["title"]
    if not all(has_term(t, title) for t in rule["include"]):
        return False
    if any(has_term(t, title) for t in rule["exclude"]):
        return False
    if rule["max"] is not None:
        return deal["price"] is not None and deal["price"] <= rule["max"]
    return True


# ---------- deals ----------

def parse_feed(xml):
    deals = []
    for item in ET.fromstring(xml).iter("item"):
        link = (item.findtext("guid") or item.findtext("link") or "").split("?")[0]
        deal_id = re.search(r"-(\d+)$", link)
        if not deal_id:
            continue
        merchant = item.find(PEPPER + "merchant")
        merchant = merchant.attrib if merchant is not None else {}
        image = item.find(MEDIA + "content")
        price_text = merchant.get("price", "")
        price = re.search(r"\d+(?:\.\d+)?", price_text.replace(",", ""))
        published = item.findtext("pubDate")
        deals.append({
            "id": deal_id.group(1),
            # The trending feed puts the temperature in front: "112° - Title"
            "title": re.sub(r"^-?\d+°\s*-\s*", "", (item.findtext("title") or "").strip()),
            "link": link,
            "merchant": merchant.get("name", ""),
            "price_text": price_text,
            "price": float(price.group()) if price else None,
            "image": image.get("url") if image is not None else None,
            "time": parsedate_to_datetime(published) if published else datetime.now(timezone.utc),
        })
    return deals


def fetch_deals():
    deals, errors = {}, []
    for url in FEEDS:
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=30) as response:
                for deal in parse_feed(response.read()):
                    deals.setdefault(deal["id"], deal)
        except (OSError, ET.ParseError) as error:
            errors.append(f"{url}: {error}")
    for error in errors:
        print("Feed problem:", error)
    if not deals:
        raise RuntimeError("No deals could be read from HotUKDeals")
    return sorted(deals.values(), key=lambda d: d["time"])


# ---------- search links ----------

NOISE = (r"(?:w/|with (?:code|voucher)|using code|in-?store\b|sold (?:and shipped )?by|dispatched|discount at|"
         r"free (?:c\s?&\s?c|click|delivery|postage|p&p|shipping)|"
         r"\d+[ -]?(?:years?|yrs?) (?:warranty|guarantee))")


def product_name(title):
    """Strip deal chatter so that Amazon and SellerAmp see just the product."""
    name = re.sub(r"[(\[][^)\]]*(?:£|" + NOISE + r")[^)\]]*[)\]]", " ", title, flags=re.I)
    price = re.search(r"\s[-–|(,:]*\s*(?:now |only |from |for )?£\d", name, re.I)
    if price and price.start() > 8:
        name = name[:price.start()]
    first, *rest = re.split(r"\s+[-–|]\s+", name)
    name = " ".join([first] + [p for p in rest if not re.match(NOISE + r"|e\.g", p, re.I)])
    trimmed = re.split(r"\s+" + NOISE, name, flags=re.I)[0]
    name = re.sub(r"\s+", " ", trimmed).strip(" -–|,:+")
    return name[:120].rsplit(" ", 1)[0] if len(name) > 120 else name or title[:120]


def buttons(deal):
    name = product_name(deal["title"])
    sas = {"SasLookup[search_term]": name}
    if deal["price"] is not None:
        sas["sas_cost_price"] = f"{deal['price']:.2f}"
    # eBay needs every word to match, so a shorter search finds far more.
    ebay = " ".join(name.replace(",", " ").split()[:7])
    links = [
        ("SAS", "https://sas.selleramp.com/sas/lookup?" + urlencode(sas)),
        ("Amazon", "https://www.amazon.co.uk/s?" + urlencode({"k": name})),
        ("eBay Sold", "https://www.ebay.co.uk/sch/i.html?"
         + urlencode({"_nkw": ebay, "LH_Sold": 1, "LH_Complete": 1})),
        ("Google", "https://www.google.co.uk/search?" + urlencode({"q": name})),
    ]
    # Discord rejects the whole message if a button link is over 512 characters.
    return [{"type": 2, "style": 5, "label": label, "url": url}
            for label, url in links if len(url) <= 512]


# ---------- Discord ----------

def build_message(deal, keyword):
    embed = {
        "title": deal["title"][:256],
        "url": deal["link"],
        "color": 0xFF5A1F,
        "fields": [
            {"name": "🏪 Merchant", "value": deal["merchant"] or "Not listed", "inline": True},
            {"name": "🔑 Keyword", "value": keyword[:1000], "inline": True},
        ],
        "footer": {"text": "HotUKDeals"},
        "timestamp": deal["time"].isoformat(),
    }
    if deal["price_text"]:
        embed["description"] = f"## {deal['price_text']}"
    if deal["image"]:
        embed["image"] = {"url": deal["image"]}
    return {
        "username": "HUKD Keyword Bot",
        "embeds": [embed],
        "components": [{"type": 1, "components": buttons(deal)}],
        "allowed_mentions": {"parse": []},
    }


def post(webhook, message):
    # with_components=true is what makes Discord show buttons on a plain webhook.
    url = webhook.split("?")[0] + "?with_components=true&wait=true"
    body = json.dumps(message).encode()
    headers = {"Content-Type": "application/json", "User-Agent": USER_AGENT}
    for _ in range(5):
        try:
            request = urllib.request.Request(url, data=body, headers=headers)
            with urllib.request.urlopen(request, timeout=30):
                return
        except urllib.error.HTTPError as error:
            detail = error.read().decode(errors="replace")
            if error.code != 429:
                raise RuntimeError(f"Discord refused the message ({error.code}): {detail[:300]}") from None
            time.sleep(min(float(error.headers.get("Retry-After") or 2), 60) + 0.5)
    raise RuntimeError("Discord kept rate limiting; the rest will be retried next time")


# ---------- running ----------

def load_posted():
    try:
        return json.loads(STATE_FILE.read_text())
    except FileNotFoundError:
        return []


def save_posted(posted):
    STATE_FILE.parent.mkdir(exist_ok=True)
    STATE_FILE.write_text(json.dumps(posted[-REMEMBER:]))


def check(webhook, dry_run=False):
    rules = load_rules()
    if not rules:
        raise RuntimeError("No keywords yet: add some to keywords.txt")
    deals, posted = fetch_deals(), load_posted()
    count, failures = 0, []
    for deal in deals:
        if deal["id"] in posted:
            continue
        hits = [rule["text"] for rule in rules if matches(rule, deal)]
        if not hits:
            continue
        count += 1
        if dry_run:
            print(f"{deal['price_text'] or '-'} | {deal['title']} | keyword: {', '.join(hits)}")
            continue
        try:
            post(webhook, build_message(deal, ", ".join(hits)))
        except (RuntimeError, OSError) as error:
            failures.append(error)  # don't let one bad message block the rest
            if len(failures) == 3:
                break
            continue
        posted.append(deal["id"])
        save_posted(posted)  # after each one, so a crash never causes repeats
    # Counts only: logs of a public repo are public too.
    print(f"{datetime.now():%H:%M:%S} checked {len(deals)} deals, {count} new matches")
    if failures:
        raise RuntimeError(f"{len(failures)} deal(s) not posted, will retry next check. {failures[0]}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    webhook = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    dry_run = "--dry-run" in args
    if not webhook and not dry_run:
        sys.exit("DISCORD_WEBHOOK_URL is not set. See README.md, step 3.")
    if "--test" in args:
        post(webhook, build_message(fetch_deals()[-1], "test message"))
        print("Test message sent")
        return
    while True:
        try:
            check(webhook, dry_run)
        except (RuntimeError, OSError) as error:
            if "--loop" not in args:
                sys.exit(f"Error: {error}")
            print("Error, will try again:", error)
        if "--loop" not in args:
            return
        time.sleep(LOOP_SECONDS)


if __name__ == "__main__":
    main()
