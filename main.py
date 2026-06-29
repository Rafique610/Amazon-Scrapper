from playwright.sync_api import sync_playwright
from playwright_stealth import Stealth  # pip install playwright-stealth

from scrapers.category_scraper import scrape_category_parallel
from scrapers.product_scraper import ProductScraper
from scrapers.style_scraper import StyleScraper
from scrapers.review_scraper import ReviewScraper
from utils.json_writer import save_json
from utils.network_filter import block_unnecessary_resources
import time
import random


PRINTERS_URL = "https://www.amazon.com/s?i=specialty-aps&bbn=16225007011&rh=n%3A16225007011%2Cn%3A172635&ref=nav_em__nav_desktop_sa_intl_printers_0_2_7_11"
#SCANNERS_URL = "https://www.amazon.com/s?i=specialty-aps&bbn=16225007011&rh=n%3A16225007011%2Cn%3A172584&ref=nav_em__nav_desktop_sa_intl_scanners_0_2_7_12"
#DATA_STORAGE_URL = "https://www.amazon.com/s?i=specialty-aps&bbn=16225007011&rh=n%3A16225007011%2Cn%3A1292110011&ref=nav_em__nav_desktop_sa_intl_data_storage_0_2_7_5"

# Number of parallel browser workers used to split category pagination.
# Each worker is a full Chrome instance (own browser + context + page),
# so this is real CPU/network parallelism, not just async waiting —
# memory/CPU cost scales directly with this number.
# With 5 workers, pages are split by stride-5: worker 1 -> 1,6,11,...,
# worker 2 -> 2,7,12,..., worker 3 -> 3,8,13,..., worker 4 -> 4,9,14,...,
# worker 5 -> 5,10,15,...
CATEGORY_SCRAPE_WORKERS = 6


def human_delay(min_sec=0.8, max_sec=2.5):
    """Random human-like delay"""
    time.sleep(random.uniform(min_sec, max_sec))


def main():
    print("Amazon scraper started")

    # Step 1: get product list from category page.
    # Pages are split by parity/stride across CATEGORY_SCRAPE_WORKERS threads
    # (worker 1 -> pages 1,3,5,..., worker 2 -> pages 2,4,6,...), each driving
    # its own isolated browser. This replaces the sequential "click next"
    # walk with direct &page=N navigation, which is what makes the threads
    # independent of each other.
    print("Navigating to printers category...")
    try:
        products = scrape_category_parallel(
            PRINTERS_URL,
            max_pages_per_thread=50,
            num_workers=CATEGORY_SCRAPE_WORKERS,
        )
    except Exception as e:
        print(f"Category scrape failed: {e}")
        return

    save_json("data/urls.json", products)
    print(f"Saved {len(products)} products to data/urls.json")

    # Step 2: take just the first 5, scrape full detail pages.
    # Left single-threaded for now in a single browser session, since detail
    # scraping (product + styles + reviews per page) wasn't part of this pass.
    with Stealth().use_sync(sync_playwright()) as p:  # Apply stealth automatically
        browser = p.chromium.launch(
            channel="chrome",
            headless=True,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-dev-shm-usage",
            ]
        )

        context = browser.new_context(
            viewport={"width": 1366, "height": 720},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            locale="en-US",
            timezone_id="America/New_York",

            color_scheme="light",

            device_scale_factor=1,

            has_touch=False,

            is_mobile=False,
        )

        page = context.new_page()
        block_unnecessary_resources(page)

        page.on("close", lambda: print("⚠️  Page was closed unexpectedly"))
        page.on("crash", lambda: print("⚠️  Page crashed"))

        product_scraper = ProductScraper(page)
        style_scraper = StyleScraper(page)
        review_scraper = ReviewScraper(page)

        subset = products[:5]
        print(f"Scraping details for first {len(subset)} products...")

        detailed_results = []
        for entry in subset:
            print(f"Scraping {entry['asin']}...")
            try:
                data = product_scraper.scrape_product(entry["url"], entry["asin"])

                # Styles are read from whatever page scrape_product just navigated to
                data["styles"] = style_scraper.get_styles()  # only this call now

                # Reviews — page is already on this product's detail page
                review_locators = review_scraper.get_visible_reviews()
                data["reviews"] = [review_scraper.parse_review(r) for r in review_locators]
                print(f"  → {len(data['reviews'])} featured reviews found")

                detailed_results.append(data)
                print(data)
            except Exception as e:
                print(f"Failed on {entry['asin']}: {e}")

            human_delay(1.5, 3.5)

        save_json("data/products.json", detailed_results)
        print(f"Saved {len(detailed_results)} detailed products to data/products.json")

        input("Press Enter to close the browser...")
        browser.close()


if __name__ == "__main__":
    main()