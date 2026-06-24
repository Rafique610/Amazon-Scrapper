import re
from urllib.parse import urlparse


def extract_asin(url):
    """
    Extract ASIN from Amazon URL.
    """

    match = re.search(r"/dp/([A-Z0-9]{10})", url)

    if match:
        return match.group(1)

    return None


def clean_text(text):
    if not text:
        return ""

    return " ".join(text.split())


def build_product_record(
    asin,
    url,
    category=""
):
    return {
        "asin": asin,
        "url": url,
        "category": category
    }


def safe_get(dictionary, key, default=""):
    return dictionary.get(key, default)


def is_amazon_product_url(url):
    return "/dp/" in url


def remove_query_parameters(url):
    parsed = urlparse(url)

    return (
        f"{parsed.scheme}://"
        f"{parsed.netloc}"
        f"{parsed.path}"
    )