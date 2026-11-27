"""Read-only retrieval from fixed public search providers."""

from collections import OrderedDict
from hashlib import sha256
from html import unescape
from ipaddress import ip_address
import re
from threading import Lock
from time import monotonic
from urllib.parse import quote, urlsplit

import httpx


BRAVE_URL = "https://api.search.brave.com/res/v1/web/search"
CROSSREF_URL = "https://api.crossref.org/works"
MAX_SOURCES = 5
TIMEOUT = httpx.Timeout(6.0, connect=3.0)


class ReferenceCache:
    """A bounded in-memory cache for public Wikipedia excerpts."""

    def __init__(self, limit=128, lifetime=600):
        self.entries = OrderedDict()
        self.limit = limit
        self.lifetime = lifetime
        self.lock = Lock()

    def get(self, language, query):
        key = self.key(language, query)
        with self.lock:
            item = self.entries.get(key)
            if item is None:
                return None
            expires, sources = item
            if expires <= monotonic():
                del self.entries[key]
                return None
            self.entries.move_to_end(key)
            return sources

    def put(self, language, query, sources):
        key = self.key(language, query)
        with self.lock:
            self.entries[key] = (monotonic() + self.lifetime, sources)
            self.entries.move_to_end(key)
            while len(self.entries) > self.limit:
                self.entries.popitem(last=False)

    @staticmethod
    def key(language, query):
        return sha256(f"{language}\n{query.casefold()}".encode()).digest()


def language_for(question):
    for language, script in (("kn", "\u0c80-\u0cff"), ("hi", "\u0900-\u097f"), ("ta", "\u0b80-\u0bff")):
        if re.search(f"[{script}]", question):
            return language
    return "en"


def plain_text(value, limit):
    if not isinstance(value, str):
        return ""
    return " ".join(unescape(re.sub(r"<[^>]*>", " ", value)).split())[:limit]


def public_url(value):
    if not isinstance(value, str) or len(value) > 2048 or any(c.isspace() or ord(c) < 32 for c in value):
        return False
    try:
        url = urlsplit(value)
        host = (url.hostname or "").rstrip(".")
        if (url.scheme != "https" or url.username or url.password or url.port not in (None, 443)
                or "\\" in value or "." not in host or host.endswith((".localhost", ".internal", ".local", ".test"))):
            return False
        try:
            ip_address(host)
        except ValueError:
            return bool(re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z][a-z0-9-]+", host))
    except ValueError:
        return False
    return False


def source(title, excerpt, href):
    title, excerpt = plain_text(title, 130), plain_text(excerpt, 2400)
    if title and excerpt and public_url(href):
        return {"title": title, "text": excerpt, "href": href}
    return None


def fetch_json(url, params, headers):
    response = httpx.get(url, params=params, headers=headers, timeout=TIMEOUT, follow_redirects=False)
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict):
        raise ValueError("Malformed search response")
    return data


def brave_sources(query, token, *, fresh=False):
    params = {"q": query, "count": MAX_SOURCES, "safesearch": "strict", "text_decorations": "false"}
    if fresh:
        params["freshness"] = "pw"
    data = fetch_json(BRAVE_URL, params, {"Accept": "application/json", "X-Subscription-Token": token})
    web = data.get("web")
    results = web.get("results") if isinstance(web, dict) else None
    if not isinstance(results, list):
        return ()
    found = {}
    for item in results[:MAX_SOURCES]:
        if isinstance(item, dict) and (doc := source(item.get("title"), item.get("description"), item.get("url"))):
            found.setdefault(doc["href"], doc)
    return tuple(found.values())


def wikipedia_sources(query, language, user_agent, cache):
    if language not in {"en", "kn", "hi", "ta"}:
        language = "en"
    cached = cache.get(language, query)
    if cached is not None:
        return cached
    base = f"https://{language}.wikipedia.org"
    data = fetch_json(f"{base}/w/rest.php/v1/search/page", {"q": query, "limit": MAX_SOURCES},
                      {"Accept": "application/json", "User-Agent": user_agent})
    pages = data.get("pages")
    if not isinstance(pages, list):
        return ()
    results = []
    for item in pages[:MAX_SOURCES]:
        if not isinstance(item, dict):
            continue
        key = item.get("key")
        if not isinstance(key, str) or not key or len(key) > 300:
            continue
        excerpt = item.get("excerpt") or item.get("description")
        if doc := source(item.get("title"), excerpt, f"{base}/wiki/{quote(key, safe='')}"):
            results.append(doc)
    sources = tuple(results)
    if sources:
        cache.put(language, query, sources)
    return sources


class CrossrefSearch:
    """Honor the public pool's one query per second and single in-flight request."""

    def __init__(self):
        self.lock = Lock()
        self.next_lookup = 0

    def search(self, query):
        if not self.lock.acquire(blocking=False):
            return ()
        try:
            now = monotonic()
            if now < self.next_lookup:
                return ()
            self.next_lookup = now + 1
            data = fetch_json(CROSSREF_URL, {
                "query.bibliographic": query, "filter": "has-abstract:true", "rows": MAX_SOURCES,
                "select": "DOI,title,abstract",
            }, {"Accept": "application/json"})
        finally:
            self.lock.release()
        message = data.get("message")
        works = message.get("items") if isinstance(message, dict) else None
        if not isinstance(works, list):
            return ()
        results = []
        for work in works[:MAX_SOURCES]:
            if not isinstance(work, dict):
                continue
            doi, titles = work.get("DOI"), work.get("title")
            if (not isinstance(doi, str) or not re.fullmatch(r"10\.\d{4,9}/\S{1,250}", doi)
                    or not isinstance(titles, list) or not titles):
                continue
            if doc := source(titles[0], work.get("abstract"), f"https://doi.org/{quote(doi, safe='/')}"):
                results.append(doc)
        return tuple(results)
