import re
import unicodedata


COLOR_CODES = {
    "black": "BLK",
    "blue": "BLU",
    "brown": "BRN",
    "gold": "GLD",
    "gray": "GRY",
    "grey": "GRY",
    "green": "GRN",
    "orange": "ORG",
    "pink": "PNK",
    "purple": "PUR",
    "red": "RED",
    "silver": "SLV",
    "white": "WHT",
    "yellow": "YLW",
}

QUALIFIER_CODES = {
    "air": "A",
    "lite": "L",
    "max": "M",
    "mini": "MN",
    "plus": "PL",
    "pro": "P",
    "ultra": "U",
}

CAPACITY_PATTERN = re.compile(r"^(?P<amount>\d+(?:\.\d+)?)(?P<unit>MB|GB|TB)$", re.IGNORECASE)
CAMEL_BOUNDARY_PATTERN = re.compile(r"[A-Z]")
TOKEN_PATTERN = re.compile(r"[A-Za-z]+|\d+(?:\.\d+)?(?:MB|GB|TB)?|[A-Za-z]+\d+[A-Za-z0-9]*")
SKU_SEPARATOR_PATTERN = re.compile(r"[^A-Z0-9]+")


def _ascii(value: str) -> str:
    return (
        unicodedata.normalize("NFKD", value or "")
        .encode("ascii", "ignore")
        .decode("ascii")
    )


def normalize_sku(value: str) -> str:
    """Return a stable, uppercase SKU with single hyphen separators."""
    normalized = SKU_SEPARATOR_PATTERN.sub("-", _ascii(value).strip().upper())
    return normalized.strip("-")


def _word_code(token: str, *, first: bool) -> str:
    lower = token.casefold()
    if lower in QUALIFIER_CODES:
        return QUALIFIER_CODES[lower]
    if token.isdigit():
        return token
    if any(character.isdigit() for character in token):
        return token.upper()[:8]

    camel_initials = token[:1] + "".join(CAMEL_BOUNDARY_PATTERN.findall(token[1:]))
    if len(camel_initials) > 1:
        return camel_initials.upper()
    if first:
        return token[:6].upper() if len(token) <= 6 else token[:3].upper()
    return token[:1].upper()


def suggest_sku(product_name: str) -> str:
    """
    Build a short deterministic product-variant SKU.

    Capacity and common colour words become readable variant segments. The
    function intentionally does not add suffixes for database conflicts.
    """
    tokens = TOKEN_PATTERN.findall(_ascii(product_name).strip())
    if not tokens:
        return ""

    capacity_code = ""
    color_code = ""
    base_tokens: list[str] = []

    for token in tokens:
        capacity_match = CAPACITY_PATTERN.fullmatch(token)
        if capacity_match and not capacity_code:
            amount = capacity_match.group("amount")
            if "." in amount:
                amount = amount.rstrip("0").rstrip(".")
            unit = capacity_match.group("unit").upper()
            capacity_code = amount if unit == "GB" else f"{amount}{unit[:1]}"
            continue

        mapped_color = COLOR_CODES.get(token.casefold())
        if mapped_color and not color_code:
            color_code = mapped_color
            continue

        base_tokens.append(token)

    if not base_tokens:
        base_tokens = tokens[:1]

    base_code = "".join(
        _word_code(token, first=index == 0)
        for index, token in enumerate(base_tokens)
    )[:24]
    segments = [base_code]
    if capacity_code:
        segments.append(capacity_code[:12])
    if color_code:
        segments.append(color_code)

    return normalize_sku("-".join(segment for segment in segments if segment))[:64]
