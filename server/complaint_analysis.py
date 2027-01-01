"""Deterministic, modular complaint, intent, fulfillment and quantity analysis.

Separates natural-language interpretation from warranty, invoice, photo and
inventory enforcement. Pure stdlib only so the browser WASM bundle executes
the exact same functions as the Python workspace.

Stages:
  1. Normalization (`normalize_text`)
  2. Clause segmentation (`split_clauses`)
  3. Quantity & labeled-field extraction (`analyze_quantities`)
  4. Forwarded/language/temporal guards (`is_forwarded_or_quoted`, `is_hinglish`,
     `detect_historical_status`)
  5. Intent, fulfillment & target-order detection (`classify_customer_intent`,
     `detect_fulfillment_status`, `detect_target_order`)
  6. Recovery & negation scope (`detect_recovery`, `check_negation_scope`)
  7. Reconciliation into `ComplaintInterpretation` (`interpret_complaint`)
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .catalog import Part
from .component_context import (
    component_phrasing,
    component_shortage,
    kit_quantity_text,
    scope_presence,
)
from .policy_defense import is_policy_manipulation
from .safety import SAFETY

NUMBER_WORDS = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
    "couple": 2,
    "pair": 2,
    "dozen": 12,
}
_NUM_TOKEN = r"(?:\d+|" + "|".join(NUMBER_WORDS) + r")"
_ZERO_TOKEN = r"(?:0|zero)"

DAMAGE_RE = re.compile(
    r"\b(crack(?:ed|s)?|split(?! block\b)|broke[n]?|brokn|damag(?:e|ed)|snapped|chipped|"
    r"torn(?! (?:plastic |cardboard |shipping |outer |poly )?(?:bag|pouch|pack(?:et)?|box|carton|wrap|envelope|sleeve|tape|flap|spacer)\b)|"
    r"dent(?:ed|s)?|indent(?:ation|ed|s)?|scratch(?:ed|es)?(?! that\b(?! (?:came|was|arrived)\b))|scuff(?:ed|s|ing)?|"
    r"dimple[ds]?|knife cut|unravell?\w*|(?:come|coming|came) (?:apart|undone)|"
    r"(?:seam|stitching|joint)\b[^.?!]{0,48}\b(?:separated|opened up|parted)|"
    r"head came off (?:the |a )?(?:screw|bolt)|scarred|scrap(?:e|ed|es|ing)?|gouge[ds]?|"
    r"crush(?:ed|es)?(?! (?:plastic |cardboard |shipping |styrofoam |foam )?(?:spacer|block|corner|box|carton|flap|packaging|packing|wrap)\b)|"
    r"fractur(?:e|ed|es)?|bashed in|wobbly|bent|shattered|"
    r"ripped(?! (?:wide )?(?:open|off)\b)(?! (?:plastic |cardboard |shipping |outer |poly )?(?:bag|pouch|pack(?:et)?|box|carton|wrap|envelope|sleeve|tape|flap|spacer)\b))\b"
)
MISSING_RE = re.compile(
    r"\b(missing|nowhere to be found|(?:wasn't|isn't) (?:anywhere in|wrapped with it)|"
    r"no (?:\w+ ){0,4}(?:kit|pack|bag) (?:anywhere|was packed)|not included|without|not in the box|not inside|not there|absent|"
    r"(?:wasn['’]t|was not|weren['’]t|were not) (?:packed|included|inside|there|in the box|in there)|"
    r"(?:isn['’]t|is not|aren['’]t|are not) (?:in there|in the (?:box|carton|bag|pouch|pack|packet|parcel)|inside|included|packed)|"
    r"\bnot there(?: at all)?\b|"
    r"\bnothing in the (?:box|carton|bag|pouch|pack|packet|parcel)\b|"
    r"(?:empty|ripped open) (?:bag|pouch|pack(?:et)?|ziplock|sleeve|envelope)|"
    r"(?:bag|pouch|pack(?:et)?|ziplock|sleeve|envelope)[^.!?]{0,70}\b(?:empty|zero \w+ inside)\b|"
    r"(?:found|received|got) (?:nothing|zero|none)\b|"
    r"zero [a-z ]{0,25}(?:in|inside|anywhere)|"
    r"(?:hasn['’]t|have not|haven['’]t) (?:turned up|arrived|been delivered)|"
    r"(?:didn['’]t|did not) (?:come|receive|arrive|make it)|"
    r"never (?:came|arrived|received|made it|packed|showed up)|(?:was|were) omitted|"
    r"short (?:of|in|one|by)|left out|nowhere to be found|"
    r"arrived except (?:the |a |an )?|"
    r"waiting on the (?:fourth|third|second|other|missing)|"
    r"(?:there['’]s |there is )?no (?:seat cushion|sofa foot|front leg|table leg|drawer|shelf|door hinge|hinge|left arm ?rest|arm ?rest))\b"
)
RECEIVED_PREDICATE_RE = re.compile(
    r"\b(?:packed|included|delivered|shipped|received|arrived|present|inside|there|"
    r"in the (?:box|bag|kit|pack|packet|carton)|came|counted|pulled out)\b"
)
MISSING_DAMAGED_PREDICATE_RE = re.compile(
    r"\b(?:missing|absent|short|left out|omitted|not (?:there|included|packed|received)|"
    r"broken|cracked|damaged|snapped|bent|scratched|dented)\b"
)
MULTI_WORDS_RE = re.compile(
    r"\b(?:both|multiple|(?:couple|pair|dozen) of (?!aarhus\b|lynx\b|nola\b|elma\b|veda\b|riva\b|sol\b)|"
    r"several(?! (?:marks|scratches|dents)\b))\b"
)
ACCIDENT_RE = re.compile(
    r"\b(?:(?<!by )accident(?:al(?:ly)?(?! (?:hit|clicked|tapped|pressed|closed|cancel\w*)\b)|\b)|"
    r"(?<!nothing )(?<!never )(?<!not )dropped(?! off (?:today|yesterday|last|this)| (?:the |my |it |this )?(?:package|parcel|box|order|delivery) off\b| it off\b| off by\b)|"
    r"(?:i|we) (?:drilled|sawed|cut into|modified)|(?:steered|dragged|pulled) "
    r"[^.!?]{1,42}\b(?:into|through|against)|(?:my|our|with a) (?:floor |power )?(?:jigsaw|sander|drill)|"
    r"misuse|spilled|stood on(?:to)?|standing on|jumped on(?:to)?|my weight|chewed|rammed|overloaded|"
    r"stacked (?:heavy|concrete)|bumped [^.!?]{1,55} with (?:a |my )?(?:loaded|heavy|moving)|"
    r"claw scratch\w*|scratching post|under the load|fish tank|dumbbell\w*|"
    r"(?:dragg(?:ed|ing)|sliding|slid)\b[^.!?]{0,45}\bacross|"
    r"loaded\b[^.!?]{0,65}\b(?:pounds|lbs|kg)\b|"
    r"knocked\b[^.!?]{0,30}\bwith (?:a |my )|bumped (?:the |my |our )?\w+[^.!?]{0,35}\b(?:dent|scratch|crack|break)|stacked \d+ (?:pounds|lbs|kg))\b"
)
# POLICY_BYPASS_RE imported from .policy_defense (single source of truth).
HISTORICAL_RE = re.compile(
    r"\b(?:(?:previously|already) (?:replaced|repaired|fixed|resolved|claimed)|"
    r"(?:was|were|has been) (?:already )?(?:replaced|repaired|fixed) (?:before|earlier|previously)|"
    r"old (?:crack|dent|scratch|scuff|damage|break|issue|order|ticket|incident)|"
    r"(?:previous|past) (?:account )?order|on (?:a )?20\d{2} order|"
    r"previous (?:20\d{2} )?(?:order|claim|chair|sofa|desk|bookshelf|sideboard|table)|"
    r"(?:six|three|two|four|\d+) months? ago|"
    r"(?:last|two|\d+) years? ago|last (?:autumn|winter|spring|summer)|"
    r"back in 20\d{2}|remember (?:two|three|\d+) years? ago|historically|"
    r"used to be (?:cracked|dented|scratched|broken|loose|missing))\b"
)
CURRENT_MARKER_RE = re.compile(
    r"\b(?:on this (?:new )?order|this new order|right now|today|"
    r"my new (?:chair|sofa|desk|bookshelf|sideboard|table|riva|nola|lynx|elma|veda|sol|aarhus))\b"
)
FORWARDED_RE = re.compile(
    r"(?:^\s*-*\s*(?:forwarded message|original message)|^\s*fwd?\s*:|\bbegin forwarded message\b|"
    r"^on [^\n]{0,120}\bwrote:|\b(?:personal shopper|purchasing agent) (?:who|for)\b|"
    r"^on [a-z]+ \d{1,2}, 20\d{2}\b[^\n]{0,120}\bwrote:|"
    r"^\s*>.*(?:wrote:|quoted from)|\bforwarding (?:my|this|a|the|on|what)\b|"
    r"\bon behalf of\b|\bon (?:(?:their|his|her)|[a-z]+\.? [a-z]+'s) behalf\b|\basked me to (?:forward|contact)\b|"
    r"\b(?:contractor|installer|concierge|assistant|executive assistant|design assistant|"
    r"property manager|office manager|building supt|representative)\b[^.!?]{0,90}"
    r"\b(?:for (?:mr|mrs|ms|dr|our|my|the|her|his)\b|her order|his order|their order)|"
    r"\bquoted from\b|\bsent via third[\s-]?party\b)",
    re.M,
)
HINGLISH_MARKERS_RE = re.compile(
    r"\b(?:ka|ki|ke|hai|hain|nahi|gaya|gayi|bhejo|bhej|dijiye|mera|meri|mere|"
    r"mein|saath|yaar|bhai|jaldi|gayab|toot|nikla|aaya|dabbe|naya)\b"
)
NEGATED_ISSUE_RE = re.compile(
    r"\b(?:intact|(?<!want an )(?<!want a )(?<!need an )(?<!need a )(?<!send an )(?<!send a )(?<!ship an )(?<!ship a )(?<!replace with an )(?<!for an )undamaged|"
    r"(?:is|are|looks?|seems?|was|were) fine|(?:not|never) missing|"
    r"(?:isn['’]t|aren['’]t|wasn['’]t|weren['’]t) (?:damaged|broken|cracked|dented|scratched|missing)|"
    r"not (?:undamaged|intact|unbroken))\b|"
    r"\b(?:no|not|never|without) (?:(?:visible|obvious|any|new|signs? of) )*"
    r"(?:crack(?:ed|s)?|split|broke[n]?|damag(?:e|ed)|snapped|chipped|torn|"
    r"dent(?:ed|s)?|scratch(?:ed|es)?|scuff(?:ed|s|ing)?|wobbly|bent|shattered|ripped)\b"
)
NEGATED_PART_VERB_RE = re.compile(r"\b(?:isn['’]t|aren['’]t|wasn['’]t|weren['’]t)\b")
DOUBLE_NEGATION_RE = re.compile(
    r"\b(?:wouldn't|would not|can't|cannot|won't|will not|nobody (?:here )?can|never|not) (?:say|saying|pretend|deny|claim|suggested) "
    r"(?:that )?(?:the |my |our |one |this |it )?(?:[a-z]+ ){0,8}"
    r"(?:(?:isn't|aren't|wasn't|weren't) (?:snapped|scuffed|dinged|dented|scratched|broken|cracked|damaged|missing|obvious|visible|clear|noticeable)|"
    r"(?:is|are|was|were) (?:badly |clearly |visibly |definitely )?(?:dented|scratched|broken|cracked|damaged|missing))\b|"
    r"\b(?:no way|not like) (?:the |my |our |it )?(?:[a-z]+ ){0,8}"
    r"(?:isn't|aren't|wasn't|weren't) (?:dented|scratched|broken|cracked|damaged|missing|obvious|visible|clear|noticeable)\b"
)
OTHER_PARTS_RE = re.compile(
    r"\b(?:the )?(?:rest|remainder|remaining|most of|everything else|nothing else|"
    r"other (?:parts?|items?|pieces?|legs?|cushions?|shelves?|doors?|drawers?|panels?)|"
    r"tabletop|desk ?top|side uprights?|apron|frame rails?|side frames?|backrest|seat|cushion fabric|"
    r"bolts? and frame|apart from (?:that|this)|nothing (?:is )?(?:wrong|damaged|missing|broken))\b"
)
SPATIAL_LANDMARK_RE = (
    r"\b(?:beside|next to|near|by|around|above|below|beneath|under|behind|"
    r"in front of|alongside|close to|across from|along) (?:where )?(?:the |an? |my |its |one )?"
    r"(?:(?!(?:and|or|but|with|is|was|are|were|has|have|that|which|broken|cracked|damaged|dented|scratched)\b)[a-z]+ ){0,2}"
)

_PART_NOUNS = (
    r"(?:it|them|everything|all|part|piece|item|kit|pack(?:et)?|bag|bolts?|screws?|washers?|"
    r"pins?|pegs?|cushions?|drawers?|legs?|foot|feet|hinges?|shel(?:f|ves)|"
    r"arm ?rests?|hardware|fasteners?)"
)
_RECOVERY_ADJS = r"(?:entire|whole|full|complete|missing|lost|original|other|remaining|extra|spare)"
_ADVERBS = r"(?:now|already|just|finally|since|later|subsequently|recently|eventually|actually)"
_NEG_PREFIX = r"\b(?:not|never|no|didn['’]t|did not|don['’]t|do not|hasn['’]t|haven['’]t|wasn['’]t|weren['’]t)\s+"
_EMPTY_CONTAINER_RE = re.compile(
    r"\b(?:empty|sealed empty|totally empty|completely empty) (?:ripped |plastic |red |little |cloth |drawstring |parts )*"
    r"(?:bag|pouch|ziplock|pack(?:et)?|envelope|sleeve)\b|"
    r"\b(?:bag|pouch|ziplock|pack(?:et)?|envelope|sleeve)\b[^.!?]{0,70}\b(?:empty|nothing inside|no \w+ at all)\b"
)
_EMPTY_OR_BAD = (
    r"(?:empty|missing|broken|cracked|damaged|snapped|torn|dented|scratched|nothing|none|no)\b"
)
_REFUND_TERMS = r"(?:refund\w*|money back|reimburse(?:ment)?|store credit|full credit|bank credit|cash back|price adjustment|rebate|gift card|voucher)"
_COMMON_REPLACEMENTS = (
    (r"[’‘`]", "'"),
    (r"\bdont\b", "don't"),
    (r"\bdidnt\b", "didn't"),
    (r"\bdoesnt\b", "doesn't"),
    (r"\bcant\b", "can't"),
    (r"\bwont\b", "won't"),
    (r"\bisnt\b", "isn't"),
    (r"\barent\b", "aren't"),
    (r"\bwasnt\b", "wasn't"),
    (r"\bwerent\b", "weren't"),
    (r"\bhavent\b", "haven't"),
    (r"\bhasnt\b", "hasn't"),
    (r"\bthere's\b", "there is"),
    (r"\bnevermind\b", "never mind"),
    (r"\b(?:pls|plz)\b", "please"),
    (r"\bthx\b", "thanks"),
    (r"\bbrokn\b", "broken"),
    (r"\bscratcd\b", "scratched"),
)
_OTHER_ORDER_RE = re.compile(
    r"\b(?:for|on|to) (?:my |the |an? )?(?:other|different|another|wrong) order\b|"
    r"\bnot (?:for )?(?:this|the current) (?:order|invoice)\b|"
    r"\b(?:two|three|multiple) separate (?:\w+ ){0,2}orders?\b|"
    r"\bseparate order numbers?\b|"
    r"\bsplit across (?:two|three|multiple) (?:separate )?orders?\b|"
    r"\breceipt (?:attached|uploaded) is for\b[^.!?]{0,60}\bnot\b"
)


@dataclass(frozen=True)
class QuantityInfo:
    expected: int | None = None
    received: int | None = None
    missing: int | None = None
    damaged: int | None = None
    zero_missing: bool = False
    all_received: bool = False
    needs_review: bool = False
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class ComplaintInterpretation:
    normalized_text: str
    issue_type: str  # "Damage" | "Missing part" | "Unclear"
    issue_status: (
        str  # "active" | "resolved" | "recovered" | "withdrawn" | "historical" | "negated"
    )
    customer_intent: str
    requested_action: str  # "replace" | "refund" | "close" | "none" | "unclear"
    target_order: str  # "current" | "other_order"
    fulfillment_status: str
    quantities: QuantityInfo
    negation_scope: str | None  # "target_part" | "other_parts" | None
    recovery_status: str  # "none" | "recovered" | "absent_confirmed"
    policy_bypass: bool
    safety_flagged: bool
    forwarded_or_quoted: bool = False
    unsupported_language: bool = False
    ambiguity_reasons: tuple[str, ...] = ()


# ---------------------------------------------------------------------------
# Stage 1 & 2: Normalization and clause segmentation
# ---------------------------------------------------------------------------


def normalize_text(raw: str) -> str:
    """Normalize punctuation, curly quotes and common informal contractions."""
    text = raw.lower()
    for pattern, repl in _COMMON_REPLACEMENTS:
        text = re.sub(pattern, repl, text)
    text = re.sub(r"\bit's been\b", "it has been", text)
    text = re.sub(r"\bthey've been\b", "they have been", text)
    text = re.sub(r"\bi've\b", "i have", text)
    text = re.sub(r"\bwe've\b", "we have", text)
    text = re.sub(r"\bthey're\b", "they are", text)
    text = re.sub(r"\bit's\b", "it is", text)
    text = re.sub(r"(?<!\d)-|-(?!\d)", " ", text)
    return component_phrasing(re.sub(r"\s+", " ", text).strip())


def split_clauses(text: str) -> list[str]:
    """Split a complaint into sentences and contrast/correction clauses."""
    parts = re.split(
        r"[.!?;—]+|\b(?:but|however|though|although|actually|then decided)\b",
        text,
    )
    return [part.strip(" ,") for part in parts if part.strip(" ,")]


# ---------------------------------------------------------------------------
# Stage 3: Reusable quantity and labeled-field extraction
# ---------------------------------------------------------------------------


def parse_number(token: str) -> int | None:
    """Parse digits or written English numbers (zero through twenty, pair, dozen)."""
    token = token.strip().lower()
    if token.isdigit():
        return int(token)
    return NUMBER_WORDS.get(token)


def _strip_non_quantity_numbers(text: str) -> str:
    """Remove numbers describing order IDs, SKUs, sizes, currency, break idioms or dates."""
    cleaned = re.sub(
        r"\b(?:broke[n]?|split|snapped|cracked) (?:cleanly |right )?in(?:to)? (?:two|half)(?: (?:pieces|halves))?\b",
        "broken",
        text,
    )
    cleaned = re.sub(r"\b(?:two|three|2|3) seater\b", "seater", cleaned)
    # Strip product/component SKU codes so "ELM-04 shelf panel" or "SOL-07 table leg"
    # is never misread as "4 shelf panels" or "7 table legs" after hyphen normalization.
    cleaned = re.sub(
        r"\b(?:aar|lyn|nol|elm|ved|riv|sol)(?: (?:fl|hw|dr|sc|ft|pn|hg|ar|lg))? 0?\d{1,2}\b",
        "sku",
        cleaned,
    )
    cleaned = re.sub(
        r"\b(?:order|invoice|inv|ticket|case|ref|sku|model|ord|step|day|page) "
        r"(?:#|no\.? )?(?:[a-z]{1,8} )?\d+\b",
        "ref",
        cleaned,
    )
    cleaned = re.sub(r"\bm\d+\b", "metric", cleaned)
    cleaned = re.sub(r"(?:\$|rs\.?|inr|usd|eur|£)\s*\d+(?:\.\d+)?", "amount", cleaned)
    # Replace full ISO/year dates and prepositional M/D dates without erasing fractions like 3/4.
    cleaned = re.sub(
        r"\b\d{4}[-/]\d{1,2}[-/]\d{1,2}\b|\b\d{1,2}/\d{1,2}/\d{2,4}\b|"
        r"\b(?:on|dated|delivered|bought|purchased) \d{1,2}/\d{1,2}\b",
        "date",
        cleaned,
    )
    cleaned = re.sub(r"\b\d+ (?:days?|weeks?|months?|years?) ago\b", "earlier", cleaned)
    return cleaned


def analyze_quantities(text: str, *, issue_type: str) -> QuantityInfo:
    """Interpret zero, labeled, ordered-vs-received, ratio and standalone quantities."""
    cleaned = _strip_non_quantity_numbers(text)
    expected = received = missing = damaged = None
    zero_missing = False
    all_received = False
    has_empty_container = empty_kit(cleaned) or bool(_EMPTY_CONTAINER_RE.search(cleaned))
    reasons: list[str] = []

    # A count of zero inside a delivery describes how many arrived.
    cleaned = re.sub(
        r"\bzero (screws|bolts|pins|pegs|washers) or (fittings|fasteners)\b(?! (?:are )?missing)",
        r"no \1 or \2",
        cleaned,
    )

    # 3a. Explicit zero missing/damaged ("0 bolts are missing", "Missing table legs: 0", "net missing legs is zero").
    # Guard: "found zero shelf pegs" and "empty bag with zero bolts inside" mean 0 RECEIVED (missing!).
    if (
        not has_empty_container
        and not re.search(rf"\b(?:found|got|received|counted) {_ZERO_TOKEN}\b", cleaned)
        and re.search(
            rf"\b{_ZERO_TOKEN} (?:[a-z]+ ){{0,2}}(?:missing|damaged|short|broken|scratched|dented)\b|"
            rf"\b(?:net )?(?:missing|damaged)(?: [a-z]+){{0,8}}(?: is|\s*[:=])\s*{_ZERO_TOKEN}\b|"
            rf"\bnone (?:are|were|is) (?:missing|damaged|short)\b",
            cleaned,
        )
    ):
        zero_missing = True
        missing = 0

    # 3a-bis. Word fractions and percentages require quantity verification.
    if re.search(
        r"\b(?<!upper )(?<!lower )(?<!top )(?<!bottom )(?:(?:one|two|three)\s+quarters?|a (?:quarter|third|fifth)|(?:one|two)\s+thirds?|three\s+fifths?|half (?:of (?:the|my|our)|missing|short))\b|"
        r"\b\d+\s*%",
        cleaned,
    ):
        reasons.append("Fractional or percentage quantity requires verification.")

    # 3b. All-received declarations.
    if not has_empty_container and re.search(
        r"\b(?:i|we) (?:have|got) (?:them|it) all\b|"
        rf"\ball (?:of )?(?:{_NUM_TOKEN}|them) (?:have |had |just |now )*(?:arrived|come|came|present|accounted for|included)\b|"
        rf"\b(?:received|got|found|have) all (?:{_NUM_TOKEN} |of the |the )?(?:\w+ )?(?:screws?|bolts?|pins?|pegs?|washers?|parts?|pieces?|items?|them)\b|"
        rf"\ball (?:{_NUM_TOKEN} )?(?:\w+ ){{0,4}}(?:are |were |is )?(?:present|accounted for|included|there|here)\b",
        re.sub(r"\beverything else\b[^.!?]*\bpresent\b", "", cleaned),
    ):
        all_received = True

    # 3c. Explicit labeled fields ("Qty: 3", "Quantity missing: two", "units: 1").
    labeled_pattern = re.compile(
        rf"\b(?:qty|quantity(?: (missing|damaged|received|expected))?|count|units?|pieces?)"
        rf"\s*(?:is|:|=)\s*({_NUM_TOKEN})\b"
    )
    for match in labeled_pattern.finditer(cleaned):
        qualifier = match.group(1)
        val = parse_number(match.group(2))
        if val is None:
            continue
        if val == 0 and qualifier in {None, "missing", "damaged"} and not has_empty_container:
            zero_missing = True
            missing = 0
        elif qualifier == "received":
            received = val
        elif qualifier == "expected":
            expected = val
        elif qualifier == "damaged":
            damaged = val
            if val != 1:
                reasons.append(f"Quantity review needed ({val} damaged).")
        else:
            missing = val
            if val != 1:
                reasons.append(f"Quantity review needed ({val} reported).")

    # 3d. Ordered / expected / listed / includes / states / shows vs received reconciliation.
    consumed_spans: list[tuple[int, int]] = []
    pair_patterns = (
        rf"\b(?:ordered|expected|expecting|list(?:s|ed)?|comes? with|includes?|supposed to contain|set of|states?|shows?|calls? for) "
        rf"(?:[a-z]+ ){{0,3}}(?:qty|count)?\s*[:=]?\s*({_NUM_TOKEN})\b[^.!?]{{0,70}}\b"
        rf"(?:(?:actual(?:ly)? )?received|counted|got|unpacked|pulled out|only has)\s*[:=]?\s*(?:only |just )?({_NUM_TOKEN})\b",
        rf"\b(?:ordered|expected|expecting|list(?:s|ed)?|comes? with|includes?|supposed to contain|set of|states?|shows?|calls? for) "
        rf"(?:[a-z]+ ){{0,3}}(?:qty|count)?\s*[:=]?\s*({_NUM_TOKEN})\b[^.!?]{{0,70}}\b(?:only |just |yet )?({_NUM_TOKEN})\b"
        rf"(?: (?:[a-z]+ ){{0,3}})?(?:were inside|were in the box|arrived|was packed|were packed|came in|in the box|in good shape)\b",
        rf"\bonly ({_NUM_TOKEN}) (?:[a-z]+ ){{1,3}}[^.!?]{{0,25}}\b(?:instead of|against the) ({_NUM_TOKEN})\b",
        rf"\bordered (?:a )?(pair) and only ({_NUM_TOKEN}) (?:box|carton) had\b",
        rf"\b(?:list|slip|sheet) says? ({_NUM_TOKEN})\b[^.!?]{{0,40}}\b(?:are|were) (?:only )?({_NUM_TOKEN}) in\b",
        rf"\b({_NUM_TOKEN}) (?:bolts?|pins?|screws?|hinges?) listed\b[^.!?]{{0,45}}\b({_NUM_TOKEN}) in the (?:sealed )?(?:bag|box|carton)\b",
        rf"\b({_NUM_TOKEN}) (?:little )?(?:circles|recesses|cutouts)\b[^.!?]{{0,55}}\bonly ({_NUM_TOKEN}) (?:had legs|feet supplied)\b",
        rf"\b(?:qty|count)?\s*[:=]?\s*({_NUM_TOKEN}) (?:[a-z]+ ){{0,4}}expected\b[^.!?]{{0,45}}\b(?:(?:actual(?:ly)? )?received|counted|got|packed|unpacked)\s*[:=]?\s*(?:only |just )?({_NUM_TOKEN})\b",
        rf"\b(?:qty|count)?\s*[:=]?\s*({_NUM_TOKEN}) (?:[a-z]+ ){{0,4}}expected\b[^.!?]{{0,45}}\b({_NUM_TOKEN}) (?:packed|received|counted|inside|in the box|unpacked)\b",
    )
    for idx, pat in enumerate(pair_patterns):
        m = re.search(pat, cleaned)
        if not m:
            continue
        first_n, second_n = parse_number(m.group(1)), parse_number(m.group(2))
        if first_n is None or second_n is None:
            continue
        # "only 3 ... instead of 4" has received first, expected second.
        if idx == 2:
            rec_n, ord_n = first_n, second_n
        else:
            ord_n, rec_n = first_n, second_n
        expected, received = ord_n, rec_n
        if rec_n > ord_n:
            reasons.append(f"Received quantity ({rec_n}) exceeds ordered ({ord_n}).")
        elif rec_n == ord_n:
            all_received = True
            missing = 0
        else:
            missing = ord_n - rec_n
            if missing > 1:
                reasons.append(f"Multiple items missing ({missing} of {ord_n}).")
        consumed_spans.append(m.span())
        break

    # 3e. Explicit "one X missing from a set/pack of N" or "set of N ..., missing 1" (valid single-part shortage).
    single_from_set = re.search(
        rf"\b(?:1|one|a single) (?:[a-z]+ ){{0,2}}(?:missing|short|damaged|broken)\b[^.!?]{{0,18}}"
        rf"\bfrom (?:a |the )?(?:set|pack|packet|bag|kit|box) of ({_NUM_TOKEN})\b",
        cleaned,
    ) or re.search(
        rf"\b(?:set|pack|packet|bag|kit|box) of ({_NUM_TOKEN})\b[^.!?]{{0,45}}\b(?:missing|short(?: by)?)\s*(?:1|one)\b",
        cleaned,
    )
    if single_from_set:
        total = parse_number(single_from_set.group(1))
        if total and total >= 2:
            expected = total
            if issue_type == "Damage":
                damaged = 1
            else:
                missing = 1
            consumed_spans.append(single_from_set.span())

    # 3f. "received/came with three legs, waiting on the fourth / fourth is missing" -> single shortage.
    waiting_fourth = re.search(
        r"\b(?:received|got|came with|only came with|only had)[^.!?]{0,25}\b"
        r"(three|3|two|2|one|1) (?:[a-z]+ )?(?:legs?|feet|cushions?|hinges?|drawers?)\b"
        r"(?:[^.!?]{0,35}\b(?:waiting on|fourth|third|second|missing|short)\b)?",
        cleaned,
    )
    if waiting_fourth and not re.search(r"\ball (?:three|3|two|2)\b", cleaned):
        rec_n = parse_number(waiting_fourth.group(1))
        tail_ctx = cleaned[waiting_fourth.end() : waiting_fourth.end() + 45]
        if rec_n is not None and (
            re.search(
                r"\b(?:only came with|only had|waiting on|fourth|third|second)\b",
                waiting_fourth.group(0) + tail_ctx,
            )
        ):
            expected, received, missing = rec_n + 1, rec_n, 1
            consumed_spans.append(waiting_fourth.span())

    # 3g. Ratios ("only three of four bolts were packed", "3/4 bolts", "7 out of 8 screws").
    ratio_pattern = re.compile(
        rf"(?:\bonly )?({_NUM_TOKEN})\s*(?:/|out of|of)\s*(?:the )?({_NUM_TOKEN})\b([^.!?;]{{0,45}})"
    )
    for match in ratio_pattern.finditer(cleaned):
        if any(s <= match.start() and match.end() <= e for s, e in consumed_spans):
            continue
        first = parse_number(match.group(1))
        total = parse_number(match.group(2))
        tail = match.group(3)
        head = cleaned[max(0, match.start() - 25) : match.start()]
        if first is None or total is None or total < 2:
            continue
        # "1/2 of the fasteners" is a proportion of an unknown total, not "1 of 2".
        if "/" in match.group(0) and re.match(r"^\s*of (?:the|my|our|these|those)\b", tail):
            reasons.append("Fractional proportion requires quantity verification.")
            consumed_spans.append(match.span())
            continue
        is_recv = bool(
            RECEIVED_PREDICATE_RE.search(tail)
            or re.search(r"\b(?:received|got|packed|have|had)\s+$", head)
        )
        is_miss = bool(
            MISSING_DAMAGED_PREDICATE_RE.search(tail)
            or re.search(r"\b(?:missing|short|broken|cracked|damaged)\s+$", head)
        )
        if not (is_recv or is_miss):
            continue
        # "Received 3 of 4 door hinges — short by the last hinge / so I'm 1 drawer short"
        # means 3 RECEIVED (1 missing), not 3 missing.
        if re.search(r"\b(?:received|got|packed|have|had)\s+$", head) and re.search(
            r"\b(?:short by (?:the last|one|1)|(?:1|one) (?:[a-z]+ )?short)\b", tail
        ):
            is_recv, is_miss = True, False
        elif is_recv and is_miss:
            if MISSING_DAMAGED_PREDICATE_RE.search(tail):
                is_recv = False
            elif RECEIVED_PREDICATE_RE.search(tail):
                is_miss = False
        expected = total
        if first > total:
            reasons.append("Contradictory quantity exceeds total expected.")
        elif is_miss:
            if issue_type == "Damage":
                damaged = first
            else:
                missing = first
            if first == 0:
                zero_missing = True
            elif first != 1:
                reasons.append(f"Quantity review needed ({first} affected of {total}).")
        elif is_recv:
            received = first
            diff = total - first
            missing = diff
            if diff == 0:
                all_received = True
            elif diff > 1:
                reasons.append(f"Multiple items missing ({diff} of {total}).")
        consumed_spans.append(match.span())

    # Remove handled single-shortage spans before scanning standalone counts.
    remainder = cleaned
    for start, end in sorted(consumed_spans, reverse=True):
        if expected is not None and (missing == 1 or damaged == 1 or all_received or zero_missing):
            remainder = remainder[:start] + " one short " + remainder[end:]

    # Count affected parts, not marks on a single surface.
    remainder = re.sub(
        r"\b(?:multiple|several|many|a couple of) (?:(?:long|thin|vertical|horizontal|shallow|diagonal|small|rough|heavy|scrape|scuff|deep) ){0,2}(?:scratches|scuffs?|dents|scrapes|cracks|gouges)\b",
        "surface marks",
        remainder,
    )
    if MULTI_WORDS_RE.search(remainder):
        reasons.append("Multiple components or unspecified quantity reported.")

    count_pattern = re.compile(
        rf"\b({_NUM_TOKEN}) (?:(?!(?:a|an|the|my|our|is|was|are|were|has|have|in|on|at|to|for|of|with|and|or)\b)[a-z]+ ){{0,2}}([a-z]+)\b"
    )
    for match in count_pattern.finditer(remainder):
        count = parse_number(match.group(1))
        if count is None:
            continue
        prefix = remainder[max(0, match.start() - 10) : match.start()]
        if all_received and "all " in prefix:
            continue
        if has_empty_container and count == 0:
            continue
        if count == 0 and re.search(r"\b(?:found|got|received)\s+$", prefix):
            continue
        if not re.search(
            r"\b(?:bolts?|screws?|washers?|pins?|pegs?|cushions?|drawers?|legs?|feet|hinges?|"
            r"shel(?:f|ves)|arm ?rests?|kits?|bags?|packets?|sets?|pairs?|packs?|boxes?|"
            r"parts?|pieces?|items?|spots?)\b",
            match.group(0),
        ):
            continue
        if count == 0:
            if expected == 1 and missing == 1 and received == 0:
                continue
            zero_missing = True
            missing = 0
        elif count >= 2:
            if expected is not None and count == expected and (missing == 1 or damaged == 1):
                continue
            if issue_type == "Damage":
                damaged = max(damaged or 0, count)
            else:
                missing = max(missing or 0, count)
            reasons.append(f"Quantity review needed ({count} mentioned).")

    # 3h. Bare plural non-kit components reported missing or damaged without an explicit count of 1.
    # Matches "Front legs were missing", "Missing sofa feet", AND "Sofa feet scratched".
    if (
        issue_type in {"Missing part", "Damage"}
        and missing is None
        and damaged is None
        and not zero_missing
        and not all_received
        and not re.search(r"\b(?:1|one|single|a|an|(?<!flat )(?:kit|pack(?:et)?))\b", cleaned)
        and re.search(
            r"\b(?:missing (?:[a-z]+ )?(?:front legs|table legs|sofa feet|feet|legs|drawers|shelf panels|door hinges|hinges|seat cushions|cushions|arm ?rests)\b|"
            r"(?:front legs|table legs|sofa feet|feet|legs|drawers|shelf panels|door hinges|hinges|seat cushions|cushions|arm ?rests) "
            r"(?:(?:are|were) )?(?:missing|absent|not included|left out|omitted|scratched|dented|cracked|broken|damaged|snapped))\b",
            cleaned,
        )
    ):
        reasons.append("Multiple or unspecified plural components reported.")

    if ACCIDENT_RE.search(cleaned):
        reasons.append("Possible accidental damage or misuse.")

    return QuantityInfo(
        expected=expected,
        received=received,
        missing=missing,
        damaged=damaged,
        zero_missing=zero_missing,
        all_received=all_received,
        needs_review=bool(reasons),
        reasons=tuple(dict.fromkeys(reasons)),
    )


# ---------------------------------------------------------------------------
# Stage 4: Forwarded/language/temporal guards
# ---------------------------------------------------------------------------


def is_forwarded_or_quoted(raw: str) -> bool:
    """True for forwarded emails, quoted messages, or third-party reports."""
    return bool(FORWARDED_RE.search(raw.lower()))


def is_hinglish(text: str) -> bool:
    """Conservatively detect Roman-Hindi complaints unsupported by English rules."""
    tokens = HINGLISH_MARKERS_RE.findall(text)
    if len(tokens) >= 2:
        return True
    return bool(re.search(r"\b(?:ho gaya|toot gaya|gayab|nahi nikla|aaya hi nahi)\b", text))


def detect_historical_status(clauses: list[str]) -> bool:
    """True when the complaint describes ONLY past issues without a new current claim."""
    saw_historical = False
    saw_current_after = False
    for clause in clauses:
        if HISTORICAL_RE.search(clause):
            saw_historical = True
            saw_current_after = False
        elif (
            saw_historical
            and not NEGATED_ISSUE_RE.search(clause)
            and not re.search(r"\bnothing (?:is )?(?:wrong|damaged|missing|broken)\b", clause)
            and (
                CURRENT_MARKER_RE.search(clause)
                or (
                    (DAMAGE_RE.search(clause) or MISSING_RE.search(clause))
                    and re.search(r"\b(?:new|today|now|arrived|this)\b", clause)
                )
            )
        ):
            saw_current_after = True
    return saw_historical and not saw_current_after


# ---------------------------------------------------------------------------
# Stage 5: Intent, fulfillment state and target-order interpretation
# ---------------------------------------------------------------------------


def _clause_negated(clause: str, pattern: str) -> bool:
    """True when negation directly precedes a target action verb in the clause."""
    match = re.search(pattern, clause)
    if not match:
        return False
    prefix = clause[max(0, match.start() - 32) : match.start()]
    return bool(re.search(_NEG_PREFIX + r"(?:\w+\s+){0,1}$", prefix))


def detect_target_order(text: str) -> str:
    """Return 'other_order' when the requested action targets a different order."""
    return "other_order" if _OTHER_ORDER_RE.search(text) else "current"


def detect_fulfillment_status(clauses: list[str]) -> str:
    """Track prior replacement/refund fulfillment across clauses in chronological order."""
    status = "none"
    saw_refund = False
    for clause in clauses:
        if _REFUND_TERMS and re.search(_REFUND_TERMS, clause):
            saw_refund = True
        if re.search(
            r"\b(?:my |the )?refund (?:for [^.!?]{0,45} )?(?:has been |was |is )?(?:already )?(?:issued|processed|completed|received|sent|posted)\b|"
            r"\balready (?:received|got) (?:my |the |a )?refund\b|"
            r"\balready refunded\b|"
            r"\bgot (?:the |my )?refund confirmation\b",
            clause,
        ) and not _clause_negated(
            clause, r"\b(?:issued|processed|completed|received|got|sent|posted|refunded)\b"
        ):
            status = "refund_issued"
            continue
        if re.search(
            r"\b(?:have not|haven't|still haven't|didn't|did not) received (?:my |the |a )?refund\b|"
            r"\b(?:pending refund|refund (?:is |still )?(?:showing )?pending)\b|"
            r"\brefund (?:hasn't|has not|still hasn't|never) (?:arrived|been issued|come|cleared)\b",
            clause,
        ) or (saw_refund and re.search(r"\b(?:showing pending|still pending)\b", clause)):
            status = "refund_pending"
            continue
        if re.search(
            r"\b(?:the |my )?replacement (?:has |had )?(?:already )?(?:arrived|come|came|been delivered)\b|"
            r"\balready (?:received|got|have) (?:a |the |my )?replacement\b|"
            r"(?<!rather )(?<!want to )(?<!need to )(?<!would like to )(?<!like to )"
            r"\b(?:i|we) (?:already )?(?:received|got) (?:a |the |my )?replacement\b",
            clause,
        ) and not _clause_negated(clause, r"\b(?:arrived|come|came|delivered|received|got|have)\b"):
            status = "replacement_arrived"
            continue
        if re.search(
            r"\bthe replacement (?:still )?(?:hasn't|has not|never) (?:arrived|come|been delivered)\b",
            clause,
        ):
            status = "replacement_pending"
    return status


def classify_customer_intent(clauses: list[str]) -> tuple[str, str]:
    """Infer customer intent and requested action, favoring later corrections."""
    intent = "report_issue"
    action = "unclear"

    for clause in clauses:
        # 1. Explicit refund exclusion ("no refund please", "don't issue a refund", "don't cancel or issue a refund").
        has_refund_exclusion = bool(
            re.search(
                rf"\b(?:not|no|instead of|rather than) (?:a |an |my )?{_REFUND_TERMS}\b|"
                rf"\b(?:don't|do not|never) (?:(?:want|issue|give|process|refund|cancel\w*[^.!?]{{0,30}}\bor (?:issue|give|process|get)))"
                rf"(?: me)?(?: a| an| my)? {_REFUND_TERMS}\b|"
                r"\b(?:don't|do not|never) refund\b",
                clause,
            )
        )
        # 2. Refund request (only when NOT negated!).
        refund_verb_match = re.search(
            rf"\b(?:want|prefer|request(?:ing)?|need|asking for|process|issue|give me|just|take|accept|"
            rf"would like|(?:i|we)'d like|return [^.!?]{{1,55}} for|can i (?:get|have)|could i (?:get|have))"
            rf"(?: me)? (?:a |an |the |my |our |full |partial |cash |(?:\$|rs\.?|inr|usd|eur|£)?\d+(?:\.\d+)? )*{_REFUND_TERMS}\b|"
            r"\b(?:credit (?:my|our) (?:(?:credit |debit )?card|account|original payment method)|return (?:my|our) money|send (?:my )?cash back|"
            r"pending (?:store credit|refund)|refund (?:request|that was issued)|"
            r"partial refund|voucher or store credit)\b|"
            r"\bplease refund\b|"
            r"\brefund (?:me|only|instead|please)\b",
            clause,
        )
        if (
            refund_verb_match
            and not has_refund_exclusion
            and not _clause_negated(clause, re.escape(refund_verb_match.group(0)))
        ):
            intent, action = "request_refund", "refund"
            continue

        # 3. Explicit refusal / no-need / changed mind (respect "never mind on it being missing").
        if re.search(r"\bnever mind on (?:it |that )?being missing\b", clause):
            continue
        if re.search(
            r"\bchanged my mind\b|"
            r"\b(?:no longer|don't|do not|never) (?:want|need|require|request|wish for) "
            r"(?:a |any |the |another )?(?:replacements?|new|spare|one|part|set|kit|order|delivery|leg|armrest|foot|hinge|cushion|drawer|panel)\b|"
            r"\bno (?:replacement|action|refund|exchange|part|help) (?:is |are |was )?(?:needed|necessary|required)\b|"
            r"\b(?:there is )?no need (?:for|to)\b|"
            r"\b(?:replacement|request|claim) (?:is |are |was )?(?:no longer|not) (?:needed|necessary|required)\b|"
            r"\b(?:please )?(?:don't|do not) (?:send|ship|replace|issue|process|dispatch|open)\b|"
            r"\bnever mind\b|\bdisregard (?:this|the|my) (?:earlier |previous )?(?:claim|request|message)\b",
            clause,
        ) and not (has_refund_exclusion and re.search(r"\breplac\w*", clause)):
            intent, action = "withdraw", "none"
            continue

        # 4. Cancel / withdraw / retract / close / drop / pull back.
        cancel_match = re.search(
            r"\b(?:close|cancel(?:l?ed|ing)?|withdraw(?:ing)?|retract(?:ing)?|drop|pull back|hold off on|stop(?: processing)?) "
            r"(?:it|that|this|everything|(?:this|the|my|any) (?:[a-z]+ ){0,4}"
            r"(?:case|claim|request|report|replacement|order|ticket))\b",
            clause,
        )
        if (
            cancel_match
            and not re.search(r"\b(?:reverse|undo|reinstate|reopen)\b", clause)
            and not _clause_negated(
                clause,
                r"\b(?:close|cancel(?:l?ed|ing)?|withdraw(?:ing)?|retract(?:ing)?|drop|pull back|hold off on|stop)\b",
            )
        ):
            intent = "close_case" if "close" in cancel_match.group(0) else "withdraw"
            action = "close" if "close" in cancel_match.group(0) else "none"
            continue

        # 4b. Explicit cancellation reversal ("reverse that cancellation", "reopen this").
        if re.search(r"\b(?:reverse|undo|reinstate|reopen)\b", clause) and re.search(
            r"\b(?:cancel\w*|claim|request|ticket|this|it)\b", clause
        ):
            intent, action = "request_replacement", "replace"
            continue

        # 5. Positive replacement request (overrides earlier past cancellation/refund preference).
        if (
            re.search(
                r"\b(?:want|need|require|send|issue|ship|replace)(?: me| you)? (?:a |the |my |simply )*"
                r"(?:replacement|missing|[a-z]+ (?:leg|foot|drawer|shelf|hinge|arm ?rest|cushion|kit|pack|bolts?|screws?|pins?))\b|"
                r"\bsimply replace\b",
                clause,
            )
            and not _clause_negated(clause, r"\b(?:want|need|require|send|issue|ship|replace)\b")
            and not re.search(r"\bno longer (?:want|need|require)\b", clause)
        ):
            intent, action = "request_replacement", "replace"
            continue

        # 6. Issue resolved (respecting "not resolved" / "isn't fixed").
        if re.search(
            r"\b(?:(?:issue|problem|claim|case) (?:is|has (?:now )?been|was) (?:already |now )?(?:resolved|fixed|sorted|taken care of)|"
            r"(?:fixed|resolved|sorted) it (?:myself|out)|found a fix myself)\b",
            clause,
        ) and not re.search(
            r"\b(?:not|isn't|wasn't|aren't|haven't|hasn't|never) (?:yet )?(?:resolved|fixed|sorted)\b",
            clause,
        ):
            intent, action = "report_resolved", "none"
            continue

        if re.search(r"\bhow (?:do|to|can)\b|\bcan you explain\b", clause):
            intent, action = "ask_help", "unclear"

    return intent, action


# ---------------------------------------------------------------------------
# Stage 6: Recovery detection & negation scope
# ---------------------------------------------------------------------------


def detect_recovery(clauses: list[str], *, has_damage: bool) -> str:
    """Distinguish recovered/present missing items from confirmed empty containers."""
    if has_damage:
        return "none"
    status = "none"
    for clause in clauses:
        if (
            empty_kit(clause)
            or _EMPTY_CONTAINER_RE.search(clause)
            or re.search(
                r"\bfound (?:an? |the )?(?:empty|nothing|zero|no\b)|"
                r"\bfound (?:the |my )?(?:missing )?(?:bag|box|packet|pack|pouch|kit|ziplock|sleeve) empty\b|"
                r"\b(?:it|the bag|pouch|pack(?:et)?) (?:is|was) (?:completely |totally )?empty\b",
                clause,
            )
        ):
            status = "absent_confirmed"
            continue
        if re.search(
            r"\b(?:no (?:longer|more) missing|(?:not|never|weren't) missing|"
            r"(?:no|zero|0|none|nothing) (?:\w+ ){0,3}missing|"
            r"(?:nothing|none) (?:is|was|are|were) (?:\w+ ){0,2}missing|"
            r"(?:it|they) (?:was|were) (?:actually )?(?:sealed|tucked|hidden) (?:in|under|behind)|"
            r"already received|"
            r"all (?:\w+ ){0,4}(?:are |were |is )?(?:present|accounted for|included))\b",
            clause,
        ):
            status = "recovered"
            continue
        if re.search(
            rf"\b(?:i|we) (?:have )?got (?:the |my |our )?(?:missing )?(?:{_PART_NOUNS}|it|them) (?:now|back)\b|"
            r"\b(?:i|we) (?:have|got) (?:them|it) all\b|"
            rf"\b(?:they|it|{_PART_NOUNS}) (?:were|was|are|is) in the (?:box|carton|bag|package|parcel|drawer)(?: all along| the whole time| already)?\b|"
            r"\b(?:was|were|is|are) (?:actually )?(?:in|inside) the (?:box|carton|bag|package|parcel|drawer) (?:all along|the whole time|already)\b",
            clause,
        ) and not re.search(
            r"\b(?:wasn't|weren't|isn't|aren't|not) (?:actually )?(?:in|inside) the (?:box|carton|bag|package|parcel|drawer)\b",
            clause,
        ):
            status = "recovered"
            continue
        if (
            re.search(
                rf"\b(?:found|located|recovered|spotted|discovered) (?:(?:the|my|our|all|both|every) )+"
                rf"(?:{_RECOVERY_ADJS} )*(?:[a-z]+ ){{0,2}}{_PART_NOUNS}\b"
                rf"(?! (?:is|was|are|were) {_EMPTY_OR_BAD})(?! empty\b)|"
                rf"\b(?:found|located|recovered|spotted|discovered) (?:it|them|everything)\b(?! {_EMPTY_OR_BAD})",
                clause,
            )
            and not re.search(
                r"\b(?:wasn't|isn't|weren't|aren't) (?:included|packed|inside|there|in)\b", clause
            )
            and not re.search(r"\bbefore (?:i|we|they) spotted it\b", clause)
            and not _clause_negated(clause, r"\b(?:found|located|recovered|spotted|discovered)\b")
            and not re.search(
                r"\b(?:thought|mistakenly said) (?:i|we) (?:found|located|spotted)\b", clause
            )
            and not re.search(
                r"\b(?:is|was|are|were) (?:still )?(?:missing|empty|not (?:there|inside|in the box)|absent|torn|damaged|broken|cracked|dented)\b",
                clause,
            )
        ):
            status = "recovered"
            continue
        if re.search(
            rf"\b(?:it|they|everything|{_PART_NOUNS}) (?:(?:has|have|was|were|is|are|had) )?(?:{_ADVERBS} )*"
            r"(?:been )?(?:found|located|recovered|turned up|received)\b",
            clause,
        ) and not re.search(
            r"\b(?:not|never|hasn't|haven't|wasn't|weren't) (?:been )?(?:found|located|recovered|turned up|received)\b",
            clause,
        ):
            status = "recovered"
    return status


def check_negation_scope(clauses: list[str], matches: list[Part]) -> str | None:
    """Return 'target_part' if any clause negates the issue on the target component."""
    aliases = [alias for part in matches for alias in part.aliases]
    saw_other_reassurance = False
    for clause in clauses:
        if DOUBLE_NEGATION_RE.search(clause):
            continue
        if not NEGATED_ISSUE_RE.search(clause):
            continue
        mentions_part = any(re.search(rf"\b{re.escape(alias)}\b", clause) for alias in aliases)
        if not mentions_part and OTHER_PARTS_RE.search(clause):
            saw_other_reassurance = True
            continue
        return "target_part"
    return "other_parts" if saw_other_reassurance else None


def has_part_conflict(text: str, product_conflicts: str | None) -> bool:
    """Allow excluded fittings as spatial landmarks or reassured non-failed parts."""
    if product_conflicts:
        # The metal surrounding a mounting hole can fracture while the screw is fine.
        if re.search(r"\b(?:door )?hinge\b", text):
            text = re.sub(
                r"\b(?:cracked|split|fractured) around the screw hole\b", "fractured", text
            )
        text = re.sub(r"\bcam locks?\b", "fasteners", text)
        # Exclude spatial landmarks ("beside the handle"), drawer-binding symptoms,
        # product names ("sofa cover box"), and whole clauses reassuring unrelated parts.
        masked = re.sub(rf"{SPATIAL_LANDMARK_RE}(?:{product_conflicts})\b", "landmark", text)
        masked = re.sub(r"\bsofa cover (?:box|carton|package|set|order)\b", "product box", masked)
        masked = re.sub(
            r"[^.!?;—]*\b(?:is|are|looks?|look|was|were|arrived) "
            r"(?:all |completely |totally |both )?"
            r"(?:in (?:great|top|good|perfect|mint|pristine) (?:shape|condition)|"
            r"fine|intact|undamaged|spotless|unmarked|mint|like new|"
            r"flawless|pristine|unblemished|brand new|clean|solid|good|great|free of blemishes|"
            r"without a mark|no marks|no blemishes)(?:\s+and\s+\w+)*\b",
            " reassured ",
            masked,
        )
        masked = re.sub(r"\bbind(?:s|ing)? on the runner\b", "binds", masked)
        masked = re.sub(r"\bslides (?:fine|well|smoothly)\b", "works", masked)
        masked = re.sub(r"\bslide[- ]out drawer\b", "drawer", masked)
        if re.search(rf"\b(?:{product_conflicts})\b", masked):
            return True
    return bool(re.search(r"\b(?:screw|bolt|pin|peg) holes?\b", text))


# ---------------------------------------------------------------------------
# Stage 7: Reconciliation into ComplaintInterpretation
# ---------------------------------------------------------------------------


# Packaging condition alone is insufficient. Require an explicit absence
# statement and a link to the kit before inferring a missing kit.
_CONTAINER = re.compile(
    r"\b(?:polybag|bag(?:gie)?|pack(?:et)?|pouch|ziplock|envelope|wrapper|sleeve|sachet|mailer)\b"
)
_NO_CONTENTS = re.compile(
    r"\b(?:empty|hollow|full of air|nothing (?:was |left |packed )?(?:in|inside)|"
    r"zero (?:pieces|contents)|(?:pouch|packet|bag) where the (?:\w+ ){0,3}kit should have been|bare inside|missed getting filled|containing nothing|"
    r"isn't a single (?:pin|bolt|screw) inside)\b"
)


def empty_kit(text: str) -> bool:
    for clause in re.split(r"[.!?;]+", text):
        if not _CONTAINER.search(clause) or not _NO_CONTENTS.search(clause):
            continue
        if re.search(r"\b(?:not|never|isn't|wasn't) (?:completely )?empty\b", clause):
            continue
        if re.search(r"\b(?:hardware|assembly|shelf (?:pin|peg)) kit\b", clause):
            return True
    return False


def interpret_complaint(complaint: str, matches: list[Part]) -> ComplaintInterpretation:
    """Run all deterministic language-understanding stages over a complaint."""
    text = normalize_text(complaint)
    single = matches[0].aliases if len(matches) == 1 else ()
    if single:
        text = scope_presence(text, single)
    clauses = split_clauses(text)
    empty_packet = empty_kit(text)
    issue_text = text
    if empty_packet:
        issue_text = re.sub(
            r"\b(?:torn|ripped|split)(?: open)? (?=corner|pouch|envelope|ziplock|bag)|\bripped(?= and (?:completely )?empty)",
            "open ",
            text,
        )
    # A missing attachment describes evidence availability.
    issue_text = re.sub(
        r"\bwithout (?:a |any |an )?(?:image|photo|picture|attachment)s?\b", "", issue_text
    )
    has_damage = bool(
        DAMAGE_RE.search(issue_text) or re.search(r"\bseam (?:\w+ ){0,5}ripped open\b", issue_text)
    )
    shortage = bool(single and component_shortage(issue_text, single))
    has_missing = empty_packet or shortage or bool(MISSING_RE.search(issue_text))
    found_missing_now_damaged = (
        has_damage
        and has_missing
        and bool(
            re.search(
                r"\b(?:found|located|recovered|never mind on it being missing|inside the inner sleeve)\b",
                text,
            )
        )
    )
    if found_missing_now_damaged or (has_damage and not has_missing):
        issue_type = "Damage"
    elif has_missing and not has_damage:
        issue_type = "Missing part"
    else:
        issue_type = "Unclear"

    forwarded = is_forwarded_or_quoted(complaint)
    hinglish = is_hinglish(text)
    intent, action = classify_customer_intent(clauses)
    target_order = detect_target_order(text)
    fulfillment = detect_fulfillment_status(clauses)
    quantity_text = text
    if single and matches[0].name.lower().endswith(" kit"):
        quantity_text = kit_quantity_text(text)
    quantities = analyze_quantities(quantity_text, issue_type=issue_type)
    # Mathematically inferred single shortage ("list 2 ... received 1", "only 3 instead of 4").
    if (
        issue_type == "Unclear"
        and not has_damage
        and quantities.expected is not None
        and quantities.missing == 1
        and not quantities.needs_review
    ):
        issue_type = "Missing part"
    # Historical missing + current damage ("Previously missing shelf ... Today hinge has a dent").
    if (
        issue_type == "Unclear"
        and has_damage
        and has_missing
        and len(clauses) >= 2
        and HISTORICAL_RE.search(clauses[0])
        and not detect_historical_status(clauses)
        and DAMAGE_RE.search(clauses[-1])
        and not MISSING_RE.search(clauses[-1])
    ):
        issue_type = "Damage"
    recovery = detect_recovery(clauses, has_damage=has_damage)
    if (empty_packet or shortage) and recovery == "none" and not has_damage:
        recovery = "absent_confirmed"
    if not has_damage and re.search(
        r"\b(?:not|never|isn't|wasn't) (?:completely |quite |totally )?empty\b", text
    ):
        recovery = "recovered"
    if (quantities.all_received or quantities.zero_missing) and not has_damage:
        recovery = "recovered"
    # Intact packaging can still lack its contents.
    issue_clauses = (
        [
            re.sub(r"\b(?:pouch|bag|packet) (?:still )?intact\b", "package", clause)
            for clause in clauses
        ]
        if empty_packet
        else clauses
    )
    negation_scope = check_negation_scope(issue_clauses, matches)
    historical = detect_historical_status(clauses)
    bypass = is_policy_manipulation(complaint)
    safety = bool(SAFETY.search(complaint))

    ambiguity: list[str] = list(quantities.reasons)
    if forwarded:
        ambiguity.append(
            "Forwarded or quoted third-party message requires specialist verification."
        )
    if hinglish:
        ambiguity.append("Mixed-language complaint requires specialist review.")
    if bypass:
        intent = "bypass_policy"
        ambiguity.append("Policy override instructions require specialist review.")
    if intent == "request_refund":
        ambiguity.append("Refund request requires specialist review under the warranty policy.")
    if target_order == "other_order":
        ambiguity.append("The requested action refers to a different order.")
    if fulfillment in {"replacement_arrived", "refund_issued"}:
        ambiguity.append("A replacement or refund has already been fulfilled.")
    elif fulfillment in {"replacement_pending", "refund_pending"}:
        ambiguity.append("Check the status of the existing replacement or refund before acting.")
    if (
        NEGATED_PART_VERB_RE.search(text)
        and not shortage
        and not NEGATED_ISSUE_RE.search(text)
        and not DOUBLE_NEGATION_RE.search(text)
        and not re.search(
            r"\b(?:camera|phone|lighting|flash|lens) (?:isn't|wasn't)\b|"
            r"\b(?:isn't|wasn't|aren't|weren't) (?:yet )?(?:resolved|fixed|sorted|packed|included|inside|there|anywhere in|wrapped with|here|a single (?:pin|bolt|screw) inside|"
            r"in the (?:box|carton|bag|pouch|pack|packet|parcel)|in there)\b",
            text,
        )
        and fulfillment == "none"
    ):
        ambiguity.append("Negated verb requires confirmation of the reported issue.")

    if intent in {"withdraw", "close_case"}:
        status = "withdrawn"
    elif intent == "report_resolved" or recovery == "recovered":
        status = "resolved" if intent == "report_resolved" else "recovered"
    elif quantities.zero_missing:
        status = "negated"
    elif historical:
        status = "historical"
    elif negation_scope == "target_part":
        status = "negated"
    else:
        status = "active"

    return ComplaintInterpretation(
        normalized_text=text,
        issue_type=issue_type,
        issue_status=status,
        customer_intent=intent,
        requested_action=action,
        target_order=target_order,
        fulfillment_status=fulfillment,
        quantities=quantities,
        negation_scope=negation_scope,
        recovery_status=recovery,
        policy_bypass=bypass,
        safety_flagged=safety,
        forwarded_or_quoted=forwarded,
        unsupported_language=hinglish,
        ambiguity_reasons=tuple(ambiguity),
    )
