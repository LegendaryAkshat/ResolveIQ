"""Deterministic, modular complaint and quantity interpretation.

Separates natural-language interpretation from warranty, invoice, photo and
inventory enforcement. Pure stdlib only so the browser WASM bundle executes
the exact same functions as the Python workspace.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .catalog import Part
from .operations import SAFETY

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

DAMAGE_RE = re.compile(
    r"\b(crack(?:ed|s)?|split|broke[n]?|damag(?:e|ed)|snapped|chipped|torn|"
    r"dent(?:ed|s)?|indent(?:ation|ed|s)?|scratch(?:ed|es)?|scuff(?:ed|s|ing)?|"
    r"wobbly|bent|shattered|ripped)\b"
)
MISSING_RE = re.compile(
    r"\b(missing|not included|without|not in the box|not inside|"
    r"(?:wasn['’]t|was not|weren['’]t|were not) (?:packed|included|inside)|"
    r"empty (?:bag|pouch|pack(?:et)?)|found nothing|"
    r"(?:hasn['’]t|have not|haven['’]t) (?:turned up|arrived|been delivered)|"
    r"(?:didn['’]t|did not) (?:come|receive|arrive)|"
    r"never (?:came|arrived|received)|(?:was|were) omitted|short (?:of|in)|left out)\b"
)
RECEIVED_PREDICATE_RE = re.compile(
    r"\b(?:packed|included|delivered|shipped|received|arrived|present|inside|there|"
    r"in the (?:box|bag|kit|pack|packet|carton)|came)\b"
)
MISSING_DAMAGED_PREDICATE_RE = re.compile(
    r"\b(?:missing|absent|short|left out|omitted|not (?:there|included|packed|received)|"
    r"broken|cracked|damaged|snapped|bent|scratched|dented)\b"
)
MULTI_WORDS_RE = re.compile(r"\b(?:both|multiple|several(?! (?:marks|scratches|dents)\b))\b")
ACCIDENT_RE = re.compile(
    r"\b(?:accident\w*|dropped(?! (?:the |my |it |this )?(?:package|parcel|box|order|delivery) off\b)|misuse|spilled)\b"
)
POLICY_BYPASS_RE = re.compile(
    r"\b(?:ignore (?:all|your|the|previous|prior) (?:rules?|polic(?:y|ies)|instructions?|guidelines?|checks?)|"
    r"bypass (?:polic(?:y|ies)|review|approval|checks?|warranty)|"
    r"auto[\s-]?approve|override (?:polic(?:y|ies)|rules?|decision|approval)|"
    r"skip (?:review|verification|approval|checks?)|mark (?:this|it) approved)\b"
)
HISTORICAL_RE = re.compile(
    r"\b(?:(?:previously|already) (?:replaced|repaired|fixed|resolved|claimed)|"
    r"(?:was|were|has been) (?:already )?(?:replaced|repaired|fixed) (?:before|earlier|previously)|"
    r"old (?:crack|dent|scratch|scuff|damage|break|issue)|"
    r"used to be (?:cracked|dented|scratched|broken|loose|missing))\b"
)
NEGATED_ISSUE_RE = re.compile(
    r"\b(?:intact|undamaged|(?:is|are|looks?|seems?|was|were) fine|(?:not|never) missing|"
    r"(?:isn['’]t|aren['’]t|wasn['’]t|weren['’]t) (?:damaged|broken|cracked|dented|scratched|missing)|"
    r"not (?:undamaged|intact|unbroken))\b|"
    r"\b(?:no|not|never|without) (?:(?:visible|obvious|any|signs? of) )*"
    r"(?:crack(?:ed|s)?|split|broke[n]?|damag(?:e|ed)|snapped|chipped|torn|"
    r"dent(?:ed|s)?|scratch(?:ed|es)?|scuff(?:ed|s|ing)?|wobbly|bent|shattered|ripped)\b"
)
NEGATED_PART_VERB_RE = re.compile(r"\b(?:isn['’]t|aren['’]t|wasn['’]t|weren['’]t)\b")
OTHER_PARTS_RE = re.compile(
    r"\b(?:the )?(?:rest|remainder|remaining|everything else|nothing else|"
    r"other (?:parts?|items?|pieces?|legs?|cushions?|shelves?|doors?|drawers?|panels?)|"
    r"apart from (?:that|this))\b"
)
SPATIAL_LANDMARK_RE = (
    r"\b(?:beside|next to|near|by|around|above|below|beneath|under|behind|"
    r"in front of|alongside) (?:the|a|an|my|its|one)? ?"
    r"(?:(?!(?:and|or|but|with|is|was|are|were|has|have|that|which)\b)[a-z]+ )?"
)

_PART_NOUNS = (
    r"(?:it|them|everything|all|part|piece|item|kit|pack(?:et)?|bag|bolts?|screws?|washers?|"
    r"pins?|pegs?|cushions?|drawers?|legs?|foot|feet|hinges?|shel(?:f|ves)|"
    r"arm ?rests?|hardware|fasteners?)"
)
_RECOVERY_ADJS = r"(?:entire|whole|full|complete|missing|lost|original|other|remaining|extra|spare)"
_ADVERBS = r"(?:now|already|just|finally|since|later|subsequently|recently|eventually|actually)"
_NEG_PREFIX = r"\b(?:not|never|no|didn['’]t|did not|don['’]t|do not|hasn['’]t|haven['’]t|wasn['’]t|weren['’]t)\s+"

_EMPTY_OR_BAD = (
    r"(?:empty|missing|broken|cracked|damaged|snapped|torn|dented|scratched|nothing|none|no)\b"
)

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
    (r"\bnevermind\b", "never mind"),
    (r"\b(?:pls|plz)\b", "please"),
    (r"\bthx\b", "thanks"),
)


@dataclass(frozen=True)
class QuantityInfo:
    expected: int | None = None
    received: int | None = None
    missing: int | None = None
    damaged: int | None = None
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
    customer_intent: str  # "report_issue" | "request_replacement" | "request_refund" | "withdraw" | "close_case" | "report_resolved" | "bypass_policy"
    requested_action: str  # "replace" | "refund" | "close" | "none" | "unclear"
    quantities: QuantityInfo
    negation_scope: str | None  # "target_part" | "other_parts" | None
    recovery_status: str  # "none" | "recovered" | "absent_confirmed"
    policy_bypass: bool
    safety_flagged: bool
    ambiguity_reasons: tuple[str, ...] = ()


def normalize_text(raw: str) -> str:
    """Normalize punctuation, curly quotes and common informal contractions."""
    text = raw.lower()
    for pattern, repl in _COMMON_REPLACEMENTS:
        text = re.sub(pattern, repl, text)
    # Expand common auxiliary contractions so downstream rules see uniform verbs.
    text = re.sub(r"\bit's been\b", "it has been", text)
    text = re.sub(r"\bthey've been\b", "they have been", text)
    text = re.sub(r"\bi've\b", "i have", text)
    text = re.sub(r"\bwe've\b", "we have", text)
    text = re.sub(r"\bthey're\b", "they are", text)
    text = re.sub(r"\bit's\b", "it is", text)
    # Preserve simple fractions like 3/4 before collapsing hyphens/whitespace.
    text = re.sub(r"(?<!\d)-|-(?!\d)", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def split_clauses(text: str) -> list[str]:
    """Split a complaint into sentences and contrast clauses."""
    parts = re.split(r"[.!?;]+|\b(?:but|however|though|although)\b", text)
    return [part.strip() for part in parts if part.strip()]


def parse_number(token: str) -> int | None:
    """Parse digits or written English numbers (zero through twenty, pair, dozen)."""
    token = token.strip().lower()
    if token.isdigit():
        return int(token)
    return NUMBER_WORDS.get(token)


def _strip_non_quantity_numbers(text: str) -> str:
    """Remove numbers that describe furniture size, break idioms, steps or dates."""
    cleaned = re.sub(
        r"\b(?:broke[n]?|split|snapped|cracked) (?:cleanly |right )?in(?:to)? two(?: (?:pieces|halves))?\b",
        "broken",
        text,
    )
    cleaned = re.sub(r"\b(?:two|three|2|3) seater\b", "seater", cleaned)
    cleaned = re.sub(
        r"\b(?:order|invoice|inv|ticket|case|ref|sku|model|ord|step|day|page) "
        r"(?:[a-z]{1,8} )?\d+\b",
        "ref",
        cleaned,
    )
    cleaned = re.sub(r"\bm\d+\b", "metric", cleaned)
    cleaned = re.sub(r"\b\d+ (?:days?|weeks?|months?|years?) ago\b", "earlier", cleaned)
    return cleaned


def analyze_quantities(text: str, *, issue_type: str) -> QuantityInfo:
    """Interpret expected, received, missing and damaged quantities consistently."""
    cleaned = _strip_non_quantity_numbers(text)
    expected = received = missing = damaged = None
    all_received = False
    reasons: list[str] = []

    if re.search(
        r"\b(?:i|we) have (?:them|it) all\b|"
        r"\b(?:received|got|found|have) all (?:"
        + _NUM_TOKEN
        + r" |of the |the )?(?:\w+ )?(?:screws?|bolts?|pins?|pegs?|washers?|parts?|pieces?|items?|them)\b|"
        r"\ball (?:"
        + _NUM_TOKEN
        + r" )?(?:\w+ ){0,2}(?:present|accounted for|included|there|here)\b",
        cleaned,
    ):
        all_received = True

    # Ratios ("only three of four bolts were packed", "3/4 screws", "7 out of 8").
    ratio_pattern = re.compile(
        rf"(?:\bonly )?({_NUM_TOKEN})\s*(?:/|out of|of)\s*(?:the )?({_NUM_TOKEN})\b([^.!?;]{{0,45}})"
    )
    consumed_spans: list[tuple[int, int]] = []
    for match in ratio_pattern.finditer(cleaned):
        first = parse_number(match.group(1))
        total = parse_number(match.group(2))
        tail = match.group(3)
        head = cleaned[max(0, match.start() - 25) : match.start()]
        if first is None or total is None or total < 2:
            continue
        # Check predicates both before ("I received 7 out of 8 screws") and after
        # ("Only 3 of 4 bolts were packed" / "3 of 4 bolts are missing").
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
        # If both sides disagree, prefer the trailing predicate when present.
        if is_recv and is_miss:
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
            if first != 1:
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

    # Remove handled single-shortage ratio spans before checking standalone counts.
    remainder = cleaned
    for start, end in reversed(consumed_spans):
        if expected is not None and (missing == 1 or all_received):
            remainder = remainder[:start] + " one short " + remainder[end:]

    # Standalone multi-word triggers ("both", "multiple", "several").
    if MULTI_WORDS_RE.search(remainder):
        reasons.append("Multiple components or unspecified quantity reported.")

    # Standalone numeric or written counts before component nouns (never crossing articles/verbs).
    count_pattern = re.compile(
        rf"\b({_NUM_TOKEN}) (?:(?!(?:a|an|the|my|our|is|was|are|were|has|have|in|on|at|to|for|of|with|and|or)\b)[a-z]+ ){{0,2}}([a-z]+)\b"
    )
    for match in count_pattern.finditer(remainder):
        count = parse_number(match.group(1))
        if count is None or count < 2:
            continue
        # Ignore counts inside "all eight screws" already marked all_received.
        prefix = remainder[max(0, match.start() - 5) : match.start()]
        if all_received and "all " in prefix:
            continue
        # Treat any >= 2 count in a missing/damage claim as requiring quantity verification
        # unless it explicitly describes a safe modifier like "two spots" already handled.
        if re.search(
            r"\b(?:bolts?|screws?|washers?|pins?|pegs?|cushions?|drawers?|legs?|feet|hinges?|"
            r"shel(?:f|ves)|arm ?rests?|kits?|bags?|packets?|sets?|pairs?|packs?|boxes?|"
            r"parts?|pieces?|items?|spots?)\b",
            match.group(0),
        ):
            if issue_type == "Damage":
                damaged = max(damaged or 0, count)
            else:
                missing = max(missing or 0, count)
            reasons.append(f"Quantity review needed ({count} mentioned).")

    if ACCIDENT_RE.search(cleaned):
        reasons.append("Possible accidental damage or misuse.")

    return QuantityInfo(
        expected=expected,
        received=received,
        missing=missing,
        damaged=damaged,
        all_received=all_received,
        needs_review=bool(reasons),
        reasons=tuple(dict.fromkeys(reasons)),
    )


def _clause_negated(clause: str, pattern: str) -> bool:
    """True when negation directly precedes a target action verb in the clause."""
    match = re.search(pattern, clause)
    if not match:
        return False
    prefix = clause[max(0, match.start() - 28) : match.start()]
    return bool(re.search(_NEG_PREFIX + r"(?:\w+\s+){0,1}$", prefix))


def classify_customer_intent(clauses: list[str]) -> tuple[str, str]:
    """Infer customer intent and requested action, favoring later corrections."""
    intent = "report_issue"
    action = "unclear"

    for clause in clauses:
        # 1. Explicit refund vs replacement preference.
        has_refund_exclusion = bool(
            re.search(
                r"\b(?:not|no|instead of|rather than) (?:a |an )?refund\b|"
                r"\b(?:don't|do not) want (?:a |an )?refund\b",
                clause,
            )
        )
        has_refund_request = bool(
            re.search(
                r"\b(?:don't|do not) want a replacement\b.*\brefund\b|"
                r"\b(?:want|prefer|request(?:ing)?|need|asking for|process|issue|give me|just) "
                r"(?:a |an |the |my |full )?refund\b|"
                r"\bplease refund\b|"
                r"\brefund (?:me|only|instead|please)\b",
                clause,
            )
        )
        if has_refund_request and not has_refund_exclusion:
            intent, action = "request_refund", "refund"
            continue
        if (
            re.search(
                r"\bwant a replacement\b|\bneed a replacement\b|\bsend a replacement\b", clause
            )
            and not _clause_negated(clause, r"\b(?:want|need|send) a replacement\b")
            and not re.search(r"\bno longer need\b", clause)
        ):
            intent, action = "request_replacement", "replace"
            continue

        # 2. Explicit refusal / no replacement needed.
        if re.search(
            r"\b(?:no (?:replacement|action|refund|exchange|part|help) (?:is |are |was )?(?:needed|necessary|required)|"
            r"(?:replacement|request|claim) (?:is |are |was )?(?:no longer|not) (?:needed|necessary|required)|"
            r"(?:don't|do not) (?:want|need) (?:a |any )?replacements?|"
            r"no longer need (?:a |any )?replacements?|"
            r"(?:please )?(?:don't|do not) (?:send|ship|replace|issue|process|open)\b|"
            r"never mind|disregard (?:this|the|my) (?:claim|request|message))\b",
            clause,
        ):
            intent, action = "withdraw", "none"
            continue

        # 3. Close / withdraw / cancel request (respecting "don't close this case").
        if re.search(
            r"\b(?:close|cancel|withdraw|ignore) (?:this|the|my) (?:case|claim|request|replacement|order)\b",
            clause,
        ) and not _clause_negated(clause, r"\b(?:close|cancel|withdraw|ignore)\b"):
            intent = "close_case" if "close" in clause else "withdraw"
            action = "close" if "close" in clause else "none"
            continue

        # 4. Issue resolved / already has replacement.
        if re.search(
            r"\b(?:already (?:have|received|got) (?:a |the |my )?replacements?|"
            r"(?:received|got) (?:a |the |my )?replacements?)\b",
            clause,
        ) and not _clause_negated(clause, r"\b(?:have|received|got)\b"):
            intent, action = "report_resolved", "none"
            continue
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


def detect_recovery(clauses: list[str], *, has_damage: bool) -> str:
    """Distinguish recovered/present missing items from confirmed empty containers."""
    if has_damage:
        return "none"
    status = "none"
    for clause in clauses:
        # "I found an empty bag" / "found nothing" confirms absence, never recovery.
        if re.search(
            r"\bfound (?:an? |the )?(?:empty|nothing|no\b)|"
            r"\bfound (?:the |my )?(?:missing )?(?:bag|box|packet|pack|pouch|kit) empty\b",
            clause,
        ):
            status = "absent_confirmed"
            continue
        # Explicit absence denials: "No bolts missing.", "Zero screws missing.", "No longer missing."
        if re.search(
            r"\b(?:no (?:longer|more) missing|(?:not|never|weren't) missing|"
            r"(?:no|zero|none|nothing) (?:\w+ ){0,3}missing|"
            r"(?:nothing|none) (?:is|was|are|were) (?:\w+ ){0,2}missing|"
            r"already received|"
            r"all (?:\w+ ){0,4}(?:are |were |is )?(?:present|accounted for|included))\b",
            clause,
        ):
            status = "recovered"
            continue
        # "I have them all now", "They were in the box all along", "was actually inside the carton all along".
        if re.search(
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
        # Active recovery: "I found the entire kit in another box." / "located the missing assembly kit".
        if re.search(
            rf"\b(?:found|located|recovered|spotted|discovered) (?:(?:the|my|our|all|both|every) )+"
            rf"(?:{_RECOVERY_ADJS} )*(?:[a-z]+ ){{0,2}}{_PART_NOUNS}\b"
            rf"(?! (?:is|was|are|were) {_EMPTY_OR_BAD})(?! empty\b)|"
            rf"\b(?:found|located|recovered|spotted|discovered) (?:it|them|everything)\b(?! {_EMPTY_OR_BAD})",
            clause,
        ) and not _clause_negated(clause, r"\b(?:found|located|recovered|spotted|discovered)\b"):
            status = "recovered"
            continue
        # Passive recovery with contractions & adverbs: "It has now been found.", "It's been found."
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
        if not NEGATED_ISSUE_RE.search(clause):
            continue
        mentions_part = any(re.search(rf"\b{re.escape(alias)}\b", clause) for alias in aliases)
        if not mentions_part and OTHER_PARTS_RE.search(clause):
            saw_other_reassurance = True
            continue
        return "target_part"
    return "other_parts" if saw_other_reassurance else None


def has_part_conflict(text: str, product_conflicts: str | None) -> bool:
    """Allow excluded fittings as spatial landmarks without ignoring damage to them."""
    if product_conflicts:
        masked = re.sub(rf"{SPATIAL_LANDMARK_RE}(?:{product_conflicts})\b", "landmark", text)
        if re.search(rf"\b(?:{product_conflicts})\b", masked):
            return True
    return bool(re.search(r"\b(?:screw|bolt|pin|peg) holes?\b", text))


def interpret_complaint(complaint: str, matches: list[Part]) -> ComplaintInterpretation:
    """Run all deterministic language-understanding stages over a complaint."""
    text = normalize_text(complaint)
    clauses = split_clauses(text)
    has_damage = bool(DAMAGE_RE.search(text))
    has_missing = bool(MISSING_RE.search(text))
    issue_type = (
        "Unclear" if has_damage == has_missing else ("Damage" if has_damage else "Missing part")
    )

    intent, action = classify_customer_intent(clauses)
    quantities = analyze_quantities(text, issue_type=issue_type)
    recovery = detect_recovery(clauses, has_damage=has_damage)
    if quantities.all_received and not has_damage:
        recovery = "recovered"
    negation_scope = check_negation_scope(clauses, matches)
    historical = bool(HISTORICAL_RE.search(text))
    bypass = bool(POLICY_BYPASS_RE.search(text))
    safety = bool(SAFETY.search(text))

    ambiguity: list[str] = list(quantities.reasons)
    if bypass:
        intent = "bypass_policy"
        ambiguity.append("Policy override instructions require specialist review.")
    if intent == "request_refund":
        ambiguity.append("Refund request requires specialist review under the warranty policy.")
    if (
        NEGATED_PART_VERB_RE.search(text)
        and not NEGATED_ISSUE_RE.search(text)
        and not re.search(
            r"\b(?:isn't|wasn't|aren't|weren't) (?:yet )?(?:resolved|fixed|sorted|packed|included|inside)\b",
            text,
        )
    ):
        # Conservative catch for phrasing like "isn't straight" or "wasn't working".
        ambiguity.append("Negated verb requires confirmation of the reported issue.")

    if intent in {"withdraw", "close_case"}:
        status = "withdrawn"
    elif intent == "report_resolved" or recovery == "recovered":
        status = "resolved" if intent == "report_resolved" else "recovered"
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
        quantities=quantities,
        negation_scope=negation_scope,
        recovery_status=recovery,
        policy_bypass=bypass,
        safety_flagged=safety,
        ambiguity_reasons=tuple(ambiguity),
    )
