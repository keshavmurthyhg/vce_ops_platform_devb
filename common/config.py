# =====================================================
#  OPS PLATFORM — CENTRAL CONFIG
# =====================================================
#
#  Data Source Switches
#  --------------------
#  Set USE_*_API = True  → live API call
#  Set USE_*_API = False → local Excel/CSV file
#
#  ServiceNow and PTC are off by default because
#  corporate firewall blocks direct API access.
#  Flip to True when access is granted.
#
#  Azure is on by default — PAT auth works fine.
# =====================================================

ENV = "DEVB"
import os

# python-dotenv loads credentials from a .env file.
# Install with: pip install python-dotenv
# Without it the app still works — env vars must be
# set manually (or hardcoded below for local dev).
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # dotenv not installed — env vars set manually

# python-dotenv loads secrets; data/company_config.json (see Account tab in
# Settings) holds non-secret per-company overrides — URLs, usernames,
# org/project names. Restart the app after changing it (values below are
# bound by name at each consumer module's own import time).
from common.utils.company_config import load_company_config
_company = load_company_config()

# ─────────────────────────────────────────────
#  DATA SOURCE TOGGLES
# ─────────────────────────────────────────────

USE_SNOW_API  = False   # True = live SNOW REST API
USE_AZURE_API = True    # True = live Azure DevOps API  ← working
USE_PTC_API   = False   # True = live PTC REST API

# ─────────────────────────────────────────────
#  SERVICENOW
#  When USE_SNOW_API = True, these are used.
#  Auth: Basic (username + password)
# ─────────────────────────────────────────────

SNOW_INSTANCE  = _company.get("SNOW_INSTANCE", "https://volvoitsm.service-now.com/")
SNOW_USERNAME  = _company.get("SNOW_USERNAME", "keshavamurthy.hg@consultant.volvo.com")
SNOW_PASSWORD  = os.getenv("SNOW_PASSWORD")

# ─────────────────────────────────────────────
#  AZURE DEVOPS
#  When USE_AZURE_API = True, these are used.
#  Auth: Personal Access Token (PAT)
# ─────────────────────────────────────────────

AZURE_ORG      = _company.get("AZURE_ORG", "VolvoGroup-DVP")
AZURE_PROJECT  = _company.get("AZURE_PROJECT", "VCEWindchillPLM")
AZURE_PAT      = os.getenv("AZURE_PAT")

# ─────────────────────────────────────────────
#  PTC
#  When USE_PTC_API = True, these are used.
#  Auth: Basic (username + password / API key)
# ─────────────────────────────────────────────

PTC_BASE_URL   = _company.get("PTC_BASE_URL", "https://support.ptc.com")
PTC_USERNAME   = _company.get("PTC_USERNAME", "keshavamurthy.hg@consultant.volvo.com")
PTC_PASSWORD   = os.getenv("PTC_PASSWORD")

# ─────────────────────────────────────────────
#  FALLBACK LOCAL FILES
#  Used when API toggle is False
# ─────────────────────────────────────────────

SNOW_EXCEL_PATH = "data/Snow.xlsx"
AZURE_CSV_PATH  = "data/Azure.csv"
PTC_CSV_PATH    = "data/Ptc.csv"

# ─────────────────────────────────────────────
#  WINDCHILL TEST (CN Automation module)
#  Browser-driven via Edge debug port 9223.
#  Auth: NTLM / corporate SSO (no password
#  required if on the corporate network/VPN).
# ─────────────────────────────────────────────

WINDCHILL_TEST_URL      = _company.get("WINDCHILL_TEST_URL", "https://testvcewindchill.got.volvo.net/Windchill")
WINDCHILL_TEST_USERNAME = _company.get("WINDCHILL_TEST_USERNAME", os.getenv("WINDCHILL_TEST_USERNAME", ""))
WINDCHILL_DEBUG_PORT    = 9223   # 9222 is used by windchill_monitoring

# ─────────────────────────────────────────────
#  TRACKER USERS  (shared across all loaders)
# ─────────────────────────────────────────────

TRACKER_USERS = [
    "pradnya",
    "surendra",
    "suram",
    "ramesh",
    "keshava",
]

# ServiceNow's saved Incident Report_L2 is scoped to a broader support roster
# than the shared Azure/PTC tracker team. Keep this list incident-specific so
# those other modules do not unexpectedly acquire additional owners.
SNOW_TRACKER_USERS = [
    "keshavamurthy hg",
    "nissar shaik",
    "pardeep singh",
    "pradnya shinde",
    "praveen patil",
    "ramesh sh",
    "surendranath reddy suram",
    "vignesh mogaveera",
    "vishwanath hakkarki",
]

# Maps each TRACKER_USERS name fragment to a real inbox, for Teams-alert
# Cc (common/utils/teams_notifier.py's maybe_send_command_center_alert /
# maybe_send_wm_alert). "surendra" and "suram" are both fragments of the
# same person (Surendranath Reddy Suram) — same substring-matching
# convention as everywhere else team_members is used (e.g.
# workload_service.py's matchesTrackedTeam in command_center.js).
TRACKER_USER_EMAILS = {
    "pradnya":  "pradnya.shinde.2@consultant.volvo.com",
    "surendra": "surendranath.reddy.suram@consultant.volvo.com",
    "suram":    "surendranath.reddy.suram@consultant.volvo.com",
    "ramesh":   "ramesh.sh@consultant.volvo.com",
    "keshava":  "keshavamurthy.hg@consultant.volvo.com",
}


def get_team_emails():
    """Unique email addresses for the current team roster (get_tracker_users()
    below) — a name with no known email in TRACKER_USER_EMAILS is silently
    skipped rather than raising, since the roster is runtime-editable via
    Command Center's Data Limits tab and a brand-new hire's email may not
    be mapped yet."""
    emails = []
    for name in get_tracker_users():
        email = TRACKER_USER_EMAILS.get(str(name).strip().lower())
        if email and email not in emails:
            emails.append(email)
    return emails


def get_tracker_users():
    """Team roster used to filter every tracker (SNOW/Azure/PTC/User Story)
    down to just this team's own work. Runtime-editable via Command
    Center's Data Limits settings tab — stored in
    data/preferences/command_center_preferences.json under "team_members"
    so a new hire can be added (or someone who's left removed) without a
    code change or restart. Falls back to the static list above until a
    preference file exists."""
    try:
        from common.utils.preferences import load_preferences
        members = load_preferences(
            "command_center", {"team_members": TRACKER_USERS}
        ).get("team_members")
        return members or TRACKER_USERS
    except Exception:
        return TRACKER_USERS


def get_snow_tracker_users():
    """Assignees selected in the Incident Report_L2 ServiceNow report."""
    return SNOW_TRACKER_USERS
