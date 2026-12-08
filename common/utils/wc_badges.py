"""
wc_badges.py — extract Change-Notice and Part numbers (with their environment)
out of Snow ticket free text (Work Notes / Additional Comments / Resolution
Notes), for the environment-badge feature shared by Search
(search/module/data_loader.py via search/module/wc_badge_extractor.py) and
RCA (report/module/services/references_service.py).

Change-Notice numbers appear in text as e.g. "DCN 125873WC", "SCN 125873WC",
"124672WC MCN", or a spelled-out form like "Design Change Notice 125873WC" /
"Software Change Notice 125873WC" — a <digits>WC token next to one of
SCN/DCN/MCN/SWCN (Service/Design/Manufacturing/Software Change Notice; see
dcn_analytics/module/utils/dcn_parsers.py for the same <digits>WC convention
on the structured column). All variants share one numbering scheme (always
ending "WC") and are captured/badged uniformly — the keyword only decides
whether it's a match, not how the result is labeled.
Part numbers appear either as a Windchill CAD object filename — a 4-9 digit
number, optionally followed by an underscore-separated description, then a
file extension (.PRT/.ASM/.DRW/.CATPART/.CATPRODUCT/.CATDRAWING, e.g.
"14680944.CATPart" or "24663700_TERMINAL_BOX_ROTATED.PRT") — or as a bare
5-9 digit number near a part-ish keyword (Part/Parts, Volvo Part,
VolvoServicePart, ServicePart, Gathering Part, Phantom Part, Configurable
Part, Option Part, End Item, Module, Model, EG Part, Volvo SW Part,
VolvoMfgPart, etc. — see _PART_KEYWORDS below), with no fixed prefix.
The extension form is checked first (unambiguous, no keyword needed);
bare-number mentions are only added for digit runs not already captured
via an extension match.
Digit runs immediately followed by "WC" are skipped so the same digits
aren't tagged as both a Change Notice and a part number.

Each match returns as "NUMBER|ENV" (env may be ""), mirroring the "ID|ENV"
convention already used by search/module/data_loader.py::_extract_azure_vpa.
"""
import re

from common.utils.windchill_env import normalize_env_label

_CN_KEYWORDS = (
    r"(?:Service\s+Change\s+Notice|Design\s+Change\s+Notice|"
    r"Manufacturing\s+Change\s+Notice|Software\s+Change\s+Notice|"
    r"SCN|DCN|MCN|SWCN)"
)

# The WC suffix is itself the canonical Change Notice identifier.  Requiring
# a nearby DCN/SCN/MCN label dropped terse work-note entries such as
# "Scenario 1: 132364WC" and plain lists containing "131260WC".
_DCN_RE = re.compile(r"\b(\d{4,7})\s*WC\b", re.IGNORECASE)

_PART_EXT_RE = re.compile(
    r"\b(\d{4,9})(?:_[A-Za-z0-9]+)*\.(PRT|ASM|DRW|PVZ|CATPART|CATPRODUCT|CATDRAWING)\b",
    re.IGNORECASE,
)

_PART_KEYWORDS = (
    r"(?:Volvo\s+Service\s+Part|VolvoServicePart|"
    r"Volvo\s+Mfg\s+Part|VolvoMfgPart|"
    r"Volvo\s+SW(?:\s+Part)?|VolvoSWPart|"
    r"Volvo\s+Part|VolvoPart|"
    r"Service\s+Part|ServicePart|"
    r"Gathering\s+Part|Phantom(?:\s+Part)?|"
    r"Configurable\s+Part|Option\s+Part|"
    r"EG\s+Part|End\s+Item|"
    r"Module|Model|Parts?)"
)

_PART_RE = re.compile(
    rf"\b{_PART_KEYWORDS}\b[^\d]{{0,25}}?(\d{{5,9}})\b(?!\s*WC\b)",
    re.IGNORECASE,
)

# Operational work notes also contain compact part lists such as
# "55125004 - DUV- 1st version in-work." without a Part/Module keyword.
_PART_LINE_RE = re.compile(r"(?m)^\s*(\d{5,9})\s*[-–—:]\s*[A-Za-z]", re.IGNORECASE)

# Same keyword-scan convention as search/module/data_loader.py::_ENV_TITLE_PATTERNS
# / _env_from_context, reused here so both DCN and Part-number badges detect
# environment the same way references and Azure user stories already do.
# More specific patterns (DevA/DevB/DevC/TestA/TestB) are listed before the
# generic DEV/TEST fallback so e.g. "DEVA" matches DevA, not plain DEV.
_ENV_CONTEXT_PATTERNS = [
    (re.compile(r"\bDEVA\b",                                                        re.IGNORECASE), "DevA"),
    (re.compile(r"\bDEVB\b",                                                        re.IGNORECASE), "DevB"),
    (re.compile(r"\bDEVC\b",                                                        re.IGNORECASE), "DevC"),
    (re.compile(r"\bDEVMA\b",                                                       re.IGNORECASE), "DevMA"),
    (re.compile(r"\bTESTA\b",                                                       re.IGNORECASE), "TestA"),
    (re.compile(r"\bTESTB\b",                                                       re.IGNORECASE), "TestB"),
    (re.compile(r"\bPROD(?:UCTION)?(?:\s+(?:server|env(?:ironment)?|instance))?\b", re.IGNORECASE), "PROD"),
    (re.compile(r"\bQA(?:\s+(?:server|env(?:ironment)?|instance))?\b",              re.IGNORECASE), "QA"),
    (re.compile(r"\bQB\b",                                                          re.IGNORECASE), "QB"),
    (re.compile(r"\bTEST(?:ING)?(?:\s+(?:server|env(?:ironment)?|instance))?\b",    re.IGNORECASE), "TEST"),
    (re.compile(r"\bUAT\b",                                                         re.IGNORECASE), "UAT"),
    # There is no plain "DEV" Windchill environment — only DevA/DevB/DevC/...
    # A generic "DEV" mention (no suffix letter) is treated as DevA.
    (re.compile(r"\bDEV\b(?:\s+(?:server|env(?:ironment)?|instance))?",             re.IGNORECASE), "DevA"),
    (re.compile(r"\bWC13\b",                                                        re.IGNORECASE), "WC13"),
    (re.compile(r"\bMBM\b",                                                         re.IGNORECASE), "MBM"),
    (re.compile(r"\bSTAGE\b",                                                       re.IGNORECASE), "STAGE"),
]


def _env_from_context(text: str) -> str:
    """Scan surrounding note text for an environment keyword. Returns the
    canonical (normalize_env_label'd) label, or "" if none found."""
    for pat, label in _ENV_CONTEXT_PATTERNS:
        if pat.search(text):
            return normalize_env_label(label)
    return ""


def _context_window(combined: str, start: int, end: int, radius: int = 400) -> str:
    return combined[max(0, start - radius): end + 150]


def extract_dcn_numbers(combined: str) -> list:
    """Return deduped ['NUMBERWC|ENV', ...] for Change-Notice mentions
    (SCN/DCN/MCN/SWCN, abbreviated or spelled out) in combined Work Notes /
    Additional Comments / Resolution Notes text. All variants are captured
    and returned uniformly (no per-type label)."""
    results = []
    seen = set()
    for m in _DCN_RE.finditer(combined or ""):
        digits = m.group(1)
        if not digits:
            continue
        number = f"{digits}WC"
        ctx = _context_window(combined, m.start(), m.end())
        env = _env_from_context(ctx)
        existing = next((index for index, value in enumerate(results) if value.partition("|")[0] == number), None)
        if existing is None:
            seen.add(number)
            results.append(f"{number}|{env}")
        elif env and not results[existing].partition("|")[2]:
            results[existing] = f"{number}|{env}"
    return results


def extract_part_numbers(combined: str) -> list:
    """Return deduped ['NUMBER|ENV', ...] for Part-number mentions in
    combined Work Notes / Additional Comments / Resolution Notes text.
    NUMBER includes the CAD file extension when one was found, and — for
    filenames like "24663700_TERMINAL_BOX_ROTATED.PRT" — the full
    underscore-separated description in between, not just the leading
    digits and extension. This takes priority over a bare-number match for
    the same digits."""
    results = []
    seen_digits = set()

    for m in _PART_EXT_RE.finditer(combined or ""):
        digits = m.group(1)
        if digits in seen_digits:
            continue
        seen_digits.add(digits)
        number = m.group(0)
        ctx = _context_window(combined, m.start(), m.end())
        env = _env_from_context(ctx)
        results.append(f"{number}|{env}")

    for m in _PART_RE.finditer(combined or ""):
        digits = m.group(1)
        if not digits or digits in seen_digits:
            continue
        seen_digits.add(digits)
        ctx = _context_window(combined, m.start(), m.end())
        env = _env_from_context(ctx)
        results.append(f"{digits}|{env}")

    for m in _PART_LINE_RE.finditer(combined or ""):
        digits = m.group(1)
        if not digits or digits in seen_digits:
            continue
        seen_digits.add(digits)
        ctx = _context_window(combined, m.start(), m.end())
        env = _env_from_context(ctx)
        results.append(f"{digits}|{env}")

    return results
