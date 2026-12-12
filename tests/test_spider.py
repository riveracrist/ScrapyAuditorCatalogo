import pytest

pytest.importorskip("scrapy", reason="Scrapy must be installed to test navigation")

from scrapy import Request  # noqa: E402
from scrapy.http import HtmlResponse  # noqa: E402

from catalog_auditor.acquisition import SETTINGS, Acquisition  # noqa: E402
from catalog_auditor.core import ArtifactError  # noqa: E402
from catalog_auditor.demo import fixture_bytes  # noqa: E402
from catalog_auditor.spider import CatalogSpider  # noqa: E402


def response(request, body):
    return HtmlResponse(
        request.url,
        body=body,
        encoding="utf-8",
        request=request,
        headers={"Content-Type": "text/html; charset=utf-8"},
    )


def test_root_uses_categories_not_redundant_global_listing(tmp_path):
    spider = CatalogSpider(acquisition=Acquisition(tmp_path))
    request = spider.request("https://books.toscrape.com/", "root")
    page = response(
        request,
        b"""<div class="side_categories">
        <a href="catalogue/category/books_1/index.html">Books</a>
        <a href="catalogue/category/books/poetry_23/index.html">Poetry</a>
        <a href="https://evil.invalid/catalogue/category/books/x">Offsite</a></div>
        <li class="next"><a href="catalogue/page-2.html">next</a></li>""",
    )
    children = list(spider.parse(page))
    assert len(children) == 1
    assert children[0].url.endswith("/poetry_23/index.html")
    assert children[0].meta["page_type"] == "category"


def test_category_pagination_and_unique_limit(tmp_path):
    acquisition = Acquisition(tmp_path, max_products=1)
    spider = CatalogSpider(acquisition=acquisition)
    request = spider.request(
        "https://books.toscrape.com/catalogue/category/books/poetry_23/index.html", "category"
    )
    page = response(
        request,
        b"""<article class="product_pod"><h3>
        <a href="../../../one/index.html">one</a></h3></article>
        <article class="product_pod"><h3>
        <a href="../../../one/index.html">one again</a></h3></article>
        <article class="product_pod"><h3><a href="../../../two/index.html">two</a></h3></article>
        <li class="next"><a href="page-2.html">next</a></li>""",
    )
    children = list(spider.parse(page))
    assert len(children) == 1
    assert children[0].url == "https://books.toscrape.com/catalogue/one/index.html"
    assert acquisition.product_count == 1
    assert len(acquisition.discovered) == 4
    assert acquisition.limited
    retry = children[0].replace(meta={**children[0].meta, "retry_times": 1})
    assert list(spider.parse(response(retry, fixture_bytes()))) == []
    assert acquisition.product_count == 1
    assert acquisition.finish()["status"] == "limited"


def test_category_next_page_is_followed_without_limit(tmp_path):
    spider = CatalogSpider(acquisition=Acquisition(tmp_path))
    request = spider.request(
        "https://books.toscrape.com/catalogue/category/books/poetry_23/index.html", "category"
    )
    children = list(
        spider.parse(
            response(
                request,
                b"""<article class="product_pod"><h3>
        <a href="../../../one/index.html">one</a></h3></article>
        <li class="next"><a href="page-2.html">next</a></li>""",
            )
        )
    )
    assert [r.meta["page_type"] for r in children] == ["product", "category"]


def test_structural_failure_keeps_document_but_not_completion(tmp_path):
    acquisition = Acquisition(tmp_path)
    spider = CatalogSpider(acquisition=acquisition)
    request = spider.request("https://books.toscrape.com/catalogue/one/index.html", "product")
    with pytest.raises(ArtifactError):
        list(spider.parse(response(request, b"<html>captcha</html>")))
    assert len(acquisition.documents) == 1
    assert acquisition.finish()["status"] == "failed"


def test_request_failures_and_dropped_requests_mark_incomplete(tmp_path):
    acquisition = Acquisition(tmp_path)
    spider = CatalogSpider(acquisition=acquisition)
    request = spider.request("https://books.toscrape.com/catalogue/one/index.html", "product")
    assert isinstance(request, Request)
    spider.on_dropped(request, spider)
    assert acquisition.finish()["status"] == "failed"


def test_politeness_configuration():
    assert SETTINGS["CONCURRENT_REQUESTS_PER_DOMAIN"] == 2
    assert SETTINGS["DOWNLOAD_DELAY"] == 1
    assert SETTINGS["AUTOTHROTTLE_ENABLED"]
    assert SETTINGS["DOWNLOAD_TIMEOUT"] == 30
    assert SETTINGS["RETRY_TIMES"] == 2
    assert SETTINGS["ROBOTSTXT_OBEY"]
