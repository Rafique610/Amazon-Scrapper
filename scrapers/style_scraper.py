import re
import json
import time
import random
from playwright.sync_api import Page


class StyleScraper:
    """Collects variant ASINs from the page, then visits each variant's own
    product page individually to pull its name and images — more reliable
    than parsing embedded JSON, since it reuses the same logic that already
    works for scraping a normal product page."""

    BASE_URL = "https://www.amazon.com"

    def __init__(self, page: Page):
        self.page = page

    def get_styles(self):
        """Returns: [{"name": "Black", "asin": "XXXX", "url": "...", "images": [...]}, ...]
        Returns [] if the product has no variations."""
        original_url = self.page.url
        variants = self._collect_variants()
        if not variants:
            return []

        original_asin = self._asin_from_url(original_url)
        styles = []

        for v in variants:
            asin = v["asin"]
            name = v["name"]
            if not asin:
                continue

            style_url = f"{self.BASE_URL}/dp/{asin}"

            if asin == original_asin:
                # already on this variant — no extra navigation needed
                images = self._get_main_images()
                resolved_name = name or self._get_page_title()
            else:
                images, resolved_name = self._visit_and_extract(style_url, fallback_name=name)

            styles.append({
                "name": resolved_name,
                "asin": asin,
                "url": style_url,
                "images": images,
            })

        # restore the original product page so downstream steps (reviews, etc.)
        # don't end up reading the last-visited variant by mistake
        if self.page.url != original_url:
            try:
                self.page.goto(original_url, wait_until="domcontentloaded", timeout=30000)
            except Exception as e:
                print(f"Could not restore original page after style scrape: {e}")

        return styles

    def _visit_and_extract(self, url, fallback_name=None):
        try:
            self.page.goto(url, wait_until="domcontentloaded", timeout=30000)
            time.sleep(random.uniform(1.0, 2.5))  # polite pacing between navigations
            images = self._get_main_images()
            name = fallback_name or self._get_page_title()
            return images, name
        except Exception as e:
            print(f"Failed to visit style page {url}: {e}")
            return [], fallback_name

    def _asin_from_url(self, url):
        match = re.search(r"/dp/([A-Z0-9]{10})", url)
        return match.group(1) if match else None

    def _get_page_title(self):
        try:
            return self.page.locator("#productTitle").inner_text(timeout=3000).strip()
        except Exception:
            return None

    def _get_main_images(self):
        try:
            main_img = self.page.locator("#imgTagWrapperId img, #landingImage").first
            raw = main_img.get_attribute("data-a-dynamic-image", timeout=5000)
            if raw:
                return list(json.loads(raw).keys())
        except Exception as e:
            print(f"Dynamic image data not found: {e}")

        try:
            thumbs = self.page.locator("#altImages img")
            return [thumbs.nth(i).get_attribute("src") for i in range(thumbs.count())
                    if thumbs.nth(i).get_attribute("src")]
        except Exception as e:
            print(f"Thumbnail images not found: {e}")
            return []

    def _collect_variants(self):
        """Checks legacy twister selectors first, falls back to the newer
        twister-plus layout if nothing matches."""
        variants = []
        seen_asins = set()

        legacy_dims = [
            ("color", "#variation_color_name li"),
            ("style", "#variation_style_name li"),
            ("pattern", "#variation_pattern_name li"),
            ("size", "#variation_size_name li"),
        ]
        for dimension, selector in legacy_dims:
            try:
                items = self.page.locator(selector)
                items.first.wait_for(state="attached", timeout=2000)
            except Exception:
                continue
            for i in range(items.count()):
                item = items.nth(i)
                asin = item.get_attribute("data-defaultasin") or item.get_attribute("data-asin")
                if not asin or asin in seen_asins:
                    continue
                seen_asins.add(asin)
                variants.append({"dimension": dimension, "name": self._extract_name(item), "asin": asin})

        if variants:
            return variants

        # twister-plus layout
        try:
            rows = self.page.locator("div[id^='inline-twister-row-']")
            row_count = rows.count()
        except Exception:
            row_count = 0

        for r in range(row_count):
            row = rows.nth(r)
            row_id = row.get_attribute("id") or ""
            dimension = row_id.replace("inline-twister-row-", "").replace("_name", "")
            items = row.locator("li[data-asin]")
            for i in range(items.count()):
                item = items.nth(i)
                asin = item.get_attribute("data-asin")
                if not asin or asin in seen_asins:
                    continue
                seen_asins.add(asin)
                variants.append({"dimension": dimension, "name": self._extract_name(item), "asin": asin})

        return variants

    def _extract_name(self, item):
        try:
            swatch = item.locator(".swatch-title-text-display").first
            if swatch.count() > 0:
                text = swatch.inner_text().strip()
                if text:
                    return text
        except Exception:
            pass
        try:
            title_attr = item.get_attribute("title")
            if title_attr:
                return title_attr
        except Exception:
            pass
        try:
            img = item.locator("img").first
            if img.count() > 0:
                alt = img.get_attribute("alt")
                if alt:
                    return alt
        except Exception:
            pass
        try:
            text = item.inner_text().strip()
            return text if text else None
        except Exception:
            return None