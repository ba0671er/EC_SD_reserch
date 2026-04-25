"""SuperDelivery login + session management using Playwright.

The SuperDelivery site is session-based and requires a logged-in member account
to view wholesale prices. We drive a real browser so JS-rendered content and
any anti-bot challenges are handled the same way a normal user would.

Selectors marked with TODO must be verified against the actual login page once
you have valid credentials. They are based on common Japanese B2B login forms
and may need small tweaks (e.g. `input[name="mlAddr"]` vs `input[name="loginId"]`).
"""

from __future__ import annotations

import logging
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator

from playwright.sync_api import Browser, BrowserContext, Page, sync_playwright

logger = logging.getLogger(__name__)


@dataclass
class SDCredentials:
    login_id: str
    password: str


@dataclass
class SDSettings:
    base_url: str
    login_path: str
    headless: bool = True
    request_delay: float = 1.5


class SuperDeliveryClient:
    """Wraps a Playwright browser context that is logged in to SuperDelivery."""

    def __init__(self, credentials: SDCredentials, settings: SDSettings) -> None:
        self._credentials = credentials
        self._settings = settings
        self._playwright = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def __enter__(self) -> "SuperDeliveryClient":
        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(headless=self._settings.headless)
        self._context = self._browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            locale="ja-JP",
        )
        self._page = self._context.new_page()
        self._login()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            if self._context is not None:
                self._context.close()
            if self._browser is not None:
                self._browser.close()
        finally:
            if self._playwright is not None:
                self._playwright.stop()

    # ------------------------------------------------------------------
    # Public helpers
    # ------------------------------------------------------------------
    @property
    def page(self) -> Page:
        if self._page is None:
            raise RuntimeError("Client must be used as a context manager")
        return self._page

    @contextmanager
    def new_page(self) -> Iterator[Page]:
        """Spawn a fresh page on the same authenticated context."""
        if self._context is None:
            raise RuntimeError("Client must be used as a context manager")
        page = self._context.new_page()
        try:
            yield page
        finally:
            page.close()

    def absolute_url(self, path: str) -> str:
        if path.startswith("http"):
            return path
        return self._settings.base_url.rstrip("/") + "/" + path.lstrip("/")

    # ------------------------------------------------------------------
    # Login
    # ------------------------------------------------------------------
    def _login(self) -> None:
        assert self._page is not None
        login_url = self.absolute_url(self._settings.login_path)
        logger.info("Opening login page: %s", login_url)
        self._page.goto(login_url, wait_until="domcontentloaded")

        # TODO: verify these selectors against the live login form.
        # SuperDelivery's login form has historically used `mlAddr` / `loginPassword`
        # but field names change. Inspect the form in DevTools to confirm.
        self._page.fill('input[name="mlAddr"], input[name="loginId"]', self._credentials.login_id)
        self._page.fill('input[name="loginPassword"], input[name="password"]', self._credentials.password)

        # Submit and wait for the post-login redirect to settle.
        self._page.click('button[type="submit"], input[type="submit"]')
        self._page.wait_for_load_state("networkidle")

        if self._looks_like_login_page(self._page):
            raise RuntimeError(
                "SuperDelivery login appears to have failed. "
                "Check SD_LOGIN_ID / SD_PASSWORD and the login form selectors."
            )
        logger.info("Logged in to SuperDelivery as %s", self._credentials.login_id)

    @staticmethod
    def _looks_like_login_page(page: Page) -> bool:
        """Heuristic: if we still see a password field after submit, login failed."""
        return page.locator('input[type="password"]').count() > 0
