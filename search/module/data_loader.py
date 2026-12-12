import pandas as pd

from common.utils.parsers import (
    parse_mixed_date,
    normalize_priority
)

from common.utils.user_group import (
    build_group_mapping,
    filter_dataframe_by_group,
    get_available_groups
)

from search.module.wc_badge_extractor import (
    extract_dcn_column,
    extract_part_column,
)

# -------------------------------
# NORMALIZE COLUMN NAMES
# -------------------------------
def norm(df):
    df.columns = df.columns.astype(str).str.strip().str.lower()
    return df


# -------------------------------
# SAFE COLUMN FETCH
# -------------------------------
def col(df, *names):
    for n in names:
        if n in df.columns:
            return df[n]
    return None


def _all_row_text(df):
    """Combine every source column so Windchill references are not lost.

    Source exports are not consistent about where users enter a DCN or part
    statement.  The extractors themselves require a WC suffix, CAD extension,
    or nearby part terminology, so scanning the whole row remains contextual
    instead of treating every numeric value as a part number.
    """
    if df.empty:
        return pd.Series(dtype=str, index=df.index)
    return df.fillna("").astype(str).agg("\n".join, axis=1)


def _windchill_columns(df):
    row_text = _all_row_text(df)
    return (
        row_text.apply(extract_dcn_column),
        row_text.apply(extract_part_column),
    )


# -------------------------------
# AZURE
# -------------------------------
def build_azure(df):
    descriptions = col(df, "description", "system info", "repro steps")
    resolutions = col(df, "resolution", "resolution details", "comments")
    reference_text = pd.Series("", index=df.index)
    for values in (col(df, "title"), descriptions, resolutions):
        if values is not None:
            reference_text = reference_text + "\n" + values.fillna("").astype(str)
    dcn_numbers, part_numbers = _windchill_columns(df)
    return pd.DataFrame({
        "Number": col(df, "id"),
        "Description": col(df, "title"),
        "Full Description": descriptions,
        "Resolution Notes": resolutions,
        "PTC Articles": reference_text.apply(lambda value: ", ".join(_extract_ptc_articles(value))),
        "DCN Numbers": dcn_numbers,
        "Part Numbers": part_numbers,
        "Priority": col(df, "release_windchill"),
        "Status": col(df, "state"),
        "Created By": col(df, "created by"),
        "Created Date": col(df, "created date"),
        "Assigned To": col(df, "assigned to"),
        "Resolved Date": col(df, "resolved date"),
        "Source": "AZURE"
    })


def build_jira(df):
    """Normalize the one-time JIRA-to-archived-Azure export."""
    key_re = _re.compile(r"\b(VCEPLM-\d+)\b", _re.IGNORECASE)
    titles = col(df, "title")
    keys = titles.fillna("").astype(str).str.extract(key_re, expand=False).str.upper()
    clean_titles = (
        titles.fillna("").astype(str)
        .str.replace(r"^\s*\[\s*VCEPLM-\d+\s*\]\s*", "", regex=True, flags=_re.IGNORECASE)
        .str.strip()
    )
    work_type_col = col(df, "work item type")
    work_types = (
        work_type_col.fillna("").astype(str).str.strip()
        if work_type_col is not None else pd.Series([""] * len(df), index=df.index)
    )
    archive_ids = col(df, "id")
    type_keys = work_types.str.casefold()
    reference_text = pd.Series("", index=df.index)
    for values in (titles, col(df, "description"), col(df, "comments"), col(df, "tags")):
        if values is not None:
            reference_text = reference_text + "\n" + values.fillna("").astype(str)
    dcn_numbers, part_numbers = _windchill_columns(df)
    return pd.DataFrame({
        "Number": keys,
        "Azure Archive ID": archive_ids,
        "Work Item Type": work_types,
        "Azure Bug": archive_ids.where(type_keys.eq("bug"), ""),
        "Azure Feature": archive_ids.where(type_keys.eq("feature"), ""),
        "Azure User Story": archive_ids.where(type_keys.eq("user story"), ""),
        "Description": clean_titles,
        "Full Description": clean_titles,
        "Resolution Notes": None,
        "PTC Articles": reference_text.apply(lambda value: ", ".join(_extract_ptc_articles(value))),
        "DCN Numbers": dcn_numbers,
        "Part Numbers": part_numbers,
        "Priority": col(df, "tags"),
        "Status": col(df, "state"),
        "Created By": None,
        "Created Date": None,
        "Assigned To": col(df, "assigned to"),
        "Resolved Date": None,
        "Source": "JIRA",
    })


# ─────────────────────────────────────────────────
# REFERENCE EXTRACTION HELPERS
# ─────────────────────────────────────────────────
import re as _re

_AZURE_VPA_RE = _re.compile(
    r"https?://dev\.azure\.com/VolvoGroup-DVP/VPA/_workitems/edit/(\d+)/?",
    _re.IGNORECASE,
)
_PTC_ARTICLE_RE = _re.compile(
    r"https?://(?:www\.)?ptc\.com[^\s<>]*?/([A-Za-z]{2,3}\d{4,})/?(?:\b|$)",
    _re.IGNORECASE,
)
_PTC_ARTICLE_ID_RE = _re.compile(r"\b(CS\d{4,})\b", _re.IGNORECASE)
_PTC_CASE_MENTION_RE = _re.compile(
    r"\b(?:PTC\s+(?:support\s+)?case|case\s+(?:number|no\.?))\s*"
    r"(?:#|:|-)?\s*C?(\d{8})\b",
    _re.IGNORECASE,
)
_AZURE_BUG_RE = _re.compile(
    r"dev\.azure\.com/VolvoGroup-DVP/VCEWindchillPLM/_workitems/edit/(\d+)",
    _re.IGNORECASE,
)
_JIRA_RE = _re.compile(r"\b(VCEPLM-\d+)\b", _re.IGNORECASE)

# Env patterns for fallback (Title suffix matching)
_ENV_TITLE_PATTERNS = [
    (_re.compile(r"[\s\-–]+PROD(?:UCTION)?\s*$", _re.IGNORECASE), "PROD"),
    (_re.compile(r"[\s\-–]+QA\s*$",               _re.IGNORECASE), "QA"),
    (_re.compile(r"[\s\-–]+TEST(?:ING)?\s*$",    _re.IGNORECASE), "TEST"),
    (_re.compile(r"[\s\-–]+UAT\s*$",             _re.IGNORECASE), "UAT"),
    (_re.compile(r"[\s\-–]+DEVA?\s*$",           _re.IGNORECASE), "DEVA"),
    (_re.compile(r"[\s\-–]+WC13\s*$",            _re.IGNORECASE), "WC13"),
    # Also match mid-title like "... on PROD server" / "... in QA environment"
    (_re.compile(r"\bPROD(?:UCTION)?(?:\s+(?:server|env(?:ironment)?|instance))?\b", _re.IGNORECASE), "PROD"),
    (_re.compile(r"\bQA(?:\s+(?:server|env(?:ironment)?|instance))?\b",               _re.IGNORECASE), "QA"),
    (_re.compile(r"\bTEST(?:ING)?(?:\s+(?:server|env(?:ironment)?|instance))?\b",    _re.IGNORECASE), "TEST"),
    (_re.compile(r"\bUAT(?:\s+(?:server|env(?:ironment)?|instance))?\b",             _re.IGNORECASE), "UAT"),
    (_re.compile(r"\bDEVA?(?:\s+(?:server|env(?:ironment)?|instance))?\b",           _re.IGNORECASE), "DEVA"),
    (_re.compile(r"\bWC13\b",                                                         _re.IGNORECASE), "WC13"),
]

# Tags patterns (column may contain "QA", "TEST", "PROD" etc.)
_ENV_TAG_PATTERNS = [
    (_re.compile(r"\bPROD(?:UCTION)?\b", _re.IGNORECASE), "PROD"),
    (_re.compile(r"\bQA\b",               _re.IGNORECASE), "QA"),
    (_re.compile(r"\bTEST(?:ING)?\b",    _re.IGNORECASE), "TEST"),
    (_re.compile(r"\bUAT\b",             _re.IGNORECASE), "UAT"),
    (_re.compile(r"\bDEVA?\b",           _re.IGNORECASE), "DEVA"),
    (_re.compile(r"\bWC13\b",            _re.IGNORECASE), "WC13"),
]


# ─────────────────────────────────────────────────
# AOM USER STORIES LOOKUP TABLE
# Loaded once at module level; maps story_id → env
# ─────────────────────────────────────────────────
_AOM_ENV_MAP = None   # dict: str(id) → env_str


def _load_aom_map():
    """
    Load AOM_user_stories.csv once and build id → env mapping.
    Priority: Tags column → Title suffix/content.
    """
    global _AOM_ENV_MAP
    if _AOM_ENV_MAP is not None:
        return _AOM_ENV_MAP

    import os
    _AOM_ENV_MAP = {}

    paths = [
        "data/AOM_user_stories.csv",
        "data/AOM_user_stories.xlsx",
    ]
    df_aom = None
    for p in paths:
        if os.path.exists(p):
            try:
                if p.endswith(".csv"):
                    df_aom = pd.read_csv(p, dtype=str)
                else:
                    df_aom = pd.read_excel(p, dtype=str)
                break
            except Exception:
                continue

    if df_aom is None:
        return _AOM_ENV_MAP

    # Normalize column names
    df_aom.columns = df_aom.columns.str.strip().str.lower()

    id_col    = next((c for c in df_aom.columns if c in ("id", "work item id", "workitemid")), None)
    title_col = next((c for c in df_aom.columns if c in ("title", "name")), None)
    tags_col  = next((c for c in df_aom.columns if c in ("tags", "tag")), None)

    if id_col is None:
        return _AOM_ENV_MAP

    for _, row in df_aom.iterrows():
        sid = str(row.get(id_col, "")).strip()
        if not sid or sid in ("nan", ""):
            continue

        env = None

        # Priority 1: Title suffix/content — most reliable
        if title_col:
            title_val = str(row.get(title_col, "")).strip()
            if title_val and title_val.lower() not in ("nan", ""):
                for pat, label in _ENV_TITLE_PATTERNS:
                    if pat.search(title_val):
                        env = label
                        break

        # Priority 2: Tags column — fallback if title gives nothing
        if not env and tags_col:
            tag_val = str(row.get(tags_col, "")).strip()
            if tag_val and tag_val.lower() not in ("nan", ""):
                for pat, label in _ENV_TAG_PATTERNS:
                    if pat.search(tag_val):
                        env = label
                        break

        _AOM_ENV_MAP[sid] = env or ""

    return _AOM_ENV_MAP


def _get_env_for_story(story_id):
    """Return environment label for a VPA story ID, or empty string."""
    aom = _load_aom_map()
    return aom.get(str(story_id), "")


def _env_from_context(text):
    """Last-resort: detect env from surrounding note text if AOM has no match."""
    for pat, label in _ENV_TITLE_PATTERNS:
        if pat.search(text):
            return label
    return ""


def _extract_azure_vpa(combined):
    """
    Return list of 'ID|ENV' strings from VPA Azure user story URLs.
    Priority: AOM Title → AOM Tags → surrounding Work Notes / Additional Comments text.
    """
    results = []
    seen = set()
    for m in _AZURE_VPA_RE.finditer(combined):
        sid = m.group(1)
        if sid in seen:
            continue
        seen.add(sid)
        env = _get_env_for_story(sid)
        # Fallback: scan surrounding 400 chars of note text
        if not env:
            ctx = combined[max(0, m.start()-400): m.end()+150]
            env = _env_from_context(ctx)
        results.append(f"{sid}|{env}")
    return results


# ─────────────────────────────────────────────────
# AOM USER STORIES SOURCE
# ─────────────────────────────────────────────────
def build_aom(df):
    """Build AOM user stories as a searchable source (Source = AOM)."""
    env_series = []
    id_col_name = next((c for c in df.columns if c == "id"), None)
    title_col_name = next((c for c in df.columns if c == "title"), None)
    tags_col_name  = next((c for c in df.columns if c == "tags"), None)

    n = len(df)
    for i in range(n):
        env = None
        if title_col_name is not None:
            title_val = str(df[title_col_name].iloc[i]).strip()
            if title_val and title_val.lower() not in ("nan", ""):
                for pat, label in _ENV_TITLE_PATTERNS:
                    if pat.search(title_val):
                        env = label
                        break
        if not env and tags_col_name is not None:
            tag_val = str(df[tags_col_name].iloc[i]).strip()
            if tag_val and tag_val.lower() not in ("nan", ""):
                for pat, label in _ENV_TAG_PATTERNS:
                    if pat.search(tag_val):
                        env = label
                        break
        env_series.append(env or "")

    dcn_numbers, part_numbers = _windchill_columns(df)
    return pd.DataFrame({
        "Number":           col(df, "id"),
        "Description":      col(df, "title"),
        "Full Description": col(df, "title"),
        "Resolution Notes": None,
        "DCN Numbers":      dcn_numbers,
        "Part Numbers":     part_numbers,
        "Environment":      env_series,
        "Priority":         col(df, "priority", "tags"),
        "Status":           col(df, "state"),
        "Created By":       col(df, "created by"),
        "Created Date":     col(df, "created date"),
        "Assigned To":      col(df, "assigned to"),
        "Resolved Date":    col(df, "resolved date"),
        "Source":           "AOM"
    })


def _extract_ptc_articles(combined):
    """Return PTC article IDs from URLs or explicit CS identifiers."""
    results = []
    seen = set()
    for m in _PTC_ARTICLE_RE.finditer(combined):
        aid = m.group(1).upper()
        if aid in seen:
            continue
        seen.add(aid)
        results.append(aid)
    for article in _PTC_ARTICLE_ID_RE.findall(str(combined or "")):
        aid = article.upper()
        if aid not in seen:
            seen.add(aid)
            results.append(aid)
    return results


def _extract_azure_bugs(resolution_text):
    """Return list of VCEWindchillPLM bug IDs from resolution notes."""
    results = []
    seen = set()
    if not resolution_text:
        return results
    for m in _AZURE_BUG_RE.finditer(str(resolution_text)):
        bid = m.group(1)
        if bid not in seen:
            seen.add(bid)
            results.append(bid)
    return results


def _extract_jira_keys(text):
    """Return stable legacy JIRA keys found in incident notes."""
    return list(dict.fromkeys(match.upper() for match in _JIRA_RE.findall(str(text or ""))))


# -------------------------------
# SNOW
# -------------------------------
def build_snow(df):

    resolution_col   = col(df, "close notes", "resolution notes", "resolution")
    work_notes_col   = col(df, "work notes", "work_notes")
    add_comments_col = col(df, "additional comments", "additional_comments", "comments")
    description_col  = col(df, "description", "detailed description")

    def _safe_str(v):
        return "" if (v is None or (isinstance(v, float) and v != v)) else str(v)

    all_row_text = _all_row_text(df)

    def _combined_notes(row_idx):
        return _safe_str(all_row_text.iloc[row_idx])

    n = len(df)

    azure_bug_list, vpa_list, ptc_list = [], [], []
    dcn_list, part_list, jira_list = [], [], []

    for i in range(n):
        res_text  = _safe_str(resolution_col.iloc[i]) if resolution_col is not None else ""
        combined  = _combined_notes(i)

        azure_bug_list.append(", ".join(_extract_azure_bugs(res_text)))
        vpa_list.append(", ".join(_extract_azure_vpa(combined)))
        ptc_list.append(", ".join(_extract_ptc_articles(combined)))
        dcn_list.append(extract_dcn_column(combined))
        part_list.append(extract_part_column(combined))
        jira_list.append(", ".join(_extract_jira_keys(combined)))

    import pandas as _pd

    return _pd.DataFrame({
        "Number":           col(df, "number"),
        "Description":      col(df, "short description", "description"),
        "Full Description": col(df, "description", "detailed description"),
        "Resolution Notes": resolution_col,
        "Work Notes":       work_notes_col,
        "Additional Comments": add_comments_col,
        "Vendor Ticket":    [
            _merge_references(
                _split_references(value, strip_ptc_prefix=True),
                _PTC_CASE_MENTION_RE.findall(_combined_notes(index)),
            )
            for index, value in enumerate(
                col(df, "u_vendor_reference", "vendor ticket", "vendor_ticket",
                    "vendor reference", "u_vendor_ticket")
                if col(df, "u_vendor_reference", "vendor ticket", "vendor_ticket",
                       "vendor reference", "u_vendor_ticket") is not None
                else [""] * n
            )
        ],
        "Azure Bug":        azure_bug_list,
        "Azure User Story": vpa_list,
        "PTC Articles":     ptc_list,
        "DCN Numbers":      dcn_list,
        "Part Numbers":     part_list,
        "JIRA References": jira_list,
        "Priority":         col(df, "priority"),
        "Status":           col(df, "incident state"),
        "Created By":       col(df, "opened by", "created by"),
        "Created Date":     col(df, "created", "date"),
        "Assigned To":      col(df, "assigned to"),
        "Resolved Date":    col(df, "resolved"),
        "Source":           "SNOW"
    })


# -------------------------------
# PTC
# -------------------------------
def build_ptc(df):
    resolution = col(df, "resolution", "resolution notes", "solution")
    subject = col(df, "subject")
    reference_text = pd.Series("", index=df.index)
    for values in (subject, resolution, col(df, "description", "problem description")):
        if values is not None:
            reference_text = reference_text + "\n" + values.fillna("").astype(str)
    dcn_numbers, part_numbers = _windchill_columns(df)
    return pd.DataFrame({
        "Number": col(df, "case number"),
        "Description": col(df, "subject"),
        "Full Description": col(df, "description", "problem description"),
        "Resolution Notes": resolution,
        "PTC Articles": reference_text.apply(lambda value: ", ".join(_extract_ptc_articles(value))),
        "DCN Numbers": dcn_numbers,
        "Part Numbers": part_numbers,
        "Priority": col(df, "severity"),
        "Status": col(df, "status"),
        "Created By": col(df, "case contact"),
        "Created Date": col(df, "created date"),
        "Assigned To": col(df, "case assignee"),
        "Resolved Date": col(df, "resolved date"),
        "Source": "PTC"
    })


# -------------------------------
# LOAD DATA
# -------------------------------
def _merge_latest_snow_snapshot(history, snapshot):
    """Overlay the Ops Center snapshot without discarding Search history fields."""
    if history.empty or snapshot.empty:
        return snapshot.copy() if history.empty else history.copy()

    history = history.copy()
    snapshot = snapshot.copy()
    history.columns = history.columns.astype(str).str.strip().str.lower()
    snapshot.columns = snapshot.columns.astype(str).str.strip().str.lower()
    snapshot = snapshot.rename(columns={
        source: target
        for source, target in {
            "status": "incident state",
            "vendor ticket": "u_vendor_reference",
            "created date": "created",
            "resolved date": "resolved",
        }.items()
        if source in snapshot.columns and target in history.columns
    })
    if "number" not in history.columns or "number" not in snapshot.columns:
        return history

    history["number"] = history["number"].fillna("").astype(str).str.strip().str.upper()
    snapshot["number"] = snapshot["number"].fillna("").astype(str).str.strip().str.upper()
    snapshot = snapshot[snapshot["number"].ne("")].drop_duplicates("number", keep="last")

    history = history.set_index("number", drop=False)
    snapshot = snapshot.set_index("number", drop=False)
    shared_columns = [column for column in snapshot.columns if column in history.columns]
    shared_numbers = history.index.intersection(snapshot.index)
    history.loc[shared_numbers, shared_columns] = snapshot.loc[shared_numbers, shared_columns]

    new_numbers = snapshot.index.difference(history.index)
    if len(new_numbers):
        additions = snapshot.loc[new_numbers].reindex(columns=history.columns, fill_value="")
        history = pd.concat([history, additions])
    return history.reset_index(drop=True)


def _build_data_from_sources():

    # Reset AOM cache on each data reload so new AOM file is picked up
    global _AOM_ENV_MAP
    _AOM_ENV_MAP = None

    import os, logging as _log
    _dl_log = _log.getLogger("search")

    # Load each source independently — a missing/corrupt file only drops that source
    azure = pd.DataFrame()
    snow  = pd.DataFrame()
    ptc   = pd.DataFrame()
    jira  = pd.DataFrame()

    try:
        azure = pd.read_csv("data/Azure.csv")
        _dl_log.info(f"Loaded Azure.csv — {len(azure)} rows")
    except Exception as e:
        _dl_log.warning(f"Azure.csv unavailable, skipping: {e}")

    try:
        snow = pd.read_excel("data/Snow.xlsx", engine="openpyxl")
        _dl_log.info(f"Loaded Snow.xlsx — {len(snow)} rows")
    except Exception as e:
        _dl_log.warning(f"Snow.xlsx unavailable, skipping: {e}")

    # Operations Center refreshes this workbook independently of Snow.xlsx.
    # Overlay its current fields while retaining Search's historical notes.
    try:
        ops_snow = pd.read_excel(
            "data/cache/snow_incidents_by_status.xlsx",
            sheet_name="SNOW_Incidents",
            engine="openpyxl",
        )
        snow = _merge_latest_snow_snapshot(snow, ops_snow)
        _dl_log.info(f"Merged {len(ops_snow)} current Operations Center SNOW rows")
    except FileNotFoundError:
        pass
    except Exception as e:
        _dl_log.warning(f"Operations Center SNOW snapshot unavailable, skipping: {e}")

    try:
        ptc = pd.read_csv("data/Ptc.csv", index_col=False, engine="python")
        ptc = ptc.reset_index(drop=True)
        _dl_log.info(f"Loaded Ptc.csv — {len(ptc)} rows")
    except Exception as e:
        _dl_log.warning(f"Ptc.csv unavailable, skipping: {e}")

    jira_path = "data/jira_archieve_08Dec2026.csv"
    try:
        jira = pd.read_csv(jira_path, dtype=str)
        _dl_log.info(f"Loaded {jira_path} — {len(jira)} rows")
    except Exception as e:
        _dl_log.warning(f"JIRA archive unavailable, skipping: {e}")

    if azure.empty and snow.empty and ptc.empty:
        _dl_log.error("All data sources failed to load — returning empty dataset")
        return pd.DataFrame(), {}

    # Load AOM user stories (optional — skip if file missing)
    aom_frames = []
    for aom_path in ("data/AOM_user_stories.csv", "data/AOM_user_stories.xlsx"):
        if os.path.exists(aom_path):
            try:
                aom_raw = (pd.read_csv(aom_path, dtype=str) if aom_path.endswith(".csv")
                           else pd.read_excel(aom_path, dtype=str))
                aom_raw = norm(aom_raw)
                aom_frames.append(build_aom(aom_raw))
                _dl_log.info(f"Loaded {aom_path} — {len(aom_raw)} rows")
            except Exception as e:
                _dl_log.warning(f"AOM load skipped ({aom_path}): {e}")
            break

    azure = norm(azure)
    snow  = norm(snow)
    ptc   = norm(ptc)
    jira  = norm(jira)

    frames = (
        ([build_azure(azure)] if not azure.empty else []) +
        ([build_snow(snow)]   if not snow.empty  else []) +
        ([build_ptc(ptc)]     if not ptc.empty   else []) +
        ([build_jira(jira)]   if not jira.empty  else []) +
        aom_frames
    )
    if not frames:
        return pd.DataFrame(), {}

    df = pd.concat(frames, ignore_index=True)

    df = df.reset_index(drop=True)

    # ---------- DATE NORMALIZATION ----------
    for col_name in ["Created Date", "Resolved Date"]:
        if col_name in df.columns:
            df[col_name] = df[col_name].apply(parse_mixed_date)

    # ---------- PRIORITY NORMALIZATION ----------

    if "Priority" in df.columns:

        df["Priority"] = df["Priority"].apply(
            normalize_priority
        )

    df = df.fillna("")

    from datetime import datetime
    info = datetime.now().strftime("%d-%b-%Y %H:%M")

    return df, info


# -------------------------------
# UNIFIED SEARCH INDEX
# -------------------------------
# The search screen calls load_data from several endpoints.  Keep the expensive
# CSV/XLSX parsing and cross-reference extraction out of those request paths by
# materialising one workbook and caching the loaded DataFrame in memory.
from pathlib import Path as _Path
from threading import Lock as _Lock, RLock as _RLock, Thread as _Thread

_UNIFIED_INDEX_PATH = _Path("data/history/unified_search_cross_links.xlsx")
_UNIFIED_CACHE_PATH = _Path("data/history/unified_search_cross_links.pkl")
_UNIFIED_SCHEMA_VERSION = "3"
_SOURCE_PATHS = (
    _Path("data/Azure.csv"),
    _Path("data/Snow.xlsx"),
    _Path("data/Ptc.csv"),
    _Path("data/AOM_user_stories.csv"),
    _Path("data/AOM_user_stories.xlsx"),
    _Path("data/jira_archieve_08Dec2026.csv"),
    _Path("data/cache/snow_incidents_by_status.xlsx"),
)
_INDEX_LOCK = _RLock()
_REFRESH_LOCK = _Lock()
_INDEX_CACHE = {"mtime": None, "df": None, "info": None}


def _source_link(source, number):
    """Return the direct URL for a top-level record in the unified index."""
    from common.utils.links import get_url

    source = str(source or "").upper()
    number = str(number or "").strip()
    if not number:
        return ""
    if source == "SNOW":
        return get_url("incident", number) or ""
    if source == "AZURE":
        return get_url("azure bug", number) or ""
    if source == "AOM":
        return get_url("azure_vpa", number) or ""
    if source == "PTC":
        return get_url("ptc case", number) or ""
    if source == "JIRA":
        return get_url("jira", number) or ""
    return ""


def _links_for_list(raw, link_type, strip_environment=False, strip_ptc_prefix=False):
    from common.utils.links import get_url

    links = []
    for item in str(raw or "").split(","):
        value = item.strip()
        if strip_environment:
            value = value.split("|", 1)[0].strip()
        if strip_ptc_prefix and value.upper().startswith("C"):
            value = value[1:]
        if value:
            url = get_url(link_type, value)
            if url:
                links.append(url)
    return ", ".join(links)


def _split_references(raw, strip_environment=False, strip_ptc_prefix=False):
    """Return stable, normalized identifiers from a comma-separated cell."""
    values = []
    for item in str(raw or "").split(","):
        value = item.strip()
        if strip_environment:
            value = value.split("|", 1)[0].strip()
        if strip_ptc_prefix and value.upper().startswith("C"):
            value = value[1:]
        if value and value.lower() != "nan" and value not in values:
            values.append(value)
    return values


def _merge_references(*groups):
    values = []
    for group in groups:
        for value in group:
            if value and value not in values:
                values.append(value)
    return ", ".join(values)


def _materialize_reverse_cross_links(df):
    """Put incident relationships onto every source row before writing history.

    SNOW is the relationship authority.  This turns its forward references into
    reverse references on AZURE, PTC, AOM and archived JIRA rows so Search never needs a
    request per displayed row.
    """
    enriched = df.copy()
    if "Incidents" not in enriched.columns:
        enriched["Incidents"] = ""
    snow_rows = enriched[enriched["Source"].astype(str).str.upper() == "SNOW"]
    relationship_columns = (
        "Vendor Ticket", "Azure Bug", "Azure Feature", "Azure User Story", "PTC Articles",
        "DCN Numbers", "Part Numbers",
    )
    indexes = {}
    for row_index, row in enriched.iterrows():
        source = str(row.get("Source", "")).upper()
        number = str(row.get("Number", "")).strip()
        if source == "PTC" and number.upper().startswith("C"):
            number = number[1:]
        indexes.setdefault((source, number), []).append(row_index)

    links_by_target = {}
    for snow_index, incident in snow_rows.iterrows():
        incident_number = str(incident.get("Number", "")).strip().upper()
        if not incident_number:
            continue
        targets = []
        targets.extend(("AZURE", value, "Azure Bug") for value in
                       _split_references(incident.get("Azure Bug", "")))
        targets.extend(("AOM", value, "Azure User Story") for value in
                       _split_references(incident.get("Azure User Story", ""), strip_environment=True))
        targets.extend(("PTC", value, "PTC Articles") for value in
                       _split_references(incident.get("Vendor Ticket", ""), strip_ptc_prefix=True))
        targets.extend(("JIRA", value.upper(), "JIRA References") for value in
                       _split_references(incident.get("JIRA References", "")))
        # References stored on a directly linked tracker record (for example a
        # CS article in a PTC resolution or Azure description) belong to the
        # same incident relationship graph.  Fold them into the incident once,
        # then copy the complete set to every sibling target.
        incident_values = {
            column: _split_references(
                incident.get(column, ""),
                strip_ptc_prefix=column == "Vendor Ticket",
            )
            for column in relationship_columns
        }
        for source, number, _incident_column in targets:
            for target_index in indexes.get((source, number), []):
                target_row = enriched.loc[target_index]
                for column in relationship_columns:
                    incident_values[column] = list(dict.fromkeys(
                        incident_values[column]
                        + _split_references(
                            target_row.get(column, ""),
                            strip_ptc_prefix=column == "Vendor Ticket",
                        )
                    ))
        for column, values in incident_values.items():
            enriched.at[snow_index, column] = _merge_references(values)
        for source, number, _incident_column in targets:
            link = links_by_target.setdefault((source, number), {
                "incidents": [],
                **{column: [] for column in relationship_columns},
            })
            if incident_number not in link["incidents"]:
                link["incidents"].append(incident_number)
            for column in relationship_columns:
                strip_environment = column == "Azure User Story"
                values = incident_values[column]
                link[column] = list(dict.fromkeys(link[column] + values))

    for target, link in links_by_target.items():
        target_source, target_number = target
        for row_index in indexes.get(target, []):
            enriched.at[row_index, "Incidents"] = _merge_references(
                _split_references(enriched.at[row_index, "Incidents"]),
                link["incidents"],
            )
            for column in relationship_columns:
                values = link[column]
                # A top-level record must not repeat its own number as a
                # relationship.  Keep sibling records, but remove self.
                if target_source == "PTC" and column == "Vendor Ticket":
                    values = [value for value in values
                              if value.lstrip("Cc") != target_number]
                elif target_source == "AZURE" and column == "Azure Bug":
                    values = [value for value in values if value != target_number]
                elif target_source == "JIRA" and column == "Azure Feature":
                    # The archived Azure feature is the JIRA row's own backing
                    # record, but remains useful on its incident/PTC siblings.
                    values = [value for value in values
                              if value != str(enriched.at[row_index, "Azure Archive ID"])]
                elif target_source == "AOM" and column == "Azure User Story":
                    values = [value for value in values
                              if value.split("|", 1)[0].strip() != target_number]
                enriched.at[row_index, column] = _merge_references(
                    _split_references(enriched.at[row_index, column]), values,
                )
    return enriched


def _write_unified_index(df, refreshed_at):
    """Write the precomputed search index with native links and filterable rows."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    _UNIFIED_INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
    export_df = _materialize_reverse_cross_links(df)
    export_df["Record Link"] = [
        _source_link(src, archive_id if str(src).upper() == "JIRA" else num)
        for src, num, archive_id in zip(
            export_df["Source"], export_df["Number"],
            export_df.get("Azure Archive ID", pd.Series([""] * len(export_df))),
        )
    ]
    export_df["Azure Bug Links"] = export_df.get("Azure Bug", "").apply(
        lambda value: _links_for_list(value, "azure bug")
    )
    jira_mask = export_df["Source"].astype(str).str.upper().eq("JIRA")
    export_df.loc[jira_mask, "Azure Bug Links"] = export_df.loc[jira_mask, "Azure Bug"].apply(
        lambda value: _links_for_list(value, "jira")
    )
    export_df["Azure Feature Links"] = export_df.get("Azure Feature", "").apply(
        lambda value: _links_for_list(value, "jira")
    )
    export_df["User Story Links"] = export_df.get("Azure User Story", "").apply(
        lambda value: _links_for_list(value, "azure_vpa", strip_environment=True)
    )
    export_df.loc[jira_mask, "User Story Links"] = export_df.loc[jira_mask, "Azure User Story"].apply(
        lambda value: _links_for_list(value, "jira")
    )
    export_df["PTC Article Links"] = export_df.get("PTC Articles", "").apply(
        lambda value: _links_for_list(value, "ptc_article")
    )
    export_df["PTC Case Links"] = export_df.get("Vendor Ticket", "").apply(
        lambda value: _links_for_list(value, "ptc case", strip_ptc_prefix=True)
    )
    export_df["Incident Links"] = export_df.get("Incidents", "").apply(
        lambda value: _links_for_list(value, "incident")
    )

    wb = Workbook()
    wb.remove(wb.active)

    header_fill = PatternFill("solid", fgColor="233B50")
    header_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    body_font = Font(name="Calibri", size=10, color="202124")
    link_font = Font(name="Calibri", size=10, color="0563C1", underline="single")
    thin = Side(style="thin", color="D9E2E8")

    link_columns = {
        "Record Link", "Azure Bug Links", "Azure Feature Links", "User Story Links",
        "PTC Article Links", "PTC Case Links", "Incident Links",
    }

    widths = {
        "Number": 18, "Description": 48, "Full Description": 55,
        "Resolution Notes": 55, "Work Notes": 45, "Additional Comments": 45,
        "Vendor Ticket": 18, "Azure Bug": 18, "Azure Feature": 18, "Azure User Story": 24,
        "PTC Articles": 22, "Incidents": 20, "DCN Numbers": 20, "Part Numbers": 20,
        "Environment": 14, "Priority": 12, "Status": 16, "Created By": 25,
        "Created Date": 18, "Assigned To": 25, "Resolved Date": 18,
        "Source": 12, "Record Link": 48, "Azure Bug Links": 48, "Azure Feature Links": 48,
        "User Story Links": 48, "PTC Article Links": 48,
        "PTC Case Links": 48, "Incident Links": 48,
    }
    for source in ("AZURE", "SNOW", "PTC", "AOM", "JIRA"):
        source_df = export_df[export_df["Source"].astype(str).str.upper() == source]
        ws = wb.create_sheet(source)
        ws.sheet_view.showGridLines = False
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(export_df.columns))}{len(source_df) + 1}"
        for col_idx, name in enumerate(export_df.columns, 1):
            cell = ws.cell(1, col_idx, name)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = Border(bottom=thin)
            ws.column_dimensions[get_column_letter(col_idx)].width = widths.get(name, 18)
        for row_idx, row in enumerate(source_df.itertuples(index=False, name=None), 2):
            for col_idx, value in enumerate(row, 1):
                cell = ws.cell(row_idx, col_idx, "" if value is None else value)
                cell.font = body_font
                cell.alignment = Alignment(vertical="top", wrap_text=False)
                column_name = export_df.columns[col_idx - 1]
                if column_name in link_columns and value:
                    cell.hyperlink = str(value).split(",", 1)[0].strip()
                    cell.font = link_font
        ws.row_dimensions[1].height = 30

    # A normalized link sheet keeps every reference independently clickable,
    # including records that contain several Azure or PTC references.
    cross = wb.create_sheet("Cross Links")
    cross.sheet_view.showGridLines = False
    cross.freeze_panes = "A2"
    cross_headers = [
        "Parent Source", "Parent Number", "Link Type", "Reference",
        "Environment", "URL",
    ]
    for col_idx, name in enumerate(cross_headers, 1):
        cell = cross.cell(1, col_idx, name)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = Border(bottom=thin)

    cross_rows = []
    for _, record in export_df.iterrows():
        parent_source = record.get("Source", "")
        parent_number = record.get("Number", "")
        record_url = record.get("Record Link", "")
        if record_url:
            cross_rows.append((parent_source, parent_number, "Record", parent_number, record.get("Environment", ""), record_url))
        for raw, link_type, url_type in (
            (record.get("Vendor Ticket", ""), "Vendor Ticket", "ptc case"),
            (record.get("Azure Bug", ""), "Azure Bug", "jira" if parent_source == "JIRA" else "azure bug"),
            (record.get("Azure Feature", ""), "Azure Feature", "jira"),
            (record.get("Azure User Story", ""), "Azure User Story", "jira" if parent_source == "JIRA" else "azure_vpa"),
            (record.get("PTC Articles", ""), "PTC Article", "ptc_article"),
            (record.get("Incidents", ""), "Incident", "incident"),
        ):
            for entry in str(raw or "").split(","):
                entry = entry.strip()
                if not entry:
                    continue
                reference, _, environment = entry.partition("|")
                url = _links_for_list(reference, url_type)
                if url:
                    cross_rows.append((parent_source, parent_number, link_type, reference, environment, url))

    for row_idx, values in enumerate(cross_rows, 2):
        for col_idx, value in enumerate(values, 1):
            cell = cross.cell(row_idx, col_idx, value)
            cell.font = body_font
            cell.alignment = Alignment(vertical="top")
        cross.cell(row_idx, 6).hyperlink = values[5]
        cross.cell(row_idx, 6).font = link_font
    cross.auto_filter.ref = f"A1:F{len(cross_rows) + 1}"
    for column, width in zip("ABCDEF", (14, 18, 20, 18, 14, 58)):
        cross.column_dimensions[column].width = width
    cross.row_dimensions[1].height = 24

    meta = wb.create_sheet("Metadata")
    meta.sheet_view.showGridLines = False
    metadata_rows = [
        ("Unified search cross-link index", ""),
        ("Cross Link Schema", _UNIFIED_SCHEMA_VERSION),
        ("Refreshed", refreshed_at),
        ("Records", len(export_df)),
        ("Purpose", "Four source-specific datasets with precomputed forward and reverse cross-links for fast search loading."),
        ("Refresh rule", "The search module rebuilds this workbook when a source file is newer."),
    ]
    for r_idx, values in enumerate(metadata_rows, 1):
        for c_idx, value in enumerate(values, 1):
            meta.cell(r_idx, c_idx, value)
    meta["A1"].font = Font(name="Calibri", size=14, bold=True, color="233B50")
    for row in meta.iter_rows(min_row=2, max_row=len(metadata_rows), min_col=1, max_col=2):
        row[0].font = Font(name="Calibri", size=10, bold=True, color="233B50")
        row[1].font = body_font
    meta.column_dimensions["A"].width = 22
    meta.column_dimensions["B"].width = 90

    wb.calculation.fullCalcOnLoad = True
    wb.calculation.forceFullCalc = True
    wb.calculation.calcMode = "auto"
    wb.calculation.iterate = True
    wb.calculation.iterateCount = 100
    wb.calculation.iterateDelta = 0.001
    # Publish the workbook atomically. Request threads can continue reading the
    # previous unified dataset while a background rebuild is in progress.
    temporary_index = _UNIFIED_INDEX_PATH.with_suffix(".tmp.xlsx")
    wb.save(temporary_index)
    temporary_index.replace(_UNIFIED_INDEX_PATH)

    # Excel remains the human-readable history artifact.  Keep a local binary
    # companion for request-time reads; parsing the workbook costs 10+ seconds.
    cache_df = export_df.drop(columns=[
        "Record Link", "Azure Bug Links", "Azure Feature Links", "User Story Links", "PTC Article Links",
        "PTC Case Links", "Incident Links",
    ], errors="ignore").fillna("")
    temporary_cache = _UNIFIED_CACHE_PATH.with_suffix(".tmp.pkl")
    pd.to_pickle({"df": cache_df, "info": refreshed_at}, temporary_cache)
    temporary_cache.replace(_UNIFIED_CACHE_PATH)


def _index_is_stale():
    if not _UNIFIED_INDEX_PATH.exists():
        return True
    try:
        from openpyxl import load_workbook

        workbook = load_workbook(_UNIFIED_INDEX_PATH, read_only=True)
        sheet_names = set(workbook.sheetnames)
        if not {"AZURE", "SNOW", "PTC", "AOM", "JIRA", "Cross Links", "Metadata"}.issubset(sheet_names):
            workbook.close()
            return True
        # Schema migration guard: the dedicated Incidents column replaced the
        # earlier overloading of Azure/User Story/PTC Article columns.
        for source in ("AZURE", "SNOW", "PTC", "AOM", "JIRA"):
            headers = {cell.value for cell in next(workbook[source].iter_rows(max_row=1))}
            if "Incidents" not in headers or (source == "JIRA" and not {
                    "Azure Bug Links", "Azure Feature Links", "PTC Case Links", "Incident Links"
            }.issubset(headers)):
                workbook.close()
                return True
        metadata = {
            str(row[0].value or ""): str(row[1].value or "")
            for row in workbook["Metadata"].iter_rows(min_col=1, max_col=2)
        }
        if metadata.get("Cross Link Schema") != _UNIFIED_SCHEMA_VERSION:
            workbook.close()
            return True
        workbook.close()
    except Exception:
        return True
    index_mtime = _UNIFIED_INDEX_PATH.stat().st_mtime
    return any(path.exists() and path.stat().st_mtime > index_mtime for path in _SOURCE_PATHS)


def rebuild_unified_index():
    """Rebuild and return the unified workbook-backed dataset."""
    df, info = _build_data_from_sources()
    _write_unified_index(df, info)
    return df, info


def _refresh_unified_index_in_background():
    """Refresh stale materialized data without delaying an HTTP request."""
    if not _REFRESH_LOCK.acquire(blocking=False):
        return
    try:
        if _index_is_stale():
            rebuild_unified_index()
    except Exception:
        import logging
        logging.getLogger("search").exception("Background unified Search refresh failed")
    finally:
        _REFRESH_LOCK.release()


def schedule_unified_index_refresh():
    """Start one best-effort stale-data check/rebuild on a daemon thread."""
    if _REFRESH_LOCK.locked():
        return
    _Thread(
        target=_refresh_unified_index_in_background,
        name="search-unified-index-refresh",
        daemon=True,
    ).start()


def load_data():
    """Read prepared unified history; never rebuild it on the request thread."""
    with _INDEX_LOCK:
        # A normal page load must only consume materialized data. Source
        # freshness checks (including workbook schema inspection) and rebuilds
        # are owned by the backend scheduler and scraper-completion hooks.
        if not _UNIFIED_INDEX_PATH.exists():
            if _UNIFIED_CACHE_PATH.exists():
                cached = pd.read_pickle(_UNIFIED_CACHE_PATH)
                df = cached["df"].fillna("")
                info = cached["info"]
                return df.copy(), info
            raise FileNotFoundError(
                "Unified Search data is being prepared; retry shortly"
            )

        mtime = _UNIFIED_INDEX_PATH.stat().st_mtime
        if _INDEX_CACHE["df"] is not None and _INDEX_CACHE["mtime"] == mtime:
            return _INDEX_CACHE["df"].copy(), _INDEX_CACHE["info"]

        if (_UNIFIED_CACHE_PATH.exists()
                and _UNIFIED_CACHE_PATH.stat().st_mtime >= mtime):
            cached = pd.read_pickle(_UNIFIED_CACHE_PATH)
            df = cached["df"].fillna("")
            info = cached["info"]
            _INDEX_CACHE.update({"mtime": mtime, "df": df, "info": info})
            return df.copy(), info

        source_frames = pd.read_excel(
            _UNIFIED_INDEX_PATH,
            sheet_name=["AZURE", "SNOW", "PTC", "AOM", "JIRA"],
            engine="openpyxl",
        )
        df = pd.concat(source_frames.values(), ignore_index=True)
        df = df.fillna("")
        # Link-only columns are useful in Excel but are not part of the search UI contract.
        df = df.drop(columns=[
            "Record Link", "Azure Bug Links", "Azure Feature Links", "User Story Links", "PTC Article Links",
            "PTC Case Links", "Incident Links",
        ], errors="ignore")
        metadata = pd.read_excel(
            _UNIFIED_INDEX_PATH, sheet_name="Metadata", header=None, engine="openpyxl"
        )
        refreshed = metadata.loc[metadata[0].eq("Refreshed"), 1]
        info = refreshed.iloc[0] if not refreshed.empty else ""
        temporary_cache = _UNIFIED_CACHE_PATH.with_suffix(".tmp.pkl")
        pd.to_pickle({"df": df, "info": info}, temporary_cache)
        temporary_cache.replace(_UNIFIED_CACHE_PATH)
        _INDEX_CACHE.update({"mtime": mtime, "df": df, "info": info})
        return df.copy(), info


# -------------------------------
# LOAD GROUP FILTERS
# -------------------------------
def load_group_filters():

    df, _ = load_data()

    mapping_df = build_group_mapping(df)

    groups = get_available_groups(
        mapping_df
    )

    return groups


def load_group_users():

    import pandas as pd

    from pathlib import Path

    # Try user_group_mapping.csv first, fall back to group_mapping.csv
    csv_path = Path("data") / "user_group_mapping.csv"

    if not csv_path.exists():
        csv_path = Path("data") / "group_mapping.csv"

    if not csv_path.exists():
        return []

    df = pd.read_csv(csv_path)

    users = set()

    if "Name" in df.columns:

        df["Name"] = (
            df["Name"]
            .fillna("")
            .astype(str)
            .str.strip()
        )

        users.update(
            df["Name"]
            .tolist()
        )

    return sorted(
        x for x in users if x
    )
