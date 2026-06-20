"""
Categorization layer — assigns a spending category from merchant name +
raw OCR text using keyword rules.

Trade-off note (same theme as parser.py): a real production system would
likely use embeddings or an LLM call for open-vocabulary merchant
categorization (new merchants appear constantly). Keyword rules are the
zero-cost, zero-dependency choice appropriate for this demo, with a clear
upgrade path documented in README "What I'd improve."
"""

CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "Food & Dining": [
        "swiggy", "zomato", "restaurant", "cafe", "food", "dominos", "pizza",
        "kitchen", "bakery", "starbucks", "mcdonald", "kfc", "biryani", "dhaba",
        "hotel", "eatery", "burger",
    ],
    "Groceries": [
        "bigbasket", "blinkit", "zepto", "grofers", "dmart", "grocery",
        "supermarket", "kirana", "instamart", "reliance fresh", "more retail",
    ],
    "Transport": [
        "uber", "ola", "rapido", "metro", "irctc", "indian railways", "petrol",
        "fuel", "parking", "toll", "fastag", "auto", "cab",
    ],
    "Shopping": [
        "amazon", "flipkart", "myntra", "ajio", "meesho", "nykaa", "mall",
        "store", "mart", "shop", "retail",
    ],
    "Bills & Utilities": [
        "electricity", "recharge", "airtel", "jio", "vodafone", "vi ", "bsnl",
        "broadband", "wifi", "gas bill", "water bill", "dth", "postpaid",
    ],
    "Entertainment": [
        "netflix", "hotstar", "prime video", "spotify", "bookmyshow", "pvr",
        "inox", "movie", "cinema", "gaming", "spotify",
    ],
    "Healthcare": [
        "pharmacy", "apollo", "medplus", "hospital", "clinic", "doctor",
        "medical", "diagnostic", "1mg", "pharmeasy",
    ],
    "Rent & Housing": [
        "rent", "landlord", "housing society", "maintenance",
    ],
    "Transfer": [
        "self transfer", "to self", "savings account",
    ],
}

DEFAULT_CATEGORY = "Other"


def categorize(merchant: str | None, raw_text: str) -> str:
    """Returns the category whose matched keyword is the longest (most
    specific) match found. Checking merchant name takes priority over the
    full OCR text (higher precision, less noise).

    Specificity-by-length matters here: "Swiggy Instamart" should resolve
    to Groceries (via "instamart", 9 chars) not Food & Dining (via
    "swiggy", 6 chars) — picking the longest matched keyword across all
    categories approximates "most specific wins" without needing a
    priority-ordered category list to maintain by hand.
    """
    haystack_merchant = (merchant or "").lower()
    haystack_full = raw_text.lower()

    def best_match(haystack: str) -> tuple[str, int] | None:
        best: tuple[str, int] | None = None
        for category, keywords in CATEGORY_KEYWORDS.items():
            for kw in keywords:
                if kw in haystack and (best is None or len(kw) > best[1]):
                    best = (category, len(kw))
        return best

    match = best_match(haystack_merchant)
    if match:
        return match[0]

    match = best_match(haystack_full)
    if match:
        return match[0]

    return DEFAULT_CATEGORY
