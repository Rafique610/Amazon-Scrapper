from playwright.sync_api import Page


class ReviewScraper:

    def __init__(self, page: Page):
        self.page = page

    def get_visible_reviews(self):
        pass

    def parse_review(self, review_element):
        pass