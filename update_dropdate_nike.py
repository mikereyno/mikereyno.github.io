import requests
from bs4 import BeautifulSoup
from datetime import datetime, timezone
from email.utils import format_datetime
from urllib.parse import urljoin, urlparse
from pathlib import Path
import xml.etree.ElementTree as ET
import html
import re

SITE = "https://thedropdate.com"
NIKE_PAGE = SITE + "/releases?brand=nike"
FEED_FILE = "the-drop-date-nike.xml"

MEDIA = "http://search.yahoo.com/mrss/"
ET.register_namespace("media", MEDIA)

session = requests.Session()
session.headers.update({
    "User-Agent": "Mozilla/5.0 (RSS Reader)"
})


def get_page(url):
    response = session.get(url, timeout=30)
    response.raise_for_status()
    return BeautifulSoup(response.text, "html.parser")


def get_meta(soup, name):
    tag = soup.find("meta", property=name)
    if not tag:
        tag = soup.find("meta", attrs={"name": name})
    return tag.get("content", "") if tag else ""


def get_product_details(url):
    soup = get_page(url)

    heading = soup.find("h1")

    title = (
        heading.get_text(" ", strip=True)
        if heading else get_meta(soup, "og:title")
    )

    image = (
        get_meta(soup, "og:image")
        or get_meta(soup, "twitter:image")
    )

    if image:
        image = urljoin(SITE, image)

    details = {}

    for row in soup.find_all("tr"):
        cells = row.find_all(["th", "td"])

        if len(cells) >= 2:
            key = cells[0].get_text(" ", strip=True).lower()
            value = cells[1].get_text(" ", strip=True)
            details[key] = value

    brand = details.get("brand", "")

    if brand and brand.lower() not in ["nike", "nike sb"]:
        return None

    if not title or "nike" not in title.lower():
        return None

    return {
        "title": title,
        "url": url,
        "image": image,
        "release": details.get("release date", ""),
        "stylecode": details.get("stylecode", "")
    }


# FIND NIKE RELEASES

soup = get_page(NIKE_PAGE)

urls = {}
current_date = ""

for tag in soup.find_all(["h3", "a"]):

    if tag.name == "h3":
        current_date = tag.get_text(" ", strip=True)
        current_date = re.sub(
            r"\s+\d+\s+releases?$", "", current_date
        )
        continue

    href = tag.get("href", "")
    url = urljoin(SITE, href)
    parsed = urlparse(url)

    if parsed.hostname not in [
        "thedropdate.com",
        "www.thedropdate.com"
    ]:
        continue

    if not re.match(
        r"^/sneakers/[^/]+/\d+/?$",
        parsed.path
    ):
        continue

    text = tag.get_text(" ", strip=True)

    if "nike" not in text.lower():
        continue

    if not current_date:
        continue

    price = re.search(r"£[\d,.]+", text)

    urls[url.split("?")[0]] = {
        "release": current_date,
        "price": price.group(0) if price else ""
    }


if not urls:
    raise RuntimeError(
        "No Nike releases found. Existing feed preserved."
    )


# KEEP EXISTING PUBLICATION DATES

old_items = {}

if Path(FEED_FILE).exists():
    try:
        old_feed = ET.parse(FEED_FILE)

        for item in old_feed.findall("./channel/item"):
            guid = item.findtext("guid")

            if guid:
                old_items[guid] = item

    except ET.ParseError:
        pass


# CREATE RSS FEED

rss = ET.Element("rss", version="2.0")
channel = ET.SubElement(rss, "channel")

ET.SubElement(channel, "title").text = (
    "The Drop Date — Nike"
)

ET.SubElement(channel, "link").text = NIKE_PAGE

ET.SubElement(channel, "description").text = (
    "Upcoming Nike releases from The Drop Date"
)

ET.SubElement(channel, "language").text = "en-gb"

now = format_datetime(datetime.now(timezone.utc))

count = 0

for url, listing in urls.items():

    print(f"Checking {url}")

    try:
        product = get_product_details(url)

    except Exception as error:
        print(f"Could not read product: {error}")

        if url in old_items:
            channel.append(old_items[url])
            count += 1

        continue

    if not product:
        continue

    item = ET.SubElement(channel, "item")

    ET.SubElement(item, "title").text = product["title"]
    ET.SubElement(item, "link").text = url

    ET.SubElement(
        item, "guid", isPermaLink="true"
    ).text = url

    old_date = ""

    if url in old_items:
        old_date = old_items[url].findtext("pubDate")

    ET.SubElement(item, "pubDate").text = old_date or now

    release = listing["release"] or product["release"]

    description = ""

    # PRODUCT IMAGE

    if product["image"]:

        image_url = product["image"]

        ET.SubElement(
            item,
            f"{{{MEDIA}}}content",
            {
                "url": image_url,
                "medium": "image"
            }
        )

        ET.SubElement(
            item,
            f"{{{MEDIA}}}thumbnail",
            {"url": image_url}
        )

        description += (
            '<p><img src="'
            + html.escape(image_url, quote=True)
            + '" /></p>'
        )

    # PRODUCT INFORMATION

    description += (
        "<p><strong>"
        + html.escape(product["title"])
        + "</strong></p>"
    )

    if release:
        description += (
            "<p>Release date: "
            + html.escape(release)
            + "</p>"
        )

    if listing["price"]:
        description += (
            "<p>Price: "
            + html.escape(listing["price"])
            + "</p>"
        )

    if product["stylecode"]:
        description += (
            "<p>Style code: "
            + html.escape(product["stylecode"])
            + "</p>"
        )

    ET.SubElement(item, "description").text = description

    count += 1


# SAVE RSS FEED

if count == 0:
    raise RuntimeError(
        "No valid releases found. Existing feed preserved."
    )

tree = ET.ElementTree(rss)

tree.write(
    FEED_FILE,
    encoding="utf-8",
    xml_declaration=True
)

print(f"RSS feed updated with {count} Nike releases.")
