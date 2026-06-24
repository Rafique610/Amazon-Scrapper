from playwright.sync_api import Page
import time
import random

class CategoryScraper:
    BASE_URL = "https://www.amazon.com"
    PRODUCT_CARD_SELECTOR = '.s-main-slot > div[data-component-type="s-search-result"]'  # More reliable
    # Alternative: '.s-main-slot .s-result-item'

    def __init__(self, page: Page):
        self.page = page
        self.seen_asins = set()

    def human_delay(self, min_sec=1.0, max_sec=3.0):
        time.sleep(random.uniform(min_sec, max_sec))

    def scrape_category(self, category_url):
        try:
            print(f"Going to {category_url}")
            self.page.goto(category_url, wait_until="domcontentloaded", timeout=60000)
            self.human_delay(2, 4)
            self.page.wait_for_selector(self.PRODUCT_CARD_SELECTOR, timeout=15000)
            print("Product selector found")
            all_products = []
            max_pages = 3  # Limit to avoid infinite loops during testing
            page_count = 0
            while page_count < max_pages:

                products = self.collect_product_links()
                all_products.extend(products)
                page_count += 1
                print(f"\n=== Scraping Page {page_count} ===")
                print(self.page.url)
                
                print(f"Total collected: {len(all_products)}")

                if not self.next_page():
                    break

            return all_products
        except Exception as e:
            print(f"Navigation/Wait failed: {e}")
            self.page.screenshot(path="debug_on_failure.png")
            raise
            

    def collect_product_links(self):
        """Extract ASIN + URL, deduped"""
        products = []
        
        cards = self.page.locator(self.PRODUCT_CARD_SELECTOR)

        for card in cards.all():
            asin = card.get_attribute("data-asin")
            if not asin or len(asin) != 10 or asin in self.seen_asins:
                continue
            
            self.seen_asins.add(asin)
            products.append({
                "asin": asin,
                "url": f"{self.BASE_URL}/dp/{asin}"
            })

        print(f"Collected {len(products)} unique products")
        return products
    
    def next_page(self):

        next_button = self.page.locator("a.s-pagination-next")

        if next_button.count() == 0:
            print("No next page found")
            return False

        current_url = self.page.url

        next_button.click()

        self.page.wait_for_url(
            lambda url: url != current_url,
            timeout=15000
        )
        
        self.page.wait_for_selector(
            self.PRODUCT_CARD_SELECTOR,
            timeout=15000
        )

        self.human_delay(2, 4)

        print(f"Moved to {self.page.url}")

        return True
