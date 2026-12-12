"""Navigation and structural checks only; commercial selectors belong to parser.py."""

from urllib.parse import urlsplit

import scrapy
from scrapy import signals
from scrapy.crawler import CrawlerProcess

from .acquisition import SETTINGS, Acquisition, inspect_run, source_url
from .core import ArtifactError


class CatalogSpider(scrapy.Spider):
    name = "books"
    allowed_domains = ["books.toscrape.com"]

    def __init__(self, *, acquisition, seeds=None, **kwargs):
        super().__init__(**kwargs)
        self.acquisition = acquisition
        self.seeds = seeds or [{"url": "https://books.toscrape.com/", "page_type": "root"}]

    @classmethod
    def from_crawler(cls, crawler, *args, **kwargs):
        spider = super().from_crawler(crawler, *args, **kwargs)
        crawler.signals.connect(spider.on_closed, signal=signals.spider_closed)
        crawler.signals.connect(spider.on_error, signal=signals.spider_error)
        crawler.signals.connect(spider.on_dropped, signal=signals.request_dropped)
        return spider

    def request(self, url, page_type, parent_url=None):
        if self.acquisition.schedule(url, page_type, parent_url=parent_url):
            return scrapy.Request(
                url,
                callback=self.parse,
                errback=self.on_failure,
                meta={"page_type": page_type, "original_url": url},
            )
        return None

    async def start(self):
        for seed in self.seeds:
            request = self.request(seed["url"], seed["page_type"])
            if request is not None:
                yield request

    def links(self, response, selector, *, category=False):
        links = []
        for href in response.css(selector).getall():
            try:
                url = source_url(response.urljoin(href))
            except ArtifactError:
                continue
            path = urlsplit(url).path
            if category and not path.startswith("/catalogue/category/books/"):
                continue
            if url not in links:
                links.append(url)
        return links

    def parse(self, response):
        kind = response.meta["page_type"]
        original = response.meta["original_url"]
        self.acquisition.capture(
            requested_url=original,
            final_url=response.url,
            body=response.body,
            encoding=getattr(response, "encoding", "utf-8"),
            page_type=kind,
            http_status=response.status,
            content_type=response.headers.get(b"Content-Type", b"").decode("latin-1"),
            retry_count=response.meta.get("retry_times", 0),
        )
        if response.status != 200 or not hasattr(response, "css"):
            raise ArtifactError("Expected an HTML response with status 200")
        if kind == "product":
            if not response.css("article.product_page"):
                raise ArtifactError("Missing product page structure")
            self.acquisition.success(original, kind)
            return
        if kind == "root":
            links = self.links(response, ".side_categories a::attr(href)", category=True)
            if not links:
                raise ArtifactError("No category navigation discovered")
            children = [(url, "category") for url in links]
        else:
            products = self.links(response, "article.product_pod h3 a::attr(href)")
            if not products:
                raise ArtifactError("Category contains no product links; review page structure")
            children = [(url, "product") for url in products]
            children += [
                (url, "category")
                for url in self.links(response, "li.next a::attr(href)", category=True)
            ]
        # Journal all discovered links before success, including those excluded by the cap.
        for url, child_kind in children:
            request = self.request(url, child_kind, response.url)
            if request is not None:
                yield request
        self.acquisition.success(original, kind)

    def on_failure(self, failure):
        request = failure.request
        self.acquisition.failure(
            request.meta["original_url"],
            request.meta["page_type"],
            "REQUEST_FAILED",
            failure.getErrorMessage(),
        )

    def on_error(self, failure, response, spider):
        meta = getattr(response, "meta", {})
        self.acquisition.failure(
            meta.get("original_url", "https://books.toscrape.com/"),
            meta.get("page_type", "root"),
            "CALLBACK_FAILED",
            failure.getErrorMessage(),
        )

    def on_dropped(self, request, spider):
        self.acquisition.failure(
            request.meta.get("original_url", request.url),
            request.meta.get("page_type", "root"),
            "REQUEST_DROPPED",
            "Scheduler dropped request",
        )

    def on_closed(self, spider, reason):
        stats = self.crawler.stats.get_stats()
        self.acquisition.finish(
            reason, stats={k: v for k, v in stats.items() if isinstance(v, (int, float, str, bool))}
        )


def crawl(data_dir, *, max_products=None, recover=None):
    seeds = None
    if recover:
        inspection = inspect_run(data_dir, recover)
        seeds = inspection["pending"]
        if not seeds:
            raise ArtifactError("No known pending URLs; recovery does not infer undiscovered pages")
    acquisition = Acquisition(data_dir, max_products=max_products, parent_run_id=recover)
    try:
        process = CrawlerProcess(SETTINGS)
        process.crawl(CatalogSpider, acquisition=acquisition, seeds=seeds)
        process.start()
        if acquisition.metadata["status"] == "running":
            acquisition.finish("startup_failed")
    except KeyboardInterrupt:
        if acquisition.metadata["status"] == "running":
            acquisition.finish("interrupted")
        raise
    except Exception:
        if acquisition.metadata["status"] == "running":
            acquisition.finish("startup_failed")
        raise
    return acquisition.metadata
