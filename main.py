from playwright.sync_api import sync_playwright
from playwright_stealth import Stealth  # pip install playwright-stealth

from scrapers.category_scraper import CategoryScraper
from scrapers.product_scraper import ProductScraper
from scrapers.style_scraper import StyleScraper
from scrapers.review_scraper import ReviewScraper
from utils.json_writer import save_json
import time
import random


PRINTERS_URL = "https://www.amazon.com/s?i=specialty-aps&bbn=16225007011&rh=n%3A16225007011%2Cn%3A172635&ref=nav_em__nav_desktop_sa_intl_printers_0_2_7_11"
SCANNERS_URL = "https://www.amazon.com/s?i=specialty-aps&bbn=16225007011&rh=n%3A16225007011%2Cn%3A172584&ref=nav_em__nav_desktop_sa_intl_scanners_0_2_7_12"
DATA_STORAGE_URL = "https://www.amazon.com/s?i=specialty-aps&bbn=16225007011&rh=n%3A16225007011%2Cn%3A1292110011&ref=nav_em__nav_desktop_sa_intl_data_storage_0_2_7_5"


def human_delay(min_sec=0.8, max_sec=2.5):
    """Random human-like delay"""
    time.sleep(random.uniform(min_sec, max_sec))


def main():
    with Stealth().use_sync(sync_playwright()) as p:  # Apply stealth automatically
        browser = p.chromium.launch(
            headless=False,
            args=[
                '--no-sandbox',
                '--disable-blink-features=AutomationControlled',
                '--disable-features=IsolateOrigins,site-per-process',
            ]
        )
        
        context = browser.new_context(
            viewport={"width": 1920, "height": 1080},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            locale="en-US",
            timezone_id="America/New_York",
        )
        
        page = context.new_page()
        
        # Optional: Add extra evasion
        page.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
        """)

        page.on("close", lambda: print("⚠️  Page was closed unexpectedly"))
        page.on("crash", lambda: print("⚠️  Page crashed"))

        category_scraper = CategoryScraper(page)
        product_scraper = ProductScraper(page)
        style_scraper = StyleScraper(page)
        review_scraper = ReviewScraper(page)

        print("Amazon scraper started")
        
        # Step 1: get product list from category page
        print("Navigating to printers category...")
        try:
            products = category_scraper.scrape_category(PRINTERS_URL)
        except Exception as e:
            print(f"Category scrape failed: {e}")
            browser.close()
            return
            
        save_json("data/urls.json",products)

        print(f"Saved {len(products)} products to data/urls.json")

        page.screenshot(path="debug_failure.png")
        
        # Step 2: take just the first 5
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