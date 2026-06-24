import re
from playwright.sync_api import Page
import json

class ProductScraper:

    def __init__(self, page: Page):
        self.page = page

    def scrape_product(self, product_url, asin=None):
        try:
            print(f"→ Scraping product: {asin or 'N/A'}")
            
            self.page.goto(product_url, 
                          wait_until="domcontentloaded", 
                          timeout=60000)

            # Minimal wait - just enough for basic rendering
            self.page.wait_for_selector(
                "#productTitle",
                timeout=15000
            )

            return {
                "asin": asin or self._extract_asin_from_url(product_url),
                "url": product_url,
                "title": self.get_title(),
                "price": self.get_price(),
                "stock": self.get_stock(),
                "shipping": self.get_shipping(),
                "description": self.get_description(),
                "specifications": self.get_specifications(),
                "images": self.get_images(),
            }
            
        except Exception as e:
            print(f"❌ Failed to scrape product {asin or product_url}: {e}")
            try:
                self.page.screenshot(path=f"debug_product_fail_{asin or 'unknown'}.png")
            except Exception:
                pass
            return {
                "asin": asin or self._extract_asin_from_url(product_url),
                "url": product_url,
                "error": str(e)
            }

    def _extract_asin_from_url(self, url):
        match = re.search(r'/dp/([A-Z0-9]{10})', url)
        return match.group(1) if match else None

    def get_title(self):
        try:
            self.page.wait_for_selector("#productTitle, #title", timeout=8000)
            title = self.page.locator("#productTitle, #title").first.inner_text().strip()
            return title if title else None
        except Exception as e:
            print(f"Title not found: {e}")
            return None

    def get_price(self):
        """Returns {'amount': ..., 'currency': ...}"""
        selectors = [
            "#corePrice_feature_div .a-price:not(.a-text-price) .a-offscreen",
            ".priceToPay .a-offscreen",
            "#priceblock_dealprice .a-offscreen",
            "#priceblock_ourprice .a-offscreen",
            "#corePriceDisplay_desktop_feature_div .a-offscreen",
            "span.a-price .a-offscreen",
        ]

        text = self._first_matching_text(selectors)
        if not text:
            return {"amount": None, "currency": None}

        amount, currency = self._parse_price(text)
        return {"amount": amount, "currency": currency or "$"}

    def _first_matching_text(self, selectors):
        for selector in selectors:
            try:
                locator = self.page.locator(selector).first
                if locator.count() > 0:
                    text = locator.inner_text(timeout=5000).strip()
                    if text and any(char.isdigit() for char in text):
                        return text
            except:
                continue
        return None

    def _parse_price(self, text):
        """'$129.99' -> ('129.99', '$')"""
        match = re.search(r"([^\d]*)([\d,]+\.?\d*)", text)
        if not match:
            return None, None
        currency = match.group(1).strip() or "$"
        amount = match.group(2).replace(",", "")
        return amount, currency

    def get_stock(self):
        try:
            locator = self.page.locator("#availability .a-declarative, #availability").first
            locator.wait_for(state="attached", timeout=5000)
            availability_text = locator.inner_text().strip()
            if not availability_text:
                return None
            lowered = availability_text.lower()
            if "in stock" in lowered:
                return "In Stock"
            elif "out of stock" in lowered or "unavailable" in lowered:
                return "Out of Stock"
            return availability_text
        except Exception as e:
            print(f"Stock not found: {e}")
            return None            

    def get_shipping(self):
        try:
            locator = self.page.locator(
                "#deliveryMessageMirId .a-declarative, #deliveryMessageMirId, #mir-layout-DELIVERY_BLOCK"
            ).first
            locator.wait_for(state="attached", timeout=5000)
            shipping_text = locator.inner_text().strip()
            return shipping_text if shipping_text else None
        except Exception as e:
            print(f"Shipping not found: {e}")
            return None    

    def get_description(self):
        result = {"bullets": [], "text": None}

        try:
            bullet_locator = self.page.locator("#feature-bullets ul li span.a-list-item")
            count = bullet_locator.count()
            bullets = []
            for i in range(count):
                text = bullet_locator.nth(i).inner_text().strip()
                if text:
                    bullets.append(text)
            result["bullets"] = bullets
        except Exception as e:
            print(f"Bullets not found: {e}")

        # Legacy plain-text description block
        try:
            desc_locator = self.page.locator("#productDescription").first
            if desc_locator.count() > 0:
                text = desc_locator.inner_text(timeout=5000).strip()
                result["text"] = text if text else None
        except Exception as e:
            print(f"Description text not found: {e}")

        return result

    def get_specifications(self):
        """Returns a flat dict of spec name -> value, merged from whichever
        of Amazon's several table/list formats are present on this listing."""
        specs = {}

        # Format 1: classic key/value tables (Technical Details / Additional Info)
        table_selectors = [
            "#productDetails_techSpec_section_1 tr",
            "#productDetails_detailBullets_sections1 tr",
            "table.prodDetTable tr",
        ]
        for selector in table_selectors:
            try:
                rows = self.page.locator(selector)
                for i in range(rows.count()):
                    row = rows.nth(i)
                    key = row.locator("th").first
                    val = row.locator("td").first
                    if key.count() > 0 and val.count() > 0:
                        k = key.inner_text().strip().rstrip(":")
                        v = val.inner_text().strip()
                        if k and v:
                            specs[k] = v
            except Exception as e:
                print(f"Spec table '{selector}' not found: {e}")

        # Format 2: newer "detail bullets" list (label/value separated by ':' in spans)
        try:
            bullets = self.page.locator("#detailBullets_feature_div li")
            for i in range(bullets.count()):
                text = bullets.nth(i).inner_text().strip()
                if ":" in text:
                    k, v = text.split(":", 1)
                    k, v = k.strip(), v.strip()
                    if k and v:
                        specs.setdefault(k, v)
        except Exception as e:
            print(f"Detail bullets not found: {e}")

        return specs

    def get_images(self):
        """Returns a list of full-resolution image URLs, pulled from the
        data-a-dynamic-image JSON attribute rather than the (low-res) thumbnail src."""
        try:
            main_img = self.page.locator("#imgTagWrapperId img, #landingImage").first
            raw = main_img.get_attribute("data-a-dynamic-image", timeout=5000)
            if raw:
                image_map = json.loads(raw)  # {url: [width, height], ...}
                return list(image_map.keys())
        except Exception as e:
            print(f"Dynamic image data not found: {e}")

        # Fallback: thumbnail strip src attributes (lower resolution, better than nothing)
        try:
            thumbs = self.page.locator("#altImages img")
            urls = []
            for i in range(thumbs.count()):
                src = thumbs.nth(i).get_attribute("src")
                if src:
                    urls.append(src)
            return urls
        except Exception as e:
            print(f"Thumbnail images not found: {e}")
            return []