import re
from playwright.sync_api import Page


class ReviewScraper:

    REVIEW_SELECTOR = "div[data-hook='review'], div[data-hook='reviewContainer']"

    def __init__(self, page: Page):
        self.page = page

    def get_visible_reviews(self):
        """Returns locators for whatever featured reviews are present on the
        current product page. Amazon limits unauthenticated pages to a small
        set of featured reviews (typically 3-8) — this does not paginate."""
        try:
            self.page.locator(self.REVIEW_SELECTOR).first.wait_for(state="attached", timeout=8000)
        except Exception:
            return []  # no reviews rendered/available for this product

        reviews = self.page.locator(self.REVIEW_SELECTOR)
        return [reviews.nth(i) for i in range(reviews.count())]

    def parse_review(self, review):

        def safe_text(selector):
            try:
                locator = review.locator(selector).first
                if locator.count() > 0:
                    return locator.inner_text().strip()
            except Exception:
                pass
            return None

        # Review ID lives directly on the container's id attribute
        try:
            review_id = review.get_attribute("id")
        except Exception:
            review_id = None

        reviewer = safe_text(".a-profile-name")

        rating_text = safe_text("[data-hook='review-star-rating'] .a-icon-alt")
        rating = self._parse_rating(rating_text)

        title = safe_text("[data-hook='review-title']")
        date = safe_text("[data-hook='review-date']")

        try:
            verified = review.locator("[data-hook='avp-badge']").count() > 0
        except Exception:
            verified = False

        # Color/size line — Amazon labels this "format-strip"
        variation = safe_text("[data-hook='format-strip']")

        review_text = safe_text("[data-hook='review-body']")

        return {
            "review_id": review_id,
            "reviewer": reviewer,
            "rating": rating,
            "rating_text": rating_text,
            "title": title,
            "date": date,
            "verified_purchase": verified,
            "variation": variation,
            "review_text": review_text,
        }

    def _parse_rating(self, text):
        """'5.0 out of 5 stars' -> 5.0"""
        if not text:
            return None
        match = re.search(r"([\d.]+)", text)
        return float(match.group(1)) if match else None