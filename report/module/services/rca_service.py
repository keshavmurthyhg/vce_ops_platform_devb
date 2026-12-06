"""
rca_service.py
==============
Builds RCA sections using sentence classification + domain signals.

Approach:
  1. Expand compound sentences at causal connectors (Therefore / Hence / etc.)
  2. Classify each sentence: NOISE / ROOT_CAUSE / RESOLUTION / GENERAL
  3. Route classified sentences to the correct RCA section
  4. Rewrite problem statement from description fields with noise removed
  5. Append escalation/tracking note when Azure bug is referenced

FULLY OFFLINE — pure pip packages:
    pip install nltk scikit-learn

Setup: extract nltk_data_offline.zip into your project root:
    ops-platform/
        nltk_data/        ← extracted here
        report/
        common/
"""

import os
import re
import logging

logger = logging.getLogger("rca_service")


# ─────────────────────────────────────────────────────────────────────────────
# POINT NLTK AT PROJECT-LOCAL DATA FOLDER
# ─────────────────────────────────────────────────────────────────────────────

def _find_project_root():
    current = os.path.dirname(os.path.abspath(__file__))
    for _ in range(8):
        if os.path.isdir(os.path.join(current, "nltk_data")):
            return current
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent
    return None

_project_root = _find_project_root()
_PROJECT_NLTK = os.path.join(_project_root, "nltk_data") if _project_root else None

if _PROJECT_NLTK and os.path.isdir(_PROJECT_NLTK):
    import nltk as _nltk_cfg
    if _PROJECT_NLTK not in _nltk_cfg.data.path:
        _nltk_cfg.data.path.insert(0, _PROJECT_NLTK)
    logger.info("RCA: using local NLTK data at %s", _PROJECT_NLTK)
else:
    logger.warning("RCA: nltk_data not found — extract nltk_data_offline.zip into project root")


# ─────────────────────────────────────────────────────────────────────────────
# CLASSIFICATION SIGNAL LISTS
# ─────────────────────────────────────────────────────────────────────────────

# Sentences matching any of these → dropped entirely
_NOISE_SIGNALS = [
    # ── Hedging / personal opinion ──────────────────────────────────────────
    "i believe", "i think", "i feel", "maybe", "perhaps",
    # ── Cross-reference noise ─────────────────────────────────────────────
    "see for example", "also see", "see for", "for example",
    # ── Closing / admin statements ────────────────────────────────────────
    "i am closing", "closing the incident", "close the incident",
    "closing this", "closing ticket", "i am closing this",
    "as confirmed by jordan", "as confirmed by",
    # ── Pleasantries / social filler ──────────────────────────────────────
    "please close", "keep you posted", "will keep you posted",
    "as discussed", "hi team", "hi l2", "hi l3", "hi all", "hi everyone",
    "hello", "thanks", "thank you", "regards",
    "over teams", "over the team's chat", "over a call",
    "hope this helps", "kindly",
    # ── Action requests / questions ───────────────────────────────────────
    "please check", "please confirm", "please validate", "please review",
    "please test", "please proceed", "please look into",
    "can you check", "can you please", "can you confirm",
    "can you have a look", "could you please", "could you check",
    "would you please", "would you be able",
    "can you look", "please let me know", "let me know",
    "please advise", "please provide", "please share",
    # ── Status/tracking filler ─────────────────────────────────────────────
    "waiting for", "currently waiting", "waiting to",
    "call scheduled", "assigned to", "priority changed",
    "attachment", "attached",
    # ── Confirm-to-close / validation requests ────────────────────────────
    "please test and confirm", "test and confirm",
    "confirm to close", "confirm if", "please confirm if",
    "validate and close", "validate and confirm",
    "check and confirm", "verify and confirm",
    "test this and", "re-test", "retest",
    # ── Questions (sentences that are actual questions) ────────────────────
    # Handled separately by _is_question() function below
]

# Sentence-ending question patterns — strip interrogative sentences
_QUESTION_PATTERN = re.compile(r"\?\s*$")

# Person name attribution lines: "- Firstname Lastname (Work notes)"
# Also: "Firstname Lastname (Work notes) Hi L2, ..."
_NAME_PREFIX = re.compile(
    r"^\s*-?\s*[A-Z][a-z]+\s+[A-Z][a-z]+\s*\((?:Work notes|Additional comments|Resolution notes)\)",
    re.IGNORECASE,
)

def _is_noise_sentence(sent):
    """Return True if this sentence should be excluded from RCA output."""
    if len(sent) < 15:
        return True
    # Strip sentences that are pure questions
    if _QUESTION_PATTERN.search(sent.rstrip()):
        return True
    # Strip person-name attribution lines
    if _NAME_PREFIX.match(sent):
        return True
    if _NAME_LINE.match(sent):
        return True
    lower = sent.lower()
    if any(n in lower for n in _NOISE_SIGNALS):
        return True
    return False

# Sentences matching these → ROOT CAUSE section
_ROOT_CAUSE_SIGNALS = [
    "blocked by", "ootb", "delegate",
    "due to", "caused by", "root cause", "because",
    "identified", "investigation", "found that", "determined",
    "not configured", "not granted", "missing permission",
    "access control", "policy", "acl", "configuration issue",
    "after upgrade", "after windchill", "after wc",
    "was removed", "has been removed", "button was removed",
    "visibility is controlled", "controlled by",
]

# Sentences matching these → RESOLUTION section
_RESOLUTION_SIGNALS = [
    "acl needs", "needs to be created", "acl to be created", "new acl",
    "create acl", "grant permission", "granted permission",
    "permission needs to be", "modify permission granted",
    "validation was performed", "observation:", "observations:",
    "when modify permission", "when permission is granted",
    "option is visible", "user is able to see", "edit association option is visible",
    "workaround", "escalated to", "bug created", "feature created",
    "resolved", "fixed", "applied the fix", "correction applied",
]

# Splits compound sentences at causal connector words
_CAUSAL_SPLIT = re.compile(
    r"\s*\b(Therefore|Hence|As a result|Thus|Consequently|"
    r"To resolve this|To fix this)\b[,\s]+",
    re.IGNORECASE,
)
_CAUSAL_WORDS = re.compile(
    r"^(Therefore|Hence|As a result|Thus|Consequently|"
    r"To resolve this|To fix this)$",
    re.IGNORECASE,
)

# Name lines: "- Firstname Lastname (Work notes)"
_NAME_LINE = re.compile(r"^\s*-\s*[A-Z][a-z]+ [A-Z][a-z]+\s*\(")

# Ticket number references like "See 17358061"
_TICKET_REF = re.compile(r"\bSee\s+\d{5,}\b", re.IGNORECASE)

# Hedging phrases to strip from short description
_HEDGE_PARENS = re.compile(r"\s*\(maybe[^)]*\)", re.IGNORECASE)
_HEDGE_WORDS  = re.compile(r"\s*\bmaybe\b\s*", re.IGNORECASE)

_NOTE_HEADER = re.compile(
    r"(?:^|\n)\s*\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}\s+-\s+"
    r"[^\n]+?\s*\((?:Work notes|Additional comments|Resolution notes)\)\s*",
    re.IGNORECASE,
)

_TECHNICAL_CAUSE_SIGNALS = (
    "because", "due to", "caused by", "prevents", "preventing",
    "cannot be deleted", "could not be deleted", "deletion failed",
    "unable to", "associated through", "associated to", "link",
    "missing", "not configured", "already been deleted",
)

_FIRST_PERSON_SYMPTOM = re.compile(
    r"^\s*i(?:['’]m| am| cannot| can't| could not| was unable| have (?:the )?same problem| would like)",
    re.IGNORECASE,
)

_FIRST_PERSON_WORD = re.compile(
    r"\b(?:i|i['’]m|i['’]ve|me|my|mine|we|we['’]ve|us|our|ours)\b",
    re.IGNORECASE,
)


# ─────────────────────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────────────────────

def safe_text(val):
    if val is None:
        return ""
    val = str(val).strip()
    return "" if val.lower() in ("nan", "nat", "none") else val


def get_value(data, *keys):
    for k in keys:
        v = safe_text(data.get(k, ""))
        if v:
            return v
    return ""


def _clean_raw(text):
    """Strip timestamps, phone numbers, ticket refs; tag URLs for detection."""
    if not text:
        return ""
    text = re.sub(r"\d{4}-\d{2}-\d{2}[\s\d:]{0,9}", " ", text)
    # Tag azure/ptc URLs for resolution note detection, strip others
    text = re.sub(r"https?://dev\.azure\.com/\S+", "DEVLINK", text)
    text = re.sub(r"https?://\S+", " ", text)   # strip all other URLs cleanly
    text = re.sub(r"\+?\d[\d\s\-]{7,}", " ", text)
    text = _TICKET_REF.sub("", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _strip_note_metadata(text):
    """Remove ServiceNow journal headers while preserving the note content."""
    return _NOTE_HEADER.sub("\n", safe_text(text)).strip()


def _professionalize_statement(text):
    """Remove conversational first-person openings from an RCA statement."""
    text = safe_text(text)
    text = re.sub(r"^\s*i(?:['’]m| am)\s+", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^\s*i have\s+", "The support team has ", text, flags=re.IGNORECASE)
    text = re.sub(r"^\s*i\s+", "The support team ", text, flags=re.IGNORECASE)
    text = re.sub(r"^\s*we have\s+", "The support team has ", text, flags=re.IGNORECASE)
    text = re.sub(r"^\s*we\s+", "The support team ", text, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", text).strip()


def _explicit_root_cause(work_notes, comments):
    """Extract an engineer-authored Root cause label before heuristic analysis."""
    journals = "\n".join((
        _strip_note_metadata(work_notes),
        _strip_note_metadata(comments),
    ))
    matches = re.findall(r"(?im)^\s*root\s*cause\s*:\s*([^\n]+)", journals)
    if not matches:
        return ""

    cause = _professionalize_statement(matches[-1]).strip(" .")
    # Turn the common database flag notation into an explanatory causal statement.
    flag = re.fullmatch(
        r"([A-Za-z][\w$]*)\s+(?:column\s+)?([A-Za-z][\w$]*)\s+value\s+is\s+not\s+0",
        cause,
        flags=re.IGNORECASE,
    )
    if flag:
        table, column = flag.groups()
        return (
            f"The {table}.{column} database flag had a non-zero value, leaving the "
            "sandbox baseline marked for deletion and preventing the object checkout."
        )
    if cause:
        cause = cause[0].upper() + cause[1:]
        if cause[-1] not in ".!?":
            cause += "."
    return cause


def _root_cause_from_investigation(work_notes, comments):
    """Select and normalize the strongest technical finding from journals."""
    explicit = _explicit_root_cause(work_notes, comments)
    if explicit:
        return explicit

    candidates = []
    for position, sentence in enumerate(_expand_sentences(
        " ".join((_strip_note_metadata(work_notes), _strip_note_metadata(comments)))
    )):
        if _is_noise_sentence(sentence) or _FIRST_PERSON_SYMPTOM.match(sentence):
            continue
        lower = sentence.lower()
        if _FIRST_PERSON_WORD.search(sentence) and any(phrase in lower for phrase in (
            "unable to", "cannot", "can't", "could not", "error shown",
            "whenever i", "working on", "would like", "same problem",
        )):
            continue
        score = sum(1 for signal in _TECHNICAL_CAUSE_SIGNALS if signal in lower)
        if score:
            # Prefer a confirmed technical constraint over an earlier access blocker.
            score += 4 if any(phrase in lower for phrase in (
                "cannot be deleted", "could not be deleted", "deletion failed",
            )) else 0
            score += 3 if any(word in lower for word in ("prevents", "preventing")) else 0
            score += 2 if "associated" in lower and "link" in lower else 0
            score += 1 if "because" in lower else 0
            candidates.append((score, position, sentence.strip()))
    if not candidates:
        return ""

    sentence = max(candidates, key=lambda item: (item[0], item[1]))[2]
    sentence = re.sub(r"^(?:however|as a result)[,\s]+", "", sentence, flags=re.IGNORECASE)
    sentence = re.sub(r"\bwe (?:were |are )?unable to\b", "the operation could not", sentence, flags=re.IGNORECASE)
    sentence = re.sub(r"\bI have been attached[^.]*\.?", "", sentence, flags=re.IGNORECASE)
    sentence = _professionalize_statement(sentence).strip(" -")
    if sentence and sentence[-1] not in ".!?":
        sentence += "."
    return sentence


def _resolution_from_notes(resolution_notes):
    """Treat ServiceNow Resolution notes as the authoritative resolution."""
    notes = _strip_note_metadata(resolution_notes)
    if not notes:
        return ""

    azure_ids = re.findall(
        r"https?://dev\.azure\.com/\S*?/(?:edit|workitems?)/(\d+)",
        notes,
        flags=re.IGNORECASE,
    )

    # Remove journal signatures before joining lines into sentences.
    notes = re.sub(r"(?m)^\s*//[^\n]*$", "", notes)
    # Closure/acceptance is workflow metadata, not a technical resolution.
    notes = re.split(
        r"(?im)^\s*(?:closure notes?|incident closure|ticket closure)\s*:\s*",
        notes,
        maxsplit=1,
    )[0].strip()

    # Agents commonly put the final action below a Solution/Resolution heading.
    match = re.search(
        r"(?:^|\n)\s*(?:solution|resolution)\s*:\s*(.+)$",
        notes,
        flags=re.IGNORECASE | re.DOTALL,
    )
    selected = match.group(1) if match else notes
    selected = re.sub(r"https?://\S+", "", selected)
    selected = re.sub(r"\n\s*\n+", " ", selected)
    selected = re.sub(r"\s+", " ", selected).strip()

    kept = []
    for sentence in re.split(r"(?<=[.!?])\s+", selected):
        sentence = sentence.strip()
        lower = sentence.lower()
        if not sentence:
            continue
        if any(phrase in lower for phrase in (
            "i am closing", "we are closing", "closing the incident",
            "close the incident", "closed the incident", "incident will be closed",
            "ticket will be closed", "ticket was closed",
            "please find the bug details", "please find bug details",
            "please find the details below",
        )):
            continue
        # Remove conversational attribution without losing the technical action.
        sentence = re.sub(
            r"^as discussed with\s+[^,]+,\s*",
            "",
            sentence,
            flags=re.IGNORECASE,
        )
        sentence = re.sub(
            r"^as (?:confirmed|advised) by\s+[^,]+,\s*",
            "",
            sentence,
            flags=re.IGNORECASE,
        )
        sentence = sentence.strip()
        if sentence:
            kept.append(sentence)

    result = " ".join(_professionalize_statement(item) for item in kept).strip()
    if azure_ids and re.search(r"\b(?:bug|work item)\b", result, re.IGNORECASE):
        bug_id = azure_ids[0]
        result = re.sub(
            r"\b(?:a\s+)?bug\b(?!\s*\d)",
            f"Azure DevOps bug {bug_id}",
            result,
            count=1,
            flags=re.IGNORECASE,
        )
    return result


def _expand_sentences(text):
    """
    Tokenise text into sentences, then split each sentence at causal
    connectors (Therefore / Hence / etc.) so root cause and resolution
    parts of compound sentences are separated correctly.
    """
    text = _clean_raw(text)
    if not text:
        return []

    try:
        from nltk.tokenize import sent_tokenize
        raw_sents = sent_tokenize(text)
    except Exception:
        raw_sents = re.split(r"(?<=[.!?])\s+(?=[A-Z])", text)

    expanded = []
    for s in raw_sents:
        parts = _CAUSAL_SPLIT.split(s)
        clean_parts = [
            p.strip() for p in parts
            if p.strip()
            and not _CAUSAL_WORDS.match(p.strip())
            and len(p.strip()) > 20
        ]
        expanded.extend(clean_parts if clean_parts else [s.strip()])

    return expanded


def _classify(sent):
    """
    Classify a sentence into one of:
        NOISE / ROOT_CAUSE / RESOLUTION / GENERAL
    Uses the expanded _is_noise_sentence() which covers person names,
    questions, please/validate/confirm/close phrases.
    """
    if _is_noise_sentence(sent):
        return "NOISE"

    lower = sent.lower()

    if any(r in lower for r in _ROOT_CAUSE_SIGNALS):
        return "ROOT_CAUSE"
    if any(r in lower for r in _RESOLUTION_SIGNALS):
        return "RESOLUTION"

    return "GENERAL"


def _dedup(sentences, max_n):
    """Remove near-duplicate sentences, return up to max_n."""
    seen, out = set(), []
    for s in sentences:
        key = re.sub(r"\s+", " ", s.lower())[:70]
        if key in seen:
            continue
        seen.add(key)
        out.append(s)
        if len(out) >= max_n:
            break
    return out


# ─────────────────────────────────────────────────────────────────────────────
# PROBLEM STATEMENT BUILDER
# ─────────────────────────────────────────────────────────────────────────────

def _build_problem(data):
    """
    Build a clean, non-repetitive problem statement:
    - Short description (stripped of hedging like 'maybe')
    - Core user impact sentence from description
    Filters: 'I believe', ticket refs, 'See for example', repeated WC13 refs.
    """
    short_desc = get_value(data, "short description", "short_description")
    description = get_value(data, "description")

    # Clean short description — remove hedging but keep the technical context
    sd = _HEDGE_PARENS.sub("", short_desc).strip()
    sd = _HEDGE_WORDS.sub(" ", sd).strip()
    sd = re.sub(r"\s+", " ", sd).strip()

    desc_sents = _expand_sentences(description)

    chosen = []
    seen_concepts = set(sd.lower().split())

    for s in desc_sents:
        lower = s.lower()
        # Hard filters
        if (_classify(s) == "NOISE" or _FIRST_PERSON_SYMPTOM.match(s)
                or _FIRST_PERSON_WORD.search(s)):
            continue
        if "i believe" in lower or "i think" in lower:
            continue
        if "see for" in lower or "also see" in lower:
            continue
        if "devlink" in lower:
            continue
        if "cad side" in lower:
            continue
        # Avoid repeating wc13 / windchill 13 if already in sd
        if ("wc13" in lower or "windchill 13" in lower) and \
           ("wc13" in sd.lower() or "windchill 13" in sd.lower()):
            continue

        # Avoid high concept overlap with already chosen content
        words = set(s.lower().split())
        overlap = len(words & seen_concepts) / max(len(words), 1)
        if overlap > 0.55:
            continue

        chosen.append(s)
        seen_concepts |= words
        if len(chosen) >= 2:
            break

    parts = [sd] + chosen
    return " ".join(parts)


# ─────────────────────────────────────────────────────────────────────────────
# ROOT CAUSE BUILDER
# ─────────────────────────────────────────────────────────────────────────────

def _build_root_cause(sentences_by_tag):
    """
    Root cause = technical findings from investigation:
    - What is blocking / preventing the functionality
    - Why it happened (upgrade, config change, missing ACL, etc.)
    """
    root_sents = sentences_by_tag.get("ROOT_CAUSE", [])

    if not root_sents:
        return "The root cause could not be determined from the available notes. Further investigation is required."

    return " ".join(_dedup(root_sents, 3))


# ─────────────────────────────────────────────────────────────────────────────
# RESOLUTION BUILDER
# ─────────────────────────────────────────────────────────────────────────────

def _build_resolution(sentences_by_tag, raw_notes):
    """
    Resolution = what was done or needs to be done:
    - Fix applied / configuration change
    - Validation result
    - If not resolved: workaround or escalation note
    """
    res_sents = sentences_by_tag.get("RESOLUTION", [])

    # Include GENERAL sentences that describe concrete actions
    for s in sentences_by_tag.get("GENERAL", []):
        lower = s.lower()
        if any(kw in lower for kw in [
            "permission", "acl", "modify", "enable", "provide",
            "configure", "update", "apply", "create",
        ]):
            res_sents.append(s)

    res_final = _dedup(res_sents, 4)

    if not res_final:
        res_final = ["Resolution steps are pending. The issue has been escalated for further investigation."]

    # ── Append contextual closing note ────────────────────────────────────────
    notes_lower = raw_notes.lower()

    is_resolved   = any(w in notes_lower for w in [
        "resolved", "working now", "working fine", "confirmed working",
        "validation was performed", "user confirmed",
    ])
    has_azure_bug = "devlink" in notes_lower or (
        "azure" in notes_lower and any(w in notes_lower for w in ["feature", "bug", "work item"])
    )
    has_workaround = any(w in notes_lower for w in ["workaround", "alternative", "interim solution"])

    if is_resolved and has_azure_bug:
        res_final.append(
            "The fix has been validated successfully. "
            "An Azure DevOps feature has been created to track the permanent configuration change."
        )
    elif has_azure_bug and not is_resolved:
        res_final.append(
            "The issue has been escalated to the development team. "
            "An Azure DevOps feature has been raised to implement the required configuration change."
        )
    elif has_workaround:
        res_final.append(
            "A workaround has been identified. "
            "A permanent fix is pending and will be tracked through the development backlog."
        )

    return " ".join(_dedup(res_final, 5))


# ─────────────────────────────────────────────────────────────────────────────
# FALLBACK — used when no usable sentences are extracted
# ─────────────────────────────────────────────────────────────────────────────

def _fallback_root_cause(data):
    combined = "\n".join([
        get_value(data, "resolution notes", "resolution_notes"),
        get_value(data, "work notes",       "work_notes"),
        get_value(data, "additional comments", "additional_comments"),
    ])
    skip = {"validated", "working fine", "working now", "closing", "resolved"}
    lines = [l.strip() for l in combined.split("\n")
             if l.strip() and not any(s in l.lower() for s in skip)]
    return " ".join(lines[:2]) if lines else "Insufficient information available."


def _fallback_resolution(data):
    notes = get_value(data, "resolution notes", "resolution_notes")
    kws = ["resolved", "fixed", "applied", "validated", "working", "granted", "created"]
    lines = [l.strip() for l in notes.split("\n") if l.strip()]
    res = [l for l in lines if any(k in l.lower() for k in kws)]
    return " ".join((res or lines)[:2]) if (res or lines) else "Insufficient information available."


# ─────────────────────────────────────────────────────────────────────────────
# MAIN BUILDER
# ─────────────────────────────────────────────────────────────────────────────

def _build_rca_smart(data):
    res_notes   = get_value(data, "resolution notes",   "resolution_notes")
    work_notes  = get_value(data, "work notes",         "work_notes")
    comments    = get_value(data, "additional comments","additional_comments")

    raw_notes = " ".join(filter(None, [res_notes, work_notes, comments]))

    # Expand and classify all sentences from investigative fields
    all_sents = _expand_sentences(raw_notes)

    sentences_by_tag = {
        "ROOT_CAUSE": [],
        "RESOLUTION": [],
        "GENERAL":    [],
    }

    for s in all_sents:
        tag = _classify(s)
        if tag in sentences_by_tag:
            sentences_by_tag[tag].append(s)

    problem   = _build_problem(data)
    root = _root_cause_from_investigation(work_notes, comments)
    if not root:
        root = _build_root_cause(sentences_by_tag)

    resolution = _resolution_from_notes(res_notes)
    if not resolution:
        resolution = _build_resolution(sentences_by_tag, raw_notes)

    return {
        "problem_statement": problem,
        "root_cause":        root,
        "resolution":        resolution,
    }


# ─────────────────────────────────────────────────────────────────────────────
# PUBLIC INTERFACE
# ─────────────────────────────────────────────────────────────────────────────

def build_rca(data: dict) -> dict:
    """
    Builds RCA by classifying sentences from incident notes into
    Problem / Root Cause / Resolution sections.

    Falls back to simple extraction if classification yields no results.

    Args:
        data: incident dict with keys:
              short description, description,
              resolution notes, work notes, additional comments

    Returns:
        {"problem_statement": str, "root_cause": str, "resolution": str}
    """
    try:
        return _build_rca_smart(data)
    except Exception as exc:
        logger.warning("RCA smart build failed (%s) — using fallback", exc)
        short_desc = get_value(data, "short description", "short_description")
        return {
            "problem_statement": short_desc or "Insufficient information available.",
            "root_cause":        _fallback_root_cause(data),
            "resolution":        _fallback_resolution(data),
        }
