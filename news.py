"""Build portable daily reading packs from the Guardian's public UK archive."""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import html
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import zlib

DATA = Path(__file__).resolve().parent / "data"
TOPICS = ("sports", "entertainment", "current_affairs")
SECTIONS = (("sport", "football"), ("film", "music", "culture"), ("business", "technology", "politics", "world"))
TOKEN = re.compile(r"[^\W\d_]+|\d+", re.UNICODE)
BITS = 65536


def clean_text(text):
    text = re.sub(r"</?[a-zA-Z][^>]*>", "", html.unescape(text))
    return " ".join(re.sub(r"[\u200b\ufeff\u00ad]", "", text).split())


def tokens(text):
    return [match.group().lower() for match in TOKEN.finditer(text)]


def pair_bit(left, right):
    return zlib.crc32(f"{left} {right}".encode()) % BITS


def index_article(paragraphs):
    vocab, bits = set(), bytearray(BITS // 8)
    for paragraph in paragraphs:
        words = tokens(paragraph)
        vocab.update(w for w in words if w.isascii() and w.isalpha() and 3 <= len(w) <= 9)
        for a, b in zip(words, words[1:]):
            pos = pair_bit(a, b)
            bits[pos // 8] |= 1 << (pos % 8)
    return sorted(vocab), base64.b64encode(zlib.compress(bits)).decode()


class StoryHTML(HTMLParser):
    """Capture prose paragraphs within the publisher's article-body div."""
    def __init__(self):
        super().__init__()
        self.depth = 0
        self.current = None
        self.paragraphs = []
        self.description = ""

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta" and attrs.get("name") == "description":
            self.description = attrs.get("content", "")
        if tag == "div" and (self.depth or "article-body-viewer-selector" in attrs.get("class", "")):
            self.depth += 1
        if self.depth and tag == "p":
            self.current = []

    def handle_data(self, data):
        if self.current is not None:
            self.current.append(data)

    def handle_endtag(self, tag):
        if tag == "p" and self.current is not None:
            paragraph = " ".join("".join(self.current).split())
            if paragraph:
                self.paragraphs.append(paragraph)
            self.current = None
        if self.depth and tag == "div":
            self.depth -= 1


def fetch(url):
    for attempt in range(3):
        try:
            request = Request(url, headers={"User-Agent": "NewsCrossword/1.0 (educational archive reader)"})
            with urlopen(request, timeout=25) as response:
                return response.read().decode("utf-8")
        except (URLError, TimeoutError) as error:
            if attempt == 2 or isinstance(error, HTTPError) and error.code in (403, 404, 410):
                raise
            time.sleep(1 + attempt)


def get_story(item):
    day, topic, url = item
    try:
        page = fetch(url)
        for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page, re.S):
            data = json.loads(block)
            for record in data if isinstance(data, list) else [data]:
                if record.get("@type") not in ("NewsArticle", "Article", "ReportageNewsArticle"):
                    continue
                if record.get("datePublished", "")[:10] != day:
                    continue
                title = clean_text(record["headline"])
                parser = StoryHTML()
                parser.feed(page)
                if len(" ".join(parser.paragraphs).split()) < 60:
                    continue
                parser.description = clean_text(parser.description)
                passages = [parser.description] + parser.paragraphs[:6]
                # Keep one short, intact clause for the creator. The reader indexes all prose.
                clauses = [s.strip(" ,;:.–—") for p in passages for s in
                           re.split(r"(?<=[.!?])\s+|[;:]|\s[–—]\s|,\s+(?:while|but|with)\s+", p)]
                detail = next((s for s in clauses if 6 <= len(s.split()) <= 23
                               and not re.search(r"https?://|sign up|newsletter|read more", s, re.I)
                               and set(tokens(s)) - set(tokens(title))), "")
                if not detail:
                    continue
                vocab, pairs = index_article([title, parser.description, *parser.paragraphs])
                return dict(title=title, url=url, published_date=day, topic=topic,
                            detail=detail, vocabulary=vocab, pairs=pairs)
    except (URLError, TimeoutError, ValueError, KeyError) as exc:
        print(f"Skipping {url}: {exc}", file=sys.stderr)
    return None


def today_ist():
    return datetime.now(timezone(timedelta(hours=5, minutes=30))).date()


def download(day, directory=DATA):
    parsed = date.fromisoformat(day)
    if parsed > today_ist():
        raise ValueError(f"{day}: future news is unavailable")
    month = "jan feb mar apr may jun jul aug sep oct nov dec".split()[parsed.month - 1]
    stamp = f"{parsed.year}/{month}/{parsed.day:02d}"
    jobs, seen = [], set()
    for topic, sections in zip(TOPICS, SECTIONS):
        by_section = []
        for section in sections:
            try:
                archive = fetch(f"https://www.theguardian.com/{section}/{stamp}/all")
            except HTTPError as exc:
                if exc.code == 404:
                    continue
                raise
            links = re.findall(r'https://www\.theguardian\.com/([a-z-]+/)' + stamp + r'/([a-z0-9-]+)', archive)
            by_section.append(list(dict.fromkeys((a, b) for a, b in links if a[:-1] in sections)))
        # Interleave sections so high-volume desks cannot crowd out the others.
        count = 0
        for i in range(max(map(len, by_section), default=0)):
            for links in by_section:
                if i >= len(links) or count >= 16:
                    continue
                desk, slug = links[i]
                url = f"https://www.theguardian.com/{desk}{stamp}/{slug}"
                if url not in seen:
                    seen.add(url)
                    jobs.append((day, topic, url))
                    count += 1
    with ThreadPoolExecutor(max_workers=5) as pool:
        stories = [s for s in pool.map(get_story, jobs) if s]
    counts = [sum(s["topic"] == t for s in stories) for t in TOPICS]
    if len(stories) < 8 or min(counts) < 1:
        raise ValueError(f"{day}: insufficient verified coverage {counts}")
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{day}.json"
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(stories, ensure_ascii=False), encoding="utf8")
    temp.replace(path)
    print(day, counts, flush=True)
    return stories


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("dates", nargs="+", help="ISO publication dates")
    for day in cli.parse_args().dates:
        download(day)

