"""Manual entry point: scrape SuperDelivery and write rows to Google Sheets."""

from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

from src.sheets.writer import SheetsWriter
from src.superdelivery.client import SDCredentials, SDSettings, SuperDeliveryClient
from src.superdelivery.products import fetch_products_for_supplier
from src.superdelivery.stores import fetch_approved_suppliers


def _load_config(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise SystemExit(f"Environment variable {name} is required (see .env.example)")
    return value


def main() -> None:
    parser = argparse.ArgumentParser(description="SuperDelivery -> Google Sheets aggregator")
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    parser.add_argument(
        "--limit-suppliers",
        type=int,
        default=None,
        help="Stop after N suppliers (useful for a first dry run).",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s | %(message)s",
    )

    load_dotenv()
    config = _load_config(args.config)
    sd_cfg = config["superdelivery"]
    output_cfg = config["output"]

    credentials = SDCredentials(
        login_id=_require_env("SD_LOGIN_ID"),
        password=_require_env("SD_PASSWORD"),
    )
    settings = SDSettings(
        base_url=sd_cfg["base_url"],
        login_path=sd_cfg["login_path"],
        headless=os.environ.get("SD_HEADLESS", "true").lower() != "false",
        request_delay=float(os.environ.get("SD_REQUEST_DELAY", "1.5")),
    )

    rows: list[dict[str, str]] = []
    with SuperDeliveryClient(credentials, settings) as client:
        suppliers = fetch_approved_suppliers(
            client,
            approved_stores_path=sd_cfg["approved_stores_path"],
            request_delay=settings.request_delay,
        )
        for i, supplier in enumerate(suppliers, start=1):
            if args.limit_suppliers is not None and i > args.limit_suppliers:
                break
            for product in fetch_products_for_supplier(
                client,
                supplier=supplier,
                supplier_products_path=sd_cfg["supplier_products_path"],
                page_query_param=sd_cfg["page_query_param"],
                start_page=sd_cfg["start_page"],
                max_pages=sd_cfg["max_pages_per_supplier"],
                request_delay=settings.request_delay,
            ):
                rows.append(product.as_dict())

    writer = SheetsWriter(
        credentials_path=_require_env("GOOGLE_APPLICATION_CREDENTIALS"),
        spreadsheet_id=_require_env("GSPREAD_SPREADSHEET_ID"),
        worksheet_name=os.environ.get("GSPREAD_WORKSHEET_NAME", "products"),
        columns=output_cfg["columns"],
    )
    written = writer.replace_all(rows)
    print(f"Done. Wrote {written} rows to Google Sheets.")


if __name__ == "__main__":
    main()
