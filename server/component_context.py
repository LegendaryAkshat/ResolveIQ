"""Resolve component descriptions within the scope of one catalog match."""

import re


def component_phrasing(text: str) -> str:
    """Normalize delivery idioms before counting pieces and checking negation."""
    text = re.sub(r"\b(?:already )?in (?:two|2) (?:pieces|halves)\b", "broken", text)
    text = re.sub(r"\b(?:a )?couple of (days|weeks|months|years)\b", r"some \1", text)
    # The rear pair is present. The shortage concerns the opposite mount.
    text = re.sub(
        r"\b(?:both|a pair of) back legs (?:for (?:the |my |our )?(?:dining )?chair )?(?:and|but) (?:only|just) (?:the )?one front leg\b",
        "one front leg missing",
        text,
    )
    text = re.sub(r"\bboth (?:grand)?(?:kids|children|parents)\b", "family", text)
    text = re.sub(r"\bno accident\b", "no mishap", text)
    text = re.sub(r"\bbroken (?:white |dotted )?line\b", "dashed line", text)
    text = re.sub(r"\bintact (wrapping|packaging|carton|box)\b", r"sealed \1", text)
    text = re.sub(
        r"\bseal on the (?:outer )?(?:box|carton) was broken\b", "outer seal opened", text
    )
    text = re.sub(r"\b(?:the )?(?:fabric|leather) isn't torn\b", "fabric looks normal", text)
    if re.search(r"\b(?:seam|stitching|thread)\b", text):
        text = re.sub(r"\bno damage to the fabric itself\b", "fabric looks normal", text)
    if re.search(r"\b(?:absent|missing)\b", text):
        text = re.sub(r"\bnothing inside is damaged\b", "contents look normal", text)
    return text


def component_shortage(text: str, aliases: tuple[str, ...]) -> bool:
    """A shortage must describe this component, not an invoice or another item."""
    name = r"\b(?:" + "|".join(re.escape(a) for a in aliases) + r")\b"
    if re.search(
        name + r"(?: for (?:assembling )?(?:my |our |the )?(?:new )?(?:\w+ ){1,3})?"
        r"\s*(?:isn't in here|wasn't in the delivery|didn't come with (?:the )?(?:bookcase|desk|table|chair|sofa|sideboard|elma|veda|lynx|nola|riva|aarhus|sol))\b",
        text,
    ):
        return True
    if re.search(
        r"\bwhere (?:the |my |our )?(?:adjustable )?" + name + r" should have been\b", text
    ):
        return True
    if re.search(r"\bis here but (?:the )?" + name + r" isn't[.!?,;]", text):
        return True
    if re.search(
        r"\b(?:bag|packet|pouch)\b[^.!?]{0,80}[.!?] (?:it is|it's) (?:sealed and )?"
        r"(?:totally |completely )?empty[.!?] that['’]s where (?:the )?(?:(?:desk|chair|sofa|bookcase) )?"
        + name,
        text,
    ):
        return True
    prefix = (
        r"\b(?:short (?:of |a |one )|minus (?:one of )?|(?:^|(?<=we are )|(?<=we're ))down (?:a |one )|"
        r"(?:can['’]t|cannot|couldn['’]t) find |there (?:isn't|wasn't) |"
        r"no |zero )"
        r"(?:its |the |a |an |our |my |any |one |single |little |small |metal |"
        r"set of |bag of |pack of |packet of |adjustable |desk |chair ){0,4}"
    )
    if re.search(
        prefix
        + name
        + r" (?:short|instructions?|manual|damage|issues?|problems?|in (?:the |my )?(?:image|photo|picture))\b",
        text,
    ):
        return False
    # 'No hinge damage' and 'no missing screws' are never absence evidence.
    if re.search(
        prefix
        + name
        + r"(?=$|[.,!?;:]| (?:in|with|to rest|for|should have been|on|anywhere|or fittings|you sit on)\b)",
        text,
    ):
        return True
    return bool(
        re.search(
            name
            + r" (?:of (?:the |our |my )?(?:\w+ ){1,3}never came|short|didn't turn up|hasn't been included|wasn't in the delivery|"
            r"(?:isn't|wasn't) in here|should have been (?:in|included|packed|delivered))\b"
            r"|\b(?:one|it) was left out of (?:the |our )?(?:delivery|parcel|carton|box)\b"
            r"|\b(?:arrived|came) [^.!?]{0,28}\bwithout it\b"
            r"|\bempty (?:slot|space) for it\b",
            text,
        )
    )


def kit_quantity_text(text: str) -> str:
    """A single hardware kit can have several damaged contents.

    Leave explicit order counts, separate packages, fractions, and disputed
    quantities for the normal reconciliation checks.
    """
    if re.search(
        r"\b(?:kits|sets|bags|packs|packets|ordered|expected|qty|quantity|total|actually|instead)\b",
        text,
    ):
        return text
    if re.search(r"\b(?:hardware|pin|peg|fitting|fixing) (?:kit|pack)\b", text):
        damage = r"(?:bent|broken|cracked|damaged|snapped)"
        fasteners = r"(?:pins|pegs|screws|washers|bolts)"
        text = re.sub(
            rf"\b(?:several|two|three|four|[234]) (?:{damage} {fasteners}\b|"
            rf"{fasteners}\b(?=[^.!?]{{0,48}}\b{damage}\b))",
            "damaged contents",
            text,
        )
    # A shortage within the supplied shelf fittings, not an order for two kits.
    if re.search(r"\b(?:counted|checked|counting)\b[^.!?]{0,42}\bshelf (?:pins|pegs)\b", text):
        text = re.sub(r"\b(?:two|three|[23]) (?:pins|pegs) short\b", "incomplete kit", text)
    return text


def scope_presence(text: str, aliases: tuple[str, ...]) -> str:
    """Exclude inventory confirmations for unrelated pieces from recovery checks."""

    def keep_target(match: re.Match) -> str:
        phrase = match.group()
        if any(re.search(rf"\b{re.escape(a)}\b", phrase) for a in aliases):
            return phrase
        return "other contents present"

    return re.sub(
        r"\ball (?:the |our |four |three |two )?(?:(?:small|desk|wooden|wood|side|back) )?"
        r"(?:boards|panels|supports|bits|wooden pieces|back ones) (?:are |were )?(?:accounted for|here|present)\b"
        r"|\b(?:shelves|boards|the back ones) (?:are )?all here\b",
        keep_target,
        text,
    )
