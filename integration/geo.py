"""State codes per ISO 3166-2:IN (PDF §3, §5).

WS-1 TODO before data freeze: verify every code below against the ISO Online Browsing
Platform (iso.org/obp). ISO has revised several Indian codes since 2017; the codes most
likely to have changed are listed in ALIASES so that older source files still map.
"""
from __future__ import annotations

STATES: dict[str, str] = {
    "IN-AN": "Andaman and Nicobar Islands",
    "IN-AP": "Andhra Pradesh",
    "IN-AR": "Arunachal Pradesh",
    "IN-AS": "Assam",
    "IN-BR": "Bihar",
    "IN-CH": "Chandigarh",
    "IN-CT": "Chhattisgarh",
    "IN-DH": "Dadra and Nagar Haveli and Daman and Diu",
    "IN-DL": "Delhi",
    "IN-GA": "Goa",
    "IN-GJ": "Gujarat",
    "IN-HR": "Haryana",
    "IN-HP": "Himachal Pradesh",
    "IN-JK": "Jammu and Kashmir",
    "IN-JH": "Jharkhand",
    "IN-KA": "Karnataka",
    "IN-KL": "Kerala",
    "IN-LA": "Ladakh",
    "IN-LD": "Lakshadweep",
    "IN-MP": "Madhya Pradesh",
    "IN-MH": "Maharashtra",
    "IN-MN": "Manipur",
    "IN-ML": "Meghalaya",
    "IN-MZ": "Mizoram",
    "IN-NL": "Nagaland",
    "IN-OD": "Odisha",
    "IN-PY": "Puducherry",
    "IN-PB": "Punjab",
    "IN-RJ": "Rajasthan",
    "IN-SK": "Sikkim",
    "IN-TN": "Tamil Nadu",
    "IN-TG": "Telangana",
    "IN-TR": "Tripura",
    "IN-UP": "Uttar Pradesh",
    "IN-UK": "Uttarakhand",
    "IN-WB": "West Bengal",
}

# Old or alternative codes found in source files -> canonical code above.
ALIASES: dict[str, str] = {
    "IN-CG": "IN-CT",
    "IN-OR": "IN-OD",
    "IN-TS": "IN-TG",
    "IN-UT": "IN-UK",
    "IN-UA": "IN-UK",
    "IN-DN": "IN-DH",
    "IN-DD": "IN-DH",
}

NON_STATE = {"IN", "GLO", "RoW"}  # national, global, rest-of-world (proxies)

_BY_NAME = {v.lower(): k for k, v in STATES.items()}
_BY_NAME.update({
    "orissa": "IN-OD",
    "nct of delhi": "IN-DL",
    "pondicherry": "IN-PY",
    "uttaranchal": "IN-UK",
    "dadra and nagar haveli": "IN-DH",
    "daman and diu": "IN-DH",
    "all india": "IN",
    "india": "IN",
    # spellings used in the CEA CO2 Baseline Database (v22 'Data' sheet)
    "chattisgarh": "IN-CT",
    "himachal": "IN-HP",
    "arunachal": "IN-AR",
    "jammu and kashmir": "IN-JK",
    "andaman and nicobar": "IN-AN",
    "telengana": "IN-TG",
})


def _key(name: str) -> str:
    return " ".join(name.lower().replace("&", " and ").split())


class GeoError(ValueError):
    pass


def normalise(code_or_name: str) -> str:
    """Return the canonical code for an ISO code, legacy code or state name."""
    s = code_or_name.strip()
    if s in NON_STATE or s in STATES:
        return s
    up = s.upper()
    if up in STATES:
        return up
    if up in ALIASES:
        return ALIASES[up]
    if _key(s) in _BY_NAME:
        return _BY_NAME[_key(s)]
    raise GeoError(f"unknown state or region: {code_or_name!r}")
