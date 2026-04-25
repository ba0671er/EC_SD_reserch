"""Per-supplier product scraping.

For every approved supplier we walk their product list pages and extract:
  - product_name (商品名)
  - price (卸価格)
  - model_number (型番)
  - image_url (画像URL)
  - shipping_fee (送料)

The product list page often only shows name + price. Detail pages tend to be
the only place where 型番 and 送料 reliably exist, so we follow each product
link and parse the detail page. That is slower but produces complete rows.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterator
from urllib.parse import parse_qs, urlparse

from bs4 import BeautifulSoup, Tag

from .client import SuperDeliveryClient
from .stores import Supplier

logger = logging.getLogger(__name__)


@dataclass
class ProductRow:
    supplier_id: str
    supplier_name: str
    product_id: str
    product_name: str
    price: str
    model_number: str
    image_url: str
    shipping_fee: str
    product_url: str
    fetched_at: str

    def as_dict(self) -> dict[str, str]:
        return self.__dict__.copy()


_PRODUCT_ID_PATTERNS = (
    re.compile(r"productNo=(\d+)"),
    re.compile(r"/product/(\d+)"),
    re.compile(r"productId=(\d+)"),
)


def _extract_product_id(href: str) -> str | None:
    for pattern in _PRODUCT_ID_PATTERNS:
        match = pattern.search(href)
        if match:
            return match.group(1)
    qs = parse_qs(urlparse(href).query)
    for key in ("productNo", "productId", "id"):
        if key in qs and qs[key]:
            return qs[key][0]
    return None


def _text(node: Tag | None) -> str:
    return node.get_text(strip=True) if node else ""


def _first_attr(node: Tag | None, *attrs: str) -> str:
    if node is None:
        return ""
    for attr in attrs:
        val = node.get(attr)
        if val:
            return val
    return ""


def _parse_product_detail(html: str, product_url: str) -> dict[str, str]:
    """Parse a single product detail page. Selectors are best-effort and should
    be adjusted to match the live DOM after a one-time inspection."""
    soup = BeautifulSoup(html, "html.parser")

    # TODO: replace each selector below with the precise one observed in the
    # actual product detail page. Multiple fallbacks are listed so the scraper
    # is resilient to small markup changes.
    name = _text(
        soup.select_one("h1.product-name")
        or soup.select_one("h1")
        or soup.select_one(".productName")
    )
    price = _text(
        soup.select_one(".wholesalePrice")
        or soup.select_one(".price-wholesale")
        or soup.select_one('[class*="price"]')
    )
    model_number = _text(
        soup.select_one(".modelNumber")
        or soup.select_one('[class*="model"]')
        or soup.find(string=re.compile("型番"))
    )
    if model_number and "型番" in model_number:
        # Strip the leading "型番" label if we matched on the row text.
        model_number = re.sub(r"^.*?型番[:：]?\s*", "", model_number).strip()

    image = soup.select_one('img.product-main-image, .productImage img, [class*="mainImage"] img, img')
    image_url = _first_attr(image, "src", "data-src")

    shipping_fee = _text(
        soup.select_one(".shippingFee")
        or soup.select_one('[class*="shipping"]')
        or soup.find(string=re.compile("送料"))
    )
    if shipping_fee and "送料" in shipping_fee:
        shipping_fee = re.sub(r"^.*?送料[:：]?\s*", "", shipping_fee).strip()

    return {
        "product_name": name,
        "price": price,
        "model_number": model_number,
        "image_url": image_url,
        "shipping_fee": shipping_fee,
        "product_url": product_url,
    }


def _iter_product_links_on_page(html: str) -> Iterator[tuple[str, str]]:
    soup = BeautifulSoup(html, "html.parser")
    # TODO: tighten to the actual product card anchor selector.
    for a in soup.select('a[href*="product"], a[href*="Product"]'):
        href = a.get("href", "")
        product_id = _extract_product_id(href)
        if product_id:
            yield product_id, href


def fetch_products_for_supplier(
    client: SuperDeliveryClient,
    supplier: Supplier,
    supplier_products_path: str,
    page_query_param: str,
    start_page: int,
    max_pages: int,
    request_delay: float,
) -> Iterator[ProductRow]:
    list_url_template = client.absolute_url(supplier_products_path).format(
        maker_id=supplier.supplier_id
    )
    sep = "&" if "?" in list_url_template else "?"

    seen_products: set[str] = set()
    page = client.page

    for page_no in range(start_page, start_page + max_pages):
        list_url = f"{list_url_template}{sep}{page_query_param}={page_no}"
        logger.info("[%s] product list page %d: %s", supplier.supplier_name, page_no, list_url)
        page.goto(list_url, wait_until="networkidle")
        time.sleep(request_delay)

        list_html = page.content()
        new_in_page = 0
        for product_id, href in _iter_product_links_on_page(list_html):
            if product_id in seen_products:
                continue
            seen_products.add(product_id)
            new_in_page += 1

            product_url = client.absolute_url(href)
            with client.new_page() as detail_page:
                try:
                    detail_page.goto(product_url, wait_until="networkidle")
                    time.sleep(request_delay)
                    detail_html = detail_page.content()
                except Exception as exc:
                    logger.warning("Failed to load %s: %s", product_url, exc)
                    continue

            details = _parse_product_detail(detail_html, product_url)
            yield ProductRow(
                supplier_id=supplier.supplier_id,
                supplier_name=supplier.supplier_name,
                product_id=product_id,
                product_name=details["product_name"],
                price=details["price"],
                model_number=details["model_number"],
                image_url=details["image_url"],
                shipping_fee=details["shipping_fee"],
                product_url=details["product_url"],
                fetched_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            )

        if new_in_page == 0:
            logger.info("[%s] no new products on page %d, stopping", supplier.supplier_name, page_no)
            break
