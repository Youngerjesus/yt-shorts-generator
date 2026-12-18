"""Generic collection infrastructure. Sites and content selection stay external."""

from dataclasses import dataclass
from hashlib import sha256
from typing import Callable
from urllib.parse import urldefrag, urljoin, urlsplit

from .store import Store


def origin(url: str) -> tuple[str, int]:
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username is not None:
        raise ValueError("Expected an HTTPS source")
    return parts.hostname, parts.port or 443


@dataclass(frozen=True)
class Source:
    start: str
    load: Callable[[str], str]
    load_article: Callable[[str], str] | None = None


class CrawlerDispatcher:
    def __init__(self):
        self._sources: dict[str, Source] = {}

    def register(self, name: str, source: Source):
        origin(source.start)
        if not name or name in self._sources:
            raise ValueError("Missing or duplicate source")
        self._sources[name] = source

    def collect(self, store: Store, run: str, limit: int) -> dict:
        if not self._sources or type(limit) is not int or limit < 1:
            raise ValueError("A source and a positive page limit are required")
        pages = 0
        for name, source in self._sources.items():
            for records in crawl_pages(source, limit):
                pages += 1
                for url, data in records:
                    ref = sha256(f"{name}:{url}".encode()).hexdigest()
                    if store.contains("raw", ref):
                        continue
                    if "text" not in data:
                        if source.load_article is None:
                            raise ValueError("No article loader configured")
                        data = read_article(source.load_article(url), data["title"])
                    store.enqueue("raw", ref, data, run)
        return {
            "pages": pages,
            "sources": len(self._sources),
            "count": store.inserted("raw", run),
        }


def read_article(html: str, title: str) -> dict:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    body = soup.select_one('[itemprop="articleBody"]')
    if body is None:
        raise ValueError("Article body is missing")
    for node in body.select("script, style, nav, aside"):
        node.decompose()
    text = body.get_text(" ", strip=True)
    if not text:
        raise ValueError("Article body is empty")
    result = {"title": title, "text": text}
    published = soup.select_one("time[datetime]")
    if published:
        result["published"] = published["datetime"]
    return result


def crawl_pages(source: Source, limit: int):
    """Read semantic article markup and follow same-origin pagination."""
    from bs4 import BeautifulSoup

    page = urldefrag(source.start).url
    visited = set()
    while page and len(visited) < limit and page not in visited:
        visited.add(page)
        soup = BeautifulSoup(source.load(page), "html.parser")
        records = []
        for article in soup.select("article"):
            link = article.select_one("a[href]")
            body = article.select_one("[itemprop=articleBody]")
            if link is None:
                continue
            target = urldefrag(urljoin(page, link["href"])).url
            if origin(target) != origin(source.start):
                continue
            title = link.get_text(" ", strip=True)
            if not title:
                continue
            if body is not None:
                records.append((target, read_article(str(article), title)))
            elif source.load_article is not None:
                records.append((target, {"title": title}))
        yield records
        next_link = soup.select_one('a[rel~="next"][href]')
        if not next_link:
            return
        page = urldefrag(urljoin(page, next_link["href"])).url
        if origin(page) != origin(source.start):
            raise ValueError("Pagination left the registered source")


class Browser:
    """One browser session per task. Never terminate unrelated processes."""

    def __init__(self, factory, timeout=30):
        self.factory = factory
        self.timeout = timeout
        self.driver = None

    def __enter__(self):
        return self

    def load(self, url):
        from selenium.common.exceptions import InvalidSessionIdException

        for attempt in range(2):
            try:
                if self.driver is None:
                    self.driver = self.factory()
                    self.driver.set_page_load_timeout(self.timeout)
                self.driver.get(url)
                if origin(self.driver.current_url) != origin(url):
                    raise ValueError("Unexpected response origin")
                return self.driver.page_source
            except InvalidSessionIdException:
                self.close()
                if attempt:
                    raise

    def close(self):
        if self.driver is not None:
            driver, self.driver = self.driver, None
            from selenium.common.exceptions import WebDriverException

            try:
                driver.quit()
            except WebDriverException:
                pass

    def __exit__(self, *exc):
        self.close()
