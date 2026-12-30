"""Online barcode providers (#237): the only code that calls another server.

Privacy: a provider gets a barcode and a number of seconds, nothing else. So it
cannot send a household, an account or a place, because it never sees one. The
request has the barcode, the fixed field list, the User-Agent below and, only for
UPCitemdb and only if the operator has set one, our key.

Built on the standard library. It uses the server's proxy settings, verifies
certificates and never follows a redirect.
"""
from dataclasses import dataclass
import json
import re
from time import monotonic
from typing import Protocol
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

APP_NAME, APP_VERSION = "Comb", "0.1.0"
CONTACT_VARIABLE = "BOXTRACK_LOOKUP_CONTACT_URL"
DEFAULT_CONTACT_URL = "https://github.com/2myca/HomeInventory"
UPCITEMDB_KEY_VARIABLE = "BOXTRACK_UPCITEMDB_KEY"
MAX_ANSWER_BYTES = 512 * 1024
NAME_LENGTH, DETAIL_LENGTH = 200, 100  # as barcode_lookup_cache


@dataclass(frozen=True)
class Suggestion:
    """What prefills New item. The user confirms it; nothing is created from it."""
    name: str
    brand: str | None = None
    quantity: str | None = None


class ProviderError(Exception):
    """No usable answer. The reason is one of a few fixed words, never provider text."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class ProviderTimeout(ProviderError):
    def __init__(self):
        super().__init__("timeout")


class ProviderDeclined(ProviderError):
    """The provider works, but will not say whether it knows this code. It is no miss,
    because nobody has searched for it, and no reason to leave the provider alone."""

    def __init__(self):
        super().__init__("declined")


class BarcodeProvider(Protocol):
    """Add a provider by writing one of these and listing it in `default_providers`."""
    name: str  # in the response, in the OpenAPI enum and in the cache
    host: str  # for the operator's log
    limits: tuple[tuple[int, int], ...]  # (requests, seconds) it allows this whole server

    def look_up(self, code: str, seconds: float) -> Suggestion | None:
        """None only for an answer that is known to mean "searched, and not found", or
        for a product without a name: when every provider says so, it is stored for days.
        No answer in time is a ProviderTimeout, a code that the provider does not take is
        ProviderDeclined, and anything else, however friendly it looks, a ProviderError."""

    def attribution(self, code: str) -> dict | None:
        """What its licence asks to show next to a suggestion."""


def user_agent(environ) -> str:
    """Name, version and contact, as Open Food Facts asks for."""
    contact = environ.get(CONTACT_VARIABLE) or DEFAULT_CONTACT_URL
    # It becomes part of a header, and it is meant for a person to open.
    if len(contact) > 200 or not re.fullmatch(r"https://[!-'*-~]+", contact):
        raise ValueError(f"{CONTACT_VARIABLE} must be an https URL")
    return f"{APP_NAME}/{APP_VERSION} ({contact})"


def upcitemdb_key(environ) -> str | None:
    """The key of a paid plan, or None for the trial. The error never shows it."""
    key = environ.get(UPCITEMDB_KEY_VARIABLE) or None
    if key is not None and not re.fullmatch(r"[!-~]{1,200}", key):
        raise ValueError(f"{UPCITEMDB_KEY_VARIABLE} must be a key without spaces")
    return key


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        # So a redirect is an HTTPError, like any other unexpected status, and a key goes nowhere else.
        return None


class JsonClient:
    """One GET, answered with a status and a JSON object, or a ProviderError."""

    def __init__(self, agent: str):
        self._headers = {"User-Agent": agent, "Accept": "application/json"}
        self._opener = build_opener(_NoRedirect())

    def get(self, url: str, seconds: float, headers: dict | None = None) -> tuple[int, dict]:
        deadline = monotonic() + seconds
        try:
            try:
                response = self._opener.open(Request(url, headers={**self._headers, **(headers or {})}), timeout=seconds)
            except HTTPError as error:
                response = error  # a status such as 404 comes with a body too
            with response:
                status = response.status
                if status == 429:
                    raise ProviderError("limit")
                if status in (401, 403):
                    raise ProviderError("refused")
                if status not in (200, 400, 404):
                    raise ProviderError("status")
                body = self._read(response, deadline)
        except ProviderError:
            raise
        except TimeoutError:
            raise ProviderTimeout() from None
        except URLError as error:
            if isinstance(error.reason, TimeoutError):
                raise ProviderTimeout() from None
            raise ProviderError("network") from None
        except Exception:
            # Broken connections and broken HTTP. Never chained: the URL has the barcode.
            raise ProviderError("network") from None
        try:
            answer = json.loads(body)
        except (ValueError, RecursionError):
            answer = None
        if not isinstance(answer, dict):  # such as the page of a proxy or a hotel network
            raise ProviderError("answer")
        return status, answer

    @staticmethod
    def _read(response, deadline):
        """The socket's timeout starts again with every packet, so the total is checked here."""
        body = bytearray()
        while chunk := response.read1(65536):
            body += chunk
            if len(body) > MAX_ANSWER_BYTES:
                raise ProviderError("answer")
            if monotonic() > deadline:
                raise ProviderTimeout()
        return bytes(body)


def clean_text(value, limit: int) -> str | None:
    """Provider text is typed in by strangers: one line, no control characters, bounded."""
    if not isinstance(value, str):
        return None
    # A lone surrogate is valid JSON, but no database can store it.
    kept = "".join(" " if unicodedata.category(char) in ("Cc", "Cs", "Zl", "Zp") else char for char in value)
    return " ".join(kept.split())[:limit].rstrip() or None


def _id(value) -> str | None:
    """Open Food Facts names results and messages as {"id": ...}."""
    return value.get("id") if isinstance(value, dict) else None


class OpenFoodFacts:
    """https://openfoodfacts.github.io/documentation/docs/Product-Opener/api/ (API v3)

    The envelope is from the project's own server code and its expected test answers
    (openfoodfacts-server, APIProductRead.pm), because the documentation does not show it.
    """
    name, host = "openfoodfacts", "world.openfoodfacts.org"
    limits = ((15, 60),)  # for one address; it may block one that goes over

    def __init__(self, client: JsonClient, *, base: str = "https://world.openfoodfacts.org"):
        self._client, self._base = client, base

    def look_up(self, code, seconds):
        # The normalised form is also how Open Food Facts stores its codes.
        status, answer = self._client.get(
            f"{self._base}/api/v3/product/{code}?fields=product_name,generic_name,brands,quantity", seconds)
        result, product = _id(answer.get("result")), answer.get("product")
        if status == 404 and answer.get("status") == "failure":
            # In one of its other databases, such as cosmetics, which are not asked here.
            if result == "product_found_with_a_different_product_type":
                raise ProviderDeclined()
            if result == "product_not_found":
                errors = answer.get("errors")
                # A code that it cannot read gets the same result, with one more error.
                if isinstance(errors, list) and any(isinstance(error, dict) and _id(error.get("message")) == "invalid_code" for error in errors):
                    raise ProviderDeclined()
                return None
        if (status != 200 or result != "product_found" or not isinstance(product, dict)
                or answer.get("status") not in ("success", "success_with_warnings", "success_with_errors")):
            raise ProviderError("answer")
        name = clean_text(product.get("product_name"), NAME_LENGTH) or clean_text(product.get("generic_name"), NAME_LENGTH)
        if name is None:
            return None  # known, but there is nothing to suggest: the next provider may do better
        brands = product.get("brands")
        return Suggestion(name, clean_text(brands.split(",")[0], DETAIL_LENGTH) if isinstance(brands, str) else None,
                          clean_text(product.get("quantity"), DETAIL_LENGTH))

    def attribution(self, code):
        return {"text": "Contains information from Open Food Facts, which is made available under the "
                        "Open Database License (ODbL).",
                "url": f"https://world.openfoodfacts.org/product/{code}",
                "licenseUrl": "https://opendatacommons.org/licenses/odbl/1-0/"}


class UpcItemDb:
    """https://www.upcitemdb.com/wp/docs/main/development/ The trial plan needs no key.

    Not found is its success code with no items. Its 404 NOT_FOUND is documented as "no
    matched item was found or wrong endpoint path", so it may just as well mean that the
    address has changed, for every code.
    """
    name, host = "upcitemdb", "api.upcitemdb.com"
    limits = ((6, 60), (100, 24 * 60 * 60))  # the trial, for one address

    def __init__(self, client: JsonClient, *, key: str | None = None, base: str = "https://api.upcitemdb.com"):
        self._client, self._base, self._plan, self._headers = client, base, "trial", {}
        if key is not None:
            self._plan, self._headers = "v1", {"user_key": key, "key_type": "3scale"}
            self.limits = ((15, 30), (20_000, 24 * 60 * 60))  # DEV, the smaller paid plan

    def look_up(self, code, seconds):
        # It lists a product whose EAN starts with 0 under the 12-digit UPC.
        upc = code[1:] if len(code) == 13 and code[0] == "0" else code
        status, answer = self._client.get(f"{self._base}/prod/{self._plan}/lookup?upc={upc}", seconds, self._headers)
        result, items = answer.get("code"), answer.get("items")
        if result in ("EXCEED_LIMIT", "TOO_FAST"):
            raise ProviderError("limit")
        if (status, result) in ((400, "INVALID_UPC"), (404, "NOT_FOUND")):
            raise ProviderDeclined()
        if status != 200 or result != "OK" or not isinstance(items, list):
            raise ProviderError("answer")
        products = [item for item in items if isinstance(item, dict)]
        if items and not products:
            raise ProviderError("answer")
        for product in products:
            if name := clean_text(product.get("title"), NAME_LENGTH):
                return Suggestion(name, clean_text(product.get("brand"), DETAIL_LENGTH), clean_text(product.get("size"), DETAIL_LENGTH))
        return None

    def attribution(self, code):
        return None


def default_providers(environ) -> tuple[BarcodeProvider, ...]:
    """In the order in which they are asked. Nothing is sent before the first lookup."""
    client = JsonClient(user_agent(environ))
    return OpenFoodFacts(client), UpcItemDb(client, key=upcitemdb_key(environ))
