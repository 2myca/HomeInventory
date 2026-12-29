"""Currency codes for the household default currency (#251).

The code only prefills a new money entry. It is never a fact about an amount
that was recorded or imported: every stored amount keeps its own currency.
"""
import re

DEFAULT_CURRENCY = "CAD"

# ISO 4217 list one as published on 2026-09-17, without what nobody pays with:
# funds and units of account (BOV, CHE, CHW, CLF, COU, MXV, USN, UYI, UYW, XAD,
# XBA-XBD, XDR, XSU, XUA), metals (XAG, XAU, XPD, XPT), XTS and XXX.
# https://www.six-group.com/dam/download/financial-information/data-center/iso-currrency/lists/list-one.xml
# Both local OpenAPI files list the same codes; a unit test compares them.
ACTIVE_CURRENCIES = frozenset("""
    AED AFN ALL AMD AOA ARS AUD AWG AZN BAM BBD BDT BHD BIF BMD BND BOB BRL BSD BTN BWP BYN BZD
    CAD CDF CHF CLP CNY COP CRC CUP CVE CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS
    GIP GMD GNF GTQ GYD HKD HNL HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KPW
    KRW KWD KYD KZT LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MYR
    MZN NAD NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN PYG QAR RON RSD RUB RWF SAR SBD SCR
    SDG SEK SGD SHP SLE SOS SRD SSP STN SVC SYP SZL THB TJS TMT TND TOP TRY TTD TWD TZS UAH UGX
    USD UYU UZS VED VES VND VUV WST XAF XCD XCG XOF XPF YER ZAR ZMW ZWG
""".split())

# The 21 members of the euro area since 1 January 2026.
_EURO_AREA = "AT BE BG CY DE EE ES FI FR GR HR IE IT LT LU LV MT NL PT SI SK".split()
_CURRENCY_BY_REGION = {
    "CA": "CAD", "US": "USD", "GB": "GBP", "AU": "AUD", "NZ": "NZD", "JP": "JPY", "CH": "CHF", "MX": "MXN",
    **dict.fromkeys(_EURO_AREA, "EUR"),
}


def require_currency(value) -> str:
    """An active code exactly as given: no trimming and no change of case."""
    if not isinstance(value, str) or value not in ACTIVE_CURRENCIES:
        raise ValueError("An active ISO 4217 currency code is required")
    return value


def is_currency_format(value) -> bool:
    """What the database accepts. A code that was active when saved stays readable."""
    return isinstance(value, str) and re.fullmatch(r"[A-Z]{3}", value) is not None


def currency_for_region(region) -> str:
    """The first default currency for a creator's ISO 3166 region, such as "CA".

    For creating a household in the app later; nothing calls it yet. Anything
    missing or unknown is CAD. Callers must not store the region.
    """
    return _CURRENCY_BY_REGION.get(region, DEFAULT_CURRENCY) if isinstance(region, str) else DEFAULT_CURRENCY
