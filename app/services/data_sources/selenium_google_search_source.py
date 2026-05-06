"""Selenium-driven Google Search source — experimental, opt-in.

Drives a headless Chrome browser against google.com/search to discover URLs
for a ticker query. After URLs are discovered, extraction is delegated to
the configured extractor chain (crawl4ai → trafilatura), exactly like the
GoogleCseSearchSource and DdgSearchSource peers.

Not registered in any market default list. Callers request it explicitly
via `get_source(SourceType.SELENIUM_GOOGLE)`.

Operational notes:
  - Driving google.com/search programmatically lives in a ToS gray area —
    keep usage personal/research-scale and back off on CAPTCHA.
  - fetch() NEVER raises. Errors → DataSourceResult.error.
  - Selenium runs in a thread pool so the asyncio loop never blocks.
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor

import structlog
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from webdriver_manager.chrome import ChromeDriverManager

from app.services.data_sources.base import (
    DataSource,
    DataSourceQuery,
    DataSourceResult,
    SourceType,
)

log = structlog.stdlib.get_logger()


class SeleniumGoogleSearchSource(DataSource):
    """Selenium-based Google search data source."""

    # ✅ FIX 1: dedicated enum (must exist in base.py)
    source_type = SourceType.SELENIUM_GOOGLE

    # -----------------------------
    # Blocking Selenium logic
    # -----------------------------
    def _run_selenium_search(self, query_string: str, max_results: int) -> list[dict]:
        """Runs Selenium scraping (blocking). Executed inside thread pool."""

        chrome_options = Options()
        chrome_options.add_argument("--headless=new")
        chrome_options.add_argument("--disable-blink-features=AutomationControlled")
        chrome_options.add_argument("--no-sandbox")
        chrome_options.add_argument("--disable-dev-shm-usage")

        driver = webdriver.Chrome(
            service=Service(ChromeDriverManager().install()),
            options=chrome_options,
        )
        driver.implicitly_wait(5)

        hits: list[dict] = []

        try:
            # 1. Navigate to Google
            driver.get(f"https://www.google.com/search?q={query_string}")

            page_source = driver.page_source.lower()

            # 2. CAPTCHA / bot detection
            if "unusual traffic" in page_source or "detected unusual traffic" in page_source:
                raise RuntimeError("captcha_detected")

            # 3. Extract organic results
            results = driver.find_elements(By.CSS_SELECTOR, "div.g")

            for result in results[:max_results]:
                try:
                    link_el = result.find_element(By.CSS_SELECTOR, "a")
                    title_el = result.find_element(By.CSS_SELECTOR, "h3")

                    url = link_el.get_attribute("href")
                    title = title_el.text

                    if url and title:
                        hits.append({"url": url, "title": title})

                except Exception:
                    continue  # skip malformed nodes

            log.info(
                "selenium_google.fetch.success",
                query=query_string,
                results_count=len(hits),
            )

            return hits

        finally:
            driver.quit()

    # -----------------------------
    # Async entrypoint
    # -----------------------------
    async def fetch(self, query: DataSourceQuery) -> DataSourceResult:
        from app.services.data_sources._serp_helpers import (
            build_query_string,
            hits_to_documents,
        )

        ticker = query.canonical_ticker

        try:
            # Build query string
            query_string = await build_query_string(query)

            # ✅ Async-safe execution
            loop = asyncio.get_event_loop()
            with ThreadPoolExecutor() as pool:
                hits = await loop.run_in_executor(
                    pool,
                    self._run_selenium_search,
                    query_string,
                    query.max_items,
                )

        except Exception as exc:
            log.warning(
                "selenium_google.fetch.error",
                ticker=ticker,
                error=str(exc),
            )

            return DataSourceResult(
                source_type=self.source_type,
                canonical_ticker=ticker,
                documents=[],
                error=str(exc),
            )

        # Transform hits → documents
        documents = await hits_to_documents(
            hits,
            source_type=self.source_type,
            query_string=query_string,
            max_items=query.max_items,
        )

        return DataSourceResult(
            source_type=self.source_type,
            canonical_ticker=ticker,
            documents=documents,
        )
