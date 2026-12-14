"""What the API says to people when something cannot be done (docs/api_conventions.md, "Messages").

One voice everywhere: sentence case, a full stop, plain words, and what to do next. No Python, SQL, file paths,
assumption codes or internal field names in `detail`; the request id in every error body is how a report is matched
to the log. Modules with their own well-kept sentences (api/account.py, api/admin.py, api/settings.py) keep them
beside their code; the sentences shared by several modules, and the ones for the older routes, are here.

Two helpers bring the words of other layers into this voice:

  plain(text)   a message from the data layers (ingestion/, curation/): known ones are reworded, the rest get a
                capital letter and a full stop, and lose assumption codes and file paths;
  engine(text)  a refusal from the calculation engine (engine/): known ones are reworded; anything that reads
                like a program's own error ("invalid literal for int()") becomes "Some values are not valid.".
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------- shared
INVALID = "Some values are not valid."
NOT_JSON = "The request body is not valid JSON."
SEND_OBJECT = "Send the values as a JSON object."

# ---------------------------------------------------------------- signing in and roles (api/auth.py)
SIGN_IN_TO_ADD = "Sign in with an account that can add data."
GUEST_CANNOT_ADD = "A guest cannot add data. Sign in with an account that has Read & write access."
READ_ONLY_CANNOT_ADD = "Your account has Read-only access. Ask an admin for Read & write access to add data."
SIGN_IN_AS_ADMIN = "Sign in as an admin to do this."
GUEST_NOT_ADMIN = "Only an admin can do this. Sign in with an admin account."
ADMIN_ONLY = "Only an admin can do this. Ask an admin if you need it done."
BAD_EMAIL = "Enter a valid email address."
PASSWORD_TOO_LONG = "The password is too long. Use at most 256 characters."
EMAIL_TAKEN = "An account with this email already exists. Sign in instead."
TOO_MANY_SIGN_INS = "Too many failed sign-ins. Try again in 15 minutes."
WRONG_SIGN_IN = "Email or password is not right."
GOOGLE_REFUSED = "Google did not accept this sign-in. Try again, or sign in with your email."
GOOGLE_OFF = "Google sign-in is not set up on this site. Sign in with your email instead."
VAULT_EDITORS_ONLY = "Only editors and admins can see the supplier vault's averages."
GOOGLE_OTHER_ACCOUNT = "This email's account is linked to a different Google account. Sign in with that one."
GOOGLE_NO_CREDENTIAL = "Google did not send a sign-in. Try the Google button again."
NOT_RECORDABLE = "This sign-in cannot be recorded on a submission or decision. Sign in with your own account."


def password_short(n: int) -> str:
    return f"The password needs at least {n} characters."


# ---------------------------------------------------------------- data and files (api/routers/*)
NO_DOCUMENT = "There is no document with that name."
NO_EXCHANGE = "That value was not found. It may have been removed in a newer release."
NO_PROCESS = "That process was not found. Check the id, or find it with the search."
NO_SOURCE = "That source was not found in the source register."
SOURCE_REQUIRED = "Choose the source to sign off."
SYNTHETIC_SOURCE = "This source holds synthetic values, and synthetic values are never approved."
NO_TEMPLATE = "There is no template with that name. Choose process, bom or grid."
NO_RUN = "There is no recorded extraction run with that name."

# ---------------------------------------------------------------- the calculator (api/routers/engine.py)
VEHICLE_AND_SCENARIO = "Choose a vehicle and fill in the scenario."
ALTERNATIVES = "Send two to four alternatives, each with a label, a vehicle and a scenario."
METRIC_AND_YEAR = "Choose what to show on the map and a year."
YEAR_WHOLE = "The year must be a whole number, such as 2030."

# ---------------------------------------------------------------- contributions and review
TEMPLATE_KIND = "Choose the kind of template: process, bom or grid."
TEMPLATE_OBJECT = "Send the filled template as a JSON object."
SEND_KIND_AND_PAYLOAD = "Send the kind of template and the filled template."
ATTACH_TEMPLATE = "Attach the filled template (.xlsx or .json)."
ATTACH_AS_FORM = "Attach the filled template (.xlsx or .json) as a form upload."
SEND_SIZE = "Send the file with its size (a Content-Length header)."
DECISION = "Choose approve or reject."
DQ_SCORE = "The data-quality score must be a number from 1 (best) to 5 (worst)."
NOTE_TEXT = "The note must be text."
VERSION_NOTES_TEXT = "The version and the notes must be text."
VAULT_KEY = "Choose the aggregate to send."
REVIEW_DECISION = "Choose a decision: approve, reject or re_extract."
ENTITY_PERIOD = "Choose the company and the reporting year."


def already_sent(sid: int) -> str:
    return (f"This company and year were already sent as submission {sid}, which is still open. "
            "Reject that submission in Add data to send the values again.")


def template_too_large(mb: int) -> str:
    return f"The template is larger than {mb} MB. Send a smaller one."


def file_too_large(mb: int) -> str:
    return f"The file is larger than {mb} MB. Send a smaller one."


def template_unreadable(why: str) -> str:
    return f"The template could not be read. {plain(why)}"


def vault_missing(keys: list[str]) -> str:
    return "Fill in " + _join([_FIELD_WORDS.get(k, k.replace("_", " ")) for k in keys]) + "."


def _join(words: list[str]) -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


_FIELD_WORDS = {"contributor": "the contributor", "product": "the product", "product_unit": "the product unit",
                "metric": "the metric", "value": "the value", "year": "the year"}

# ---------------------------------------------------------------- rewording other layers
_A_CODE = re.compile(r"\s*\((?:[^()]*\b(?:A-[A-Z0-9]+-\d+|PDF [^)]*|[\w./-]+\.(?:csv|py|json|md|sql))\b[^()]*)\)")
_CLI = re.compile(r"\s*(?:;|:)?\s*(?:apply|run)[^`]*`[^`]+`")

# (pattern, replacement): data-layer messages people meet in the app, said plainly
_KNOWN: list[tuple[re.Pattern, str]] = [
    (re.compile(r"^submission \d+ not found$"), "That submission was not found."),
    (re.compile(r"^no review item \d+$"), "That review item was not found."),
    (re.compile(r"^no vault aggregate "), "That aggregate was not found."),
    (re.compile(r"^no approved values for "), "There are no approved values for that company and year yet."),
    (re.compile(r"^submission \d+ is (\w+): only 'checks_passed' can be decided$"),
     "Only a submission whose checks passed can be decided. This one is \\1."),
    (re.compile(r"^item \d+ is (\w+): only pending items can be decided$"),
     "Only a waiting item can be decided. This one is \\1."),
    (re.compile(r"^the reviewer must be a different person from the submitter"),
     "The reviewer must be a different person from the submitter. Ask another admin to decide."),
    (re.compile(r"^nothing to release: no approved submissions$"),
     "There is nothing to release yet: no submission is approved."),
    (re.compile(r"^release (.+) exists$"), "Release \\1 already exists. Choose another version."),
    (re.compile(r"^already approved in another submission: (.+)$"),
     "These are already approved in another submission: \\1."),
    (re.compile(r"^source (.+) is not in (?:the source register \(data/sources\.csv\)|data/sources\.csv)$"),
     "Source \\1 is not in the source register."),
    (re.compile(r"^kind must be one of "), TEMPLATE_KIND),
    (re.compile(r"^the template must be a JSON object$"), TEMPLATE_OBJECT),
    (re.compile(r"^upload a \.xlsx or \.json filled template$"), "Upload a filled template as .xlsx or .json."),
    (re.compile(r"^value must be a positive number$"), "The value must be a number above zero."),
    (re.compile(r"^contributor name is required$"), "Fill in the contributor's name."),
    (re.compile(r"^metric must be one of (.+)$"), "Choose a metric from the list."),
    (re.compile(r"^product_unit must be one of (.+)$"), "Choose a product unit from the list."),
    (re.compile(r"^unknown product flow "), "Choose a product from the catalogue."),
    (re.compile(r"^aggregate .+ is withheld: (.+)$"),
     "This aggregate is withheld to protect the contributors: \\1."),
    (re.compile(r"^decision must be one of "), REVIEW_DECISION),
    (re.compile(r"^set the data-quality pedigree"),
     ("Set the data-quality pedigree: reliability, completeness, temporal, geographic and technological, each "
     "from 1 (best) to 5.")),
    (re.compile(r"^flagged value: write a note"), "This value was flagged. Write a note saying why it is approved."),
    (re.compile(r"^failed checks cannot be approved"), ("A value that failed its checks cannot be approved. Reject "
                                                       "it or send it back for re-extraction.")),
    (re.compile(r"^assign a data-quality score"), "Give a data-quality score from 1 (best) to 5 (worst)."),
    (re.compile(r"^data-quality score must be between"), DQ_SCORE),
]


def _sentence(text: str) -> str:
    t = " ".join(text.split()).strip()
    if not t:
        return INVALID
    t = t[0].upper() + t[1:]
    return t if t[-1] in ".!?" else t + "."


def plain(text: object) -> str:
    """A message of the data layers in the API's voice (see the module notes)."""
    t = " ".join(str(text or "").split()).strip()
    if t.startswith(("'", '"')) and t.endswith(("'", '"')) and len(t) > 1:      # str(KeyError('x')) quotes it
        t = t[1:-1]
    for pat, out in _KNOWN:
        if pat.search(t):
            return pat.sub(out, t) if "\\" in out else out
    t = _CLI.sub("", _A_CODE.sub("", t)).strip()
    if _PROGRAM.search(t):
        return INVALID
    return _sentence(t)


# ---------------------------------------------------------------- the engine's refusals
_PROGRAM = re.compile(r"invalid literal for|could not convert|unhashable|object is not|not supported between|"
                      r"NoneType|positional argument|keyword argument|object has no attribute|out of range for|"
                      r"\bdtype\b|Traceback|math domain|has no len|must be real number|not subscriptable|"
                      r"is not iterable|can't multiply|unsupported operand|\bint\(\)|\bfloat\(\)")

_REPR = re.compile(r"'[^' ]*'|\[|\{|\b[a-z]+_[a-z_]+\b")             # quoted values, lists, code names

_SCENARIO_WORDS = {"state": "the state", "purchase_year": "the purchase year"}

_ENGINE: list[tuple[re.Pattern, str]] = [
    (re.compile(r"^scenario\.(\w+) is required$"), ""),                          # handled below
    (re.compile(r"^n_runs must be in"), "The number of runs must be a whole number from 1 to 10,000."),
    (re.compile(r"^eol_mode must be"), "Choose cutoff or cff for the end-of-life method."),
    (re.compile(r"^method must be 'cutoff' or 'cff'$"), "Choose cutoff or cff for the end-of-life method."),
    (re.compile(r"^cell_origin must be one of|^unknown cell_origin"),
     ("Choose where the battery cells come from: imported cells, cells assembled in India from imported materials, "
     "or cells made in India (2030).")),
    (re.compile(r"^recycled_content must be between 0 and 1$"), "Recycled content must be between 0 and 1."),
    (re.compile(r"^unknown charging profile"), "Choose a charging profile from the list."),
    (re.compile(r"^unknown chemistry"), "Choose a battery chemistry from the list."),
    (re.compile(r"^end-of-life option must be one of"), "Choose an end-of-life option from the list."),
    (re.compile(r"^lifetime_years must be positive$"), "The lifetime in years must be more than zero."),
    (re.compile(r"^profile length must equal lifetime_years$"),
     "The yearly distances must cover every year of the lifetime."),
    (re.compile(r"battery_kwh required for|needs a vehicle with a traction battery"),
     "This vehicle has no traction battery, so it cannot be counted per kWh. Choose per km or per vehicle."),
    (re.compile(r"^no grid factors? for "), ("There are no grid factors for that state and year. Choose a state "
                                            "and a year from the lists.")),
    (re.compile(r": no grid factor for years "), ("There are no grid factors for every year of this lifetime. "
                                                 "Choose an earlier purchase year or a shorter lifetime.")),
    (re.compile(r"powertrain .+ has no fuel pathway yet"), "This vehicle's fuel is not in the model yet."),
    (re.compile(r"^no component (.+) in (.+)$"), "That vehicle has no part with that name."),
    (re.compile(r"^vehicle .+ not found$"), "That vehicle was not found. Choose one from the list."),
    (re.compile(r"^bio_energy_share must be in"), "The bio-energy share must be between 0 and 1."),
    (re.compile(r"^lambda must be in"), "The share must be between 0 and 1."),
    # build-your-own vehicle (engine/vehicle.build, A-V-14..17)
    (re.compile(r"^bom_overrides must be a non-empty list$"), "Send the changes to the vehicle as a list."),
    (re.compile(r"^bom_overrides: at most \d+ items$"), "Change at most 100 materials at a time."),
    (re.compile(r"^bom_overrides\[\d+\]: component, material and mass_kg are required$"),
     "Each change needs a component, a material and a mass in kg."),
    (re.compile(r"^bom_overrides\[\d+\]: unknown component "), "Choose a component from the list."),
    (re.compile(r"^bom_overrides\[\d+\]: .+ is not a material in the database$"), "Choose a material from the list."),
    (re.compile(r"^bom_overrides\[\d+\]: mass_kg must be a number >= 0$"), "Enter a mass of 0 kg or more."),
    (re.compile(r"^bom_overrides\[\d+\]: cathode materials go only in battery-pack"),
     "Cathode materials can only go in the battery pack."),
    (re.compile(r"^bom_overrides\[\d+\]: .+ is given twice$"),
     "Each material in a component can be changed only once."),
    (re.compile(r"^bom_overrides leave .+ a battery has one cathode chemistry"),
     "A battery has one cathode chemistry. Set the other cathode material to 0 to change the chemistry."),
    (re.compile(r"^bom_overrides change the mass by "),
     "The changes move the vehicle's mass by more than 30% of its kerb mass. Keep the total change within 30%."),
]


def engine(text: object) -> str:
    """A refusal of the calculation engine in the API's voice (see the module notes)."""
    t = " ".join(str(text or "").split()).strip()
    if t.startswith(("'", '"')) and t.endswith(("'", '"')) and len(t) > 1:
        t = t[1:-1]
    m = re.match(r"^scenario\.(\w+) is required$", t)
    if m:
        return f"Fill in {_SCENARIO_WORDS.get(m.group(1), m.group(1).replace('_', ' '))}."
    for pat, out in _ENGINE[1:]:
        if pat.search(t):
            return out
    if not t or _PROGRAM.search(t) or not t[0].isupper() or _REPR.search(t):
        return INVALID
    return _sentence(_A_CODE.sub("", t))
