"""Fetch the list of approved suppliers (卸価格の開示の承認が取れたストア).

After login, SuperDelivery exposes a "取引可能ストア" / "マイメーカー" page that
lists every supplier where wholesale prices are visible to the logged-in member.
We scrape that page and yield (supplier_id, supplier_name, supplier_url) tuples.

The exact selectors below are placeholders. Inspect the page in DevTools and
adjust the CSS selectors / regex once. After that, every downstream step works.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from typing import Iterator
from urllib.parse import parse_qs, urlparse

from bs4 import BeautifulSoup

from .client import SuperDeliveryClient

logger = logging.getLogger(__name__)


@dataclass
class Supplier:
    supplier_id: str
    supplier_name: str
    supplier_url: str


_MAKER_ID_PATTERNS = (
    re.compile(r"makerNo=(\d+)"),
    re.compile(r"/maker/(\d+)"),
    re.compile(r"makerId=(\d+)"),
)


def _extract_supplier_id(href: str) -> str | None:
    for pattern in _MAKER_ID_PATTERNS:
        match = pattern.search(href)
        if match:
            return match.group(1)
    # Fallback: look for any numeric ID-looking query param.
    qs = parse_qs(urlparse(href).query)
    for key in ("makerNo", "makerId", "id"):
        if key in qs and qs[key]:
            return qs[key][0]
    return None


def fetch_approved_suppliers(
    client: SuperDeliveryClient,
    approved_stores_path: str,
    request_delay: float = 1.5,
) -> Iterator[Supplier]:
    """Yield each approved supplier visible to the logged-in account."""
    url = client.absolute_url(approved_stores_path)
    logger.info("Fetching approved suppliers: %s", url)
    page = client.page
    page.goto(url, wait_until="networkidle")
    time.sleep(request_delay)

    seen: set[str] = set()
    while True:
        html = page.content()
        soup = BeautifulSoup(html, "html.parser")

        # TODO: tighten this selector to the supplier list container once you
        # have inspected the actual DOM. The current heuristic picks any link
        # that looks like a supplier/maker page.
        anchors = soup.select('a[href*="maker"], a[href*="Maker"]')
        new_in_page = 0
        for a in anchors:
            href = a.get("href", "")
            supplier_id = _extract_supplier_id(href)
            if not supplier_id or supplier_id in seen:
                continue
            name = a.get_text(strip=True)
            if not name:
                continue
            seen.add(supplier_id)
            new_in_page += 1
            yield Supplier(
                supplier_id=supplier_id,
                supplier_name=name,
                supplier_url=client.absolute_url(href),
            )

        # Try to advance to the next page if the listing is paginated.
        # TODO: replace with the real "次へ" selector once confirmed.
        next_link = page.locator('a:has-text("次へ"), a.next, a[rel="next"]').first
        if new_in_page == 0 or next_link.count() == 0:
            break
        try:
            next_link.click()
            page.wait_for_load_state("networkidle")
            time.sleep(request_delay)
        except Exception as exc:  # pragma: no cover - best-effort pagination
            logger.warning("Could not paginate suppliers: %s", exc)
            break

    logger.info("Found %d approved suppliers", len(seen))
