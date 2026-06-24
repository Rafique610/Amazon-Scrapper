import re
import json
from playwright.sync_api import Page


class StyleScraper:
    """Builds a unified list of product style/variant entries, each with
    its own ASIN, product URL, and image set."""

    BASE_URL = "https://www.amazon.com"

    def __init__(self, page: Page):
        self.page = page

    def get_styles(self):
        """Returns: [{"name": "Black", "asin": "XXXX", "url": "...", "images": [...]}, ...]
        Returns [] if the product has no variations."""
        variants = self._collect_variants()
        if not variants:
            return []

        images_by_name = self._extract_color_images_from_script()
        if not images_by_name:
            images_by_name = self._extract_color_images_from_dom()

        styles = []
        for v in variants:
            name = v["name"]
            asin = v["asin"]
            images = images_by_name.get(name, []) if name else []

            styles.append({
                "name": name,
                "asin": asin,
                "url": f"{self.BASE_URL}/dp/{asin}" if asin else None,
                "images": images,
            })

        return styles

    def _collect_variants(self):
        """Reads variation list items across color/size/style/pattern dimensions.
        Prioritizes 'color' since that's the dimension Amazon ties images to."""
        dimension_selectors = [
            ("color", "#variation_color_name li"),
            ("style", "#variation_style_name li"),
            ("pattern", "#variation_pattern_name li"),
            ("size", "#variation_size_name li"),
        ]

        variants = []
        seen_asins = set()

        for dimension, selector in dimension_selectors:
            try:
                items = self.page.locator(selector)
                items.first.wait_for(state="attached", timeout=3000)
            except Exception:
                continue  # this dimension isn't present — not an error

            count = items.count()
            for i in range(count):
                item = items.nth(i)
                asin = item.get_attribute("data-defaultasin") or item.get_attribute("data-asin")

                if asin and asin in seen_asins:
                    continue  # same variant surfaced under another dimension's list

                name = item.get_attribute("title")
                if not name and item.locator("img").count() > 0:
                    name = item.locator("img").first.get_attribute("alt")
                if not name:
                    try:
                        name = item.inner_text().strip() or None
                    except Exception:
                        name = None

                if asin:
                    seen_asins.add(asin)

                variants.append({"dimension": dimension, "name": name, "asin": asin})

        return variants

    def _extract_color_images_from_script(self):
        """Pulls Amazon's embedded colorImages JSON (full-res, keyed by style name)."""
        try:
            html = self.page.content()
        except Exception as e:
            print(f"Could not read page content: {e}")
            return {}

        match = re.search(r"['\"]colorImages['\"]\s*:\s*(\{.*?\})\s*,\s*['\"]colorToAsin['\"]", html, re.DOTALL)
        if not match:
            return {}

        raw = match.group(1)
        try:
            data = json.loads(raw.replace("'", '"'))
        except Exception as e:
            print(f"Failed to parse colorImages JSON: {e}")
            return {}

        result = {}
        for style_name, entries in data.items():
            urls = []
            for entry in entries:
                url = entry.get("hiRes") or entry.get("large") or entry.get("thumb")
                if url:
                    urls.append(url)
            if urls:
                result[style_name] = urls
        return result

    def _extract_color_images_from_dom(self):
        """Fallback: lower-res swatch thumbnails, keyed by alt text."""
        result = {}
        try:
            swatches = self.page.locator("#variation_color_name li img")
            count = swatches.count()
            for i in range(count):
                img = swatches.nth(i)
                src = img.get_attribute("src")
                alt = img.get_attribute("alt")
                if src and alt:
                    result.setdefault(alt, []).append(src)
        except Exception as e:
            print(f"DOM fallback for style images failed: {e}")
        return result