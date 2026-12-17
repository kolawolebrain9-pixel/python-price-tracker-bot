"""Multi-strategy universal price extractor with multi-currency parsing."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import re
from typing import Any
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup, FeatureNotFound
import httpx

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

CURRENCY_SYMBOLS = {
    "$": "USD",
    "€": "EUR",
    "£": "GBP",
    "₦": "NGN",
    "¥": "JPY",
    "₹": "INR",
    "C$": "CAD",
    "A$": "AUD",
}

COMMON_PRICE_SELECTORS = [
    ".a-price .a-offscreen",
    "#priceblock_ourprice",
    "#priceblock_dealprice",
    ".x-price-primary span",
    "[itemprop='price']",
    "[data-price]",
    ".product-price",
    ".price-current",
    ".sale-price",
    ".price .amount",
    ".price",
]


@dataclass
class ExtractedProduct:
    url: str
    title: str
    price: float
    currency: str = "USD"
    in_stock: bool = True
    image_url: str = ""
    strategy: str = "unknown"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def validate_url(url: str) -> str:
    clean = url.strip()
    parsed = urlparse(clean)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Product URL must start with http:// or https://.")
    return clean


def parse_price_text(raw: str, default_currency: str = "USD") -> tuple[float, str] | None:
    """Parse prices across formats like '$1,299.99', '€49,95', '₦85,000', 'NGN 120,500.00'."""
    if not raw:
        return None
    text = " ".join(str(raw).split())
    currency = default_currency

    code_match = re.search(r"\b(USD|EUR|GBP|NGN|CAD|AUD|JPY|INR)\b", text, re.IGNORECASE)
    if code_match:
        currency = code_match.group(1).upper()
    else:
        for sym, code in CURRENCY_SYMBOLS.items():
            if sym in text:
                currency = code
                break

    num_match = re.search(r"(\d[\d,.\s]*\d|\d+)", text)
    if not num_match:
        return None
    num_str = num_match.group(1).replace(" ", "")

    # Disambiguate US (1,234.56) vs EU (1.234,56) decimal separators
    if "," in num_str and "." in num_str:
        if num_str.rfind(",") > num_str.rfind("."):
            num_str = num_str.replace(".", "").replace(",", ".")
        else:
            num_str = num_str.replace(",", "")
    elif "," in num_str:
        parts = num_str.split(",")
        if len(parts[-1]) == 2 and len(parts) == 2:
            num_str = num_str.replace(",", ".")
        else:
            num_str = num_str.replace(",", "")

    try:
        val = float(num_str)
    except ValueError:
        return None
    if val <= 0:
        return None
    return round(val, 2), currency


def _iter_jsonld_objects(data: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    if isinstance(data, dict):
        found.append(data)
        if "@graph" in data and isinstance(data["@graph"], list):
            for item in data["@graph"]:
                found.extend(_iter_jsonld_objects(item))
    elif isinstance(data, list):
        for item in data:
            found.extend(_iter_jsonld_objects(item))
    return found


def _extract_from_jsonld(soup: BeautifulSoup, page_url: str) -> ExtractedProduct | None:
    for script in soup.find_all("script", type="application/ld+json"):
        raw = script.string or script.get_text()
        if not raw:
            continue
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            continue
        for obj in _iter_jsonld_objects(parsed):
            obj_type = obj.get("@type")
            types = obj_type if isinstance(obj_type, list) else [obj_type]
            if not any(str(t).lower() == "product" for t in types):
                continue

            offers = obj.get("offers")
            offer_list = offers if isinstance(offers, list) else ([offers] if isinstance(offers, dict) else [])
            for offer in offer_list:
                if not isinstance(offer, dict):
                    continue
                raw_price = offer.get("price") or offer.get("lowPrice")
                currency = str(offer.get("priceCurrency") or "USD").upper()
                if raw_price is None:
                    continue
                parsed_p = parse_price_text(str(raw_price), default_currency=currency)
                if not parsed_p:
                    continue
                price_val, curr = parsed_p
                avail = str(offer.get("availability", "")).lower()
                in_stock = "outofstock" not in avail and "soldout" not in avail

                img = obj.get("image", "")
                if isinstance(img, list):
                    img = img[0] if img else ""
                if isinstance(img, dict):
                    img = img.get("url", "")
                img_url = urljoin(page_url, str(img)) if img else ""

                title = str(obj.get("name") or "").strip()
                if not title and soup.title:
                    title = soup.title.get_text(strip=True)

                return ExtractedProduct(
                    url=page_url,
                    title=title or page_url,
                    price=price_val,
                    currency=curr,
                    in_stock=in_stock,
                    image_url=img_url,
                    strategy="json-ld",
                )
    return None


def _extract_from_meta(soup: BeautifulSoup, page_url: str) -> ExtractedProduct | None:
    price_val: float | None = None
    currency = "USD"
    title = ""
    image_url = ""

    for meta in soup.find_all("meta"):
        prop = (meta.get("property") or meta.get("name") or "").lower()
        content = (meta.get("content") or "").strip()
        if not content:
            continue
        if prop in ("og:price:amount", "product:price:amount", "twitter:data1"):
            parsed = parse_price_text(content, default_currency=currency)
            if parsed:
                price_val, currency = parsed
        elif prop in ("og:price:currency", "product:price:currency"):
            currency = content.upper()
        elif prop == "og:title" and not title:
            title = content
        elif prop == "og:image" and not image_url:
            image_url = urljoin(page_url, content)

    if price_val is None:
        return None
    if not title and soup.title:
        title = soup.title.get_text(strip=True)
    return ExtractedProduct(
        url=page_url,
        title=title or page_url,
        price=price_val,
        currency=currency,
        in_stock=True,
        image_url=image_url,
        strategy="meta-tags",
    )


def extract_product_from_html(
    html_text: str,
    page_url: str,
    *,
    custom_selector: str = "",
) -> ExtractedProduct:
    """Extract product price, title, currency, and availability from HTML using cascading strategies."""
    try:
        soup = BeautifulSoup(html_text, "lxml")
    except FeatureNotFound:
        soup = BeautifulSoup(html_text, "html.parser")
    page_title = soup.title.get_text(strip=True) if soup.title else page_url
    og_img_tag = soup.find("meta", property="og:image")
    og_img = urljoin(page_url, og_img_tag["content"]) if og_img_tag and og_img_tag.get("content") else ""

    # Strategy 1: Explicit user CSS selector
    if custom_selector.strip():
        el = soup.select_one(custom_selector.strip())
        if not el:
            raise ValueError(f"Custom CSS selector '{custom_selector}' matched no element.")
        raw = el.get("content") or el.get("data-price") or el.get_text(" ", strip=True)
        parsed = parse_price_text(str(raw))
        if not parsed:
            raise ValueError(f"Could not parse a numeric price from '{raw}'.")
        return ExtractedProduct(
            url=page_url,
            title=page_title,
            price=parsed[0],
            currency=parsed[1],
            in_stock=True,
            image_url=og_img,
            strategy=f"css:{custom_selector.strip()}",
        )

    # Strategy 2: Schema.org JSON-LD
    ld_res = _extract_from_jsonld(soup, page_url)
    if ld_res:
        return ld_res

    # Strategy 3: Open Graph / Product meta tags
    meta_res = _extract_from_meta(soup, page_url)
    if meta_res:
        return meta_res

    # Strategy 4: Common e-commerce CSS selectors
    for sel in COMMON_PRICE_SELECTORS:
        el = soup.select_one(sel)
        if not el:
            continue
        raw = el.get("content") or el.get("data-price") or el.get_text(" ", strip=True)
        parsed = parse_price_text(str(raw))
        if parsed:
            return ExtractedProduct(
                url=page_url,
                title=page_title,
                price=parsed[0],
                currency=parsed[1],
                in_stock=True,
                image_url=og_img,
                strategy=f"selector:{sel}",
            )

    raise ValueError(
        "Could not automatically detect a price on this page. "
        "Try providing a custom CSS selector for the price element."
    )


def fetch_product_price(
    url: str,
    *,
    custom_selector: str = "",
    timeout: float = 15.0,
) -> ExtractedProduct:
    clean_url = validate_url(url)
    host = (urlparse(clean_url).hostname or "").lower()

    if host not in ("127.0.0.1", "localhost", "::1"):
        try:
            from curl_cffi import requests as cffi_requests  # type: ignore[import-not-found]

            resp = cffi_requests.get(
                clean_url,
                impersonate="chrome",
                headers=DEFAULT_HEADERS,
                timeout=timeout,
            )
            resp.raise_for_status()
            return extract_product_from_html(
                resp.text, str(resp.url), custom_selector=custom_selector
            )
        except ImportError:
            pass

    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        resp = client.get(clean_url, headers=DEFAULT_HEADERS)
        resp.raise_for_status()
        return extract_product_from_html(
            resp.text, str(resp.url), custom_selector=custom_selector
        )
