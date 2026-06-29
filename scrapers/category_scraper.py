from playwright.sync_api import Page
from playwright.sync_api import sync_playwright
from playwright_stealth import Stealth
from concurrent.futures import ThreadPoolExecutor
import time
import random

from utils.network_filter import block_unnecessary_resources


class CategoryScraper:
    BASE_URL = "https://www.amazon.com"
    PRODUCT_CARD_SELECTOR = 'div[data-component-type="s-search-result"]'

    def __init__(self, page: Page):
        self.page = page
        self.seen_asins = set()

    def human_delay(self, min_sec=0.6, max_sec=1.8):  # Much tighter
        time.sleep(random.uniform(min_sec, max_sec))

    def scrape_category(self, category_url, max_pages=100):
        """Original sequential walk via the 'next' button.
        Kept as-is for single-threaded use / fallback."""
        page_count = 0
        try:
            self.page.goto(
                category_url,
                wait_until="domcontentloaded",  # faster than "load"
                timeout=45000
            )

            self.human_delay(1.5, 3.0)  # Only initial delay

            self.page.wait_for_selector(self.PRODUCT_CARD_SELECTOR, timeout=12000)

            all_products = []

            while page_count < max_pages:
                page_count += 1
                print(f"\n=== Scraping Page {page_count} | URL: {self.page.url} ===")

                products = self.collect_product_links_fast()
                all_products.extend(products)

                print(f"Collected {len(products)} on this page | Total: {len(all_products)}")

                if not self.next_page_fast():
                    print("No more pages")
                    break

                self.human_delay(0.8, 1.6)  # Between pages

            return all_products

        except Exception as e:
            print(f"Category scrape error: {e}")
            self.page.screenshot(path=f"debug_page_{page_count}.png")
            raise

    def collect_product_links_fast(self):
        """Much faster using JavaScript evaluation"""
        script = """
        () => {
            const cards = document.querySelectorAll('div[data-component-type="s-search-result"]');
            const results = [];
            const seen = new Set();

            for (const card of cards) {
                const asin = card.getAttribute('data-asin');
                if (!asin || asin.length !== 10 || seen.has(asin)) continue;

                seen.add(asin);
                results.push({
                    asin: asin,
                    url: `https://www.amazon.com/dp/${asin}`
                });
            }
            return results;
        }
        """
        products = self.page.evaluate(script)
        # Update seen set
        for p in products:
            self.seen_asins.add(p['asin'])

        return products

    def next_page_fast(self, retries=2, retry_delay=1.5):
        """Faster pagination, with retries so a single slow/contended click
        (common when several worker browsers are hammering the network at
        once) doesn't get mistaken for 'no more pages'."""
        last_error = None
        for attempt in range(retries + 1):
            try:
                next_button = self.page.locator("a.s-pagination-next").first
                if not next_button.is_visible(timeout=4000):
                    last_error = "next button not visible"
                    raise RuntimeError(last_error)

                current_url = self.page.url
                next_button.click()

                # Wait for URL change + content
                self.page.wait_for_url(lambda url: url != current_url, timeout=10000)
                self.page.wait_for_selector(self.PRODUCT_CARD_SELECTOR, timeout=10000)

                return True
            except Exception as e:
                last_error = str(e)
                if attempt < retries:
                    print(f"  next_page_fast retry {attempt + 1}/{retries} "
                          f"after error: {last_error}")
                    self.human_delay(retry_delay, retry_delay + 1.0)
                    continue

        print(f"  next_page_fast giving up after {retries + 1} attempts: {last_error}")
        return False


# ---------------------------------------------------------------------------
# Parallel (parity-split) category scraping
# ---------------------------------------------------------------------------
# Each worker thread owns its own isolated browser/context/page (Playwright's
# sync API cannot be shared across threads) and is responsible for a fixed
# stride of pages: worker 1 -> pages 1,3,5,..., worker 2 -> pages 2,4,6,...
#
# IMPORTANT: Amazon's `page=N` query param is tied to a `qid`/`xpid` pair
# generated for that specific search session — hand-building a URL with a
# new page number but a stale/mismatched qid doesn't reliably land on a
# different page. So instead of guessing URLs, each worker performs a real
# search load (page 1) and then clicks Amazon's own "next page" link, which
# always carries a valid, current qid/xpid. A worker "catches up" to its
# assigned starting page with a few quick clicks, then strides forward by
# clicking Next `step` times between each collection. This is still
# parallel — the catch-up clicks happen concurrently across workers, in
# their own browsers — it's just real navigation instead of guessed URLs.

_LAUNCH_ARGS = [
    "--disable-blink-features=AutomationControlled",
    "--no-sandbox",
    "--disable-setuid-sandbox",
    "--disable-dev-shm-usage",
]

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _scrape_page_range(category_url, start_page, step, max_pages, thread_label, startup_delay=0.0):
    """Worker run in its own thread: owns its own playwright/browser/page.

    Loads the real search (page 1), clicks forward to reach `start_page`,
    collects, then clicks `step` more times between each subsequent
    collection. Stops as soon as a "next" click fails (end of pagination)
    or a page comes back with no product cards.
    """
    results = []

    # Stagger launches slightly so 5 Chrome instances don't all hit the
    # network/CPU at the exact same instant (this was causing spurious
    # next_page_fast timeouts under load, not real end-of-pagination).
    if startup_delay:
        time.sleep(startup_delay)

    with Stealth().use_sync(sync_playwright()) as p:
        browser = p.chromium.launch(
            channel="chrome",
            headless=True,
            args=_LAUNCH_ARGS,
        )
        context = browser.new_context(
            viewport={"width": 1918, "height": 1079},
            user_agent=_USER_AGENT,
            locale="en-US",
            timezone_id="America/New_York",
            color_scheme="light",
            device_scale_factor=1,
            has_touch=False,
            is_mobile=False,
        )
        page = context.new_page()
        block_unnecessary_resources(page)

        scraper = CategoryScraper(page)

        try:
            page.goto(category_url, wait_until="domcontentloaded", timeout=45000)
            scraper.human_delay(1.2, 2.5)
            page.wait_for_selector(CategoryScraper.PRODUCT_CARD_SELECTOR, timeout=12000)
        except Exception as e:
            print(f"[{thread_label}] initial load failed ({e})")
            browser.close()
            return results

        current_page = 1

        try:
            # Catch-up: click forward without collecting until we reach
            # this worker's assigned starting page.
            while current_page < start_page:
                if not scraper.next_page_fast():
                    print(f"[{thread_label}] ran out of pages during catch-up "
                          f"(reached page {current_page}, needed {start_page})")
                    page.screenshot(path=f"debug_{thread_label}_catchup_fail.png")
                    return results
                current_page += 1
                scraper.human_delay(0.4, 0.9)

            pages_scraped = 0
            while pages_scraped < max_pages:
                products = scraper.collect_product_links_fast()
                if not products:
                    print(f"[{thread_label}] page {current_page} empty, stopping")
                    break

                print(f"[{thread_label}] page {current_page}: {len(products)} products")
                results.extend(products)
                pages_scraped += 1

                # Stride forward by `step` clicks before the next collection.
                reached_next_target = True
                for _ in range(step):
                    if not scraper.next_page_fast():
                        reached_next_target = False
                        break
                    current_page += 1
                    scraper.human_delay(0.5, 1.1)

                if not reached_next_target:
                    print(f"[{thread_label}] no more pages after page {current_page}")
                    page.screenshot(path=f"debug_{thread_label}_stride_fail.png")
                    break
        finally:
            browser.close()

    return results


def scrape_category_parallel(category_url, max_pages_per_thread=50, num_workers=2):
    """Scrape a category search page using `num_workers` threads, splitting
    pages by stride (worker i handles pages i, i+num_workers, i+2*num_workers, ...).

    Each worker drives a fully independent browser instance, so this is
    real parallelism rather than concurrency on a single page/tab. Results
    from all workers are merged and de-duplicated by ASIN before returning.
    """
    with ThreadPoolExecutor(max_workers=num_workers) as executor:
        futures = [
            executor.submit(
                _scrape_page_range,
                category_url,
                start_page,
                num_workers,
                max_pages_per_thread,
                f"worker-{start_page}",
                (start_page - 1) * 0.8,  # stagger launches ~0.8s apart
            )
            for start_page in range(1, num_workers + 1)
        ]
        per_thread_results = [f.result() for f in futures]

    seen = set()
    deduped = []
    for thread_results in per_thread_results:
        for prod in thread_results:
            if prod["asin"] not in seen:
                seen.add(prod["asin"])
                deduped.append(prod)

    return deduped