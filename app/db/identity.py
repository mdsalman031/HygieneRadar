import hashlib
import re
import unicodedata


def restaurant_identity_key(
    name: str,
    address: str,
    city: str,
    branch_name: str = "",
    state: str = "",
    country: str = "",
) -> str:
    parts = (name, branch_name, address, city, state, country)
    normalized = []
    for part in parts:
        value = unicodedata.normalize("NFKC", part or "").casefold()
        normalized.append(" ".join(re.findall(r"[a-z0-9]+", value)))
    return hashlib.sha256("\x1f".join(normalized).encode("utf-8")).hexdigest()
