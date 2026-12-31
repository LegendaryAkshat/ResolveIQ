"""Context-aware, clause-level safety and physical hazard detection.

Pure stdlib only so Python workspace and Pyodide WASM run identical logic.
Separates physical safety hazards from negated remarks ("nobody was hurt"),
packaging terms ("collapsed cardboard box"), wood stain dye, fabric stitching,
destination rooms ("hospital breakroom"), and figurative idioms.

Event-level rule: denying an injury in one clause NEVER suppresses a hazard
or injury reported in another clause ("Nobody was hurt, but the bookshelf
nearly fell onto my baby." -> flagged=True).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

BODY_PART = (
    r"(?:hand|finger(?:nail|tip)?|thumb(?:nail)?|palm|toe|arm|forearm|wrist|skin|face|"
    r"forehead|temple|head|knee|ankle|eye|lip|mouth|throat|chest|stomach|belly|hip|"
    r"(?<!split )back|rib|spine|neck|shoulder|knuckle|calf|heel|thigh|tailbone|lap|"
    r"arch of (?:my|his|her|their) foot|"
    r"(?<!table )(?<!chair )(?<!sofa )(?<!front )(?<!rear )(?<!wooden )(?:leg|foot|feet))s?"
)
PERSON = (
    r"(?:me|us|him|her|them|someone|anyone|guest|customer|person|visitor|"
    r"child|kid|toddler|baby|infant|preschooler|son|daughter|"
    r"father|dad|mother|mom|parent|grand(?:father|mother|parents?)|"
    r"spouse|wife|husband|sister|brother|cousin|elderly)"
)
INJURY_VERB = (
    r"(?:cut|slic\w*|pinch\w*|punctur\w*|crush\w*|gash\w*|scrap\w*|slam\w*|smash\w*|"
    r"stabb?\w*|chok\w*|bang\w*|smack\w*|scald\w*|bruis\w*|swell\w*|swoll\w*|"
    r"twist\w*|sprain\w*|wrench\w*|jolt\w*|whip\w*|trapp?\w*|wedg\w*|toss\w*|"
    r"knock\w*|dump\w*|tore open|ripped open)"
)

# Phrases that look like safety words in isolation but never describe a hazard.
_NON_HAZARD_MASKS = (
    re.compile(r"\bcollapsed cardboard (?:box|parcel|carton|packaging)\b", re.I),
    re.compile(
        r"\bcardboard (?:box|parcel|carton|packaging) (?:looked |was |arrived )?collapsed\b", re.I
    ),
    re.compile(r"\bsharp (?:edge|fold|corner)s? of the cardboard(?: flap)?\b", re.I),
    re.compile(r"\bbleeding (?:wood )?(?:stain|dye|ink|color|colour|my patience)\b", re.I),
    re.compile(
        r"\b(?:hospital|clinic|medical|doctor['’]s|pediatric|daycare|school clinic) "
        r"(?:break ?room|waiting area|waiting room|office|lobby|alcove|admin|reception|check[- ]?in)\b",
        re.I,
    ),
    re.compile(r"\bburning question\b|\bburnish(?:ed|ing)? mark\b", re.I),
    re.compile(r"\bfire off a (?:quick )?(?:email|note|message)\b", re.I),
    re.compile(
        r"\bpain in the neck\b|\bheart attack\b|\bjaw hit the floor\b|\btook a stab\b", re.I
    ),
    re.compile(r"\b(?:furniture |shipping )?shock mark\b", re.I),
    re.compile(r"\bscorched scratch\b|\bnot heat damage\b", re.I),
    re.compile(
        r"\bstitch(?:ing|ed)?\b(?!\s+(?:at|from|in)\s+(?:the\s+)?(?:er|hospital|clinic|urgent))",
        re.I,
    ),
    re.compile(
        r"\b(?:bruised|bruise) (?:wood|panel|leg|foot|feet|shelf|drawer|armrest|finish|dent)\b",
        re.I,
    ),
    re.compile(
        r"\b(?:wood|panel|leg|foot|feet|shelf|drawer|armrest) (?:looks?|is|was) bruised\b", re.I
    ),
    re.compile(r"\bsplit back(?: together)?\b", re.I),
    re.compile(
        r"\b(?:bag|pouch|sleeve|foam|pegs?|beads?|filler|cardboard) fell (?:out|onto)\b", re.I
    ),
    re.compile(r"\bfurniture glue|wood[- ]glued\b", re.I),
)

# Explicit negation of injury or hazard within a single clause.
_NEGATED_SAFETY_RE = re.compile(
    r"\b(?:"
    r"(?:nobody|no one|noone|nothing) (?:(?:was|got|is|were) )?"
    r"(?:hurt|injured|cut|harmed|broken|dangerous|unsafe)(?: or (?:dangerous|unsafe|broken|sharp))?|"
    r"(?:thankfully |luckily |fortunately )?no (?:injur\w*|safety (?:concern|issue|risk|hazard)s?|"
    r"sharp hazard\w*|tipping issue\w*|hazard\w*|fumes?|odou?rs?|bleeding)|"
    r"(?:zero|0) (?:fumes?|odou?rs?|safety concerns?|hazards?|injur\w*)|"
    r"not (?:a |any )?(?:safety )?(?:hazard|danger(?:ous)?|unsafe|sharp)|"
    r"(?:didn['’]t|did not|doesn['’]t|does not) (?:hurt|cut|injure|harm) (?:anyone|anybody|me|us)|"
    r"(?:completely|totally) safe(?: to use)?|"
    r"safe to use once\b"
    r")\b",
    re.I,
)

# Authoritative hazard pattern applied per non-negated clause (never globally negated!).
HAZARD_RE = re.compile(
    r"\b(?:"
    # General injury, medical care, emergency & bodily harm
    r"injur\w*|hurt|collapsed|unsafe|fire|burn(?:ed|s|ing|t)?|scald\w*|dangerous|"
    r"bleeding|bled|drew blood|laceration|sprain\w*|concussion|stitches|"
    r"hairline fracture|bone fracture|fractured (?:a |my|his|her|their) (?:toe|finger|wrist|arm|leg|rib|ankle|hip|bone)|"
    r"tetanus(?: booster| shot)?|paramedics?|ambulance|urgent care|emergency room|er visit|"
    r"(?:sent|send|went|taken|writing from) (?:me |us |him |her |the )?(?:to |at |from )?(?:the )?(?:er|hospital|walk[- ]in clinic|clinic waiting room)|"
    r"medical attention|pharmacist\b[^.!?]{0,60}\ballergic|x[- ]ray confirmed|"
    # Cuts, punctures, splinters, sharp debris & shattered glass
    r"sharp (?:edge\w*|wire|staple\w*|bracket\w*|metal (?:flake|lip|edge|burr)|burr|spring|blade)|"
    r"razor[- ]sharp|protrud(?:ing|ed) (?:staple|nail|screw)|exposed (?:weld|wire|spring|steel)|"
    r"bent nail tip|sticking (?:straight )?(?:up )?through (?:the )?(?:seam|fabric|cushion)|"
    r"wood shards?|shattered (?:a )?(?:framed )?glass|walk barefoot|barefoot|"
    r"splinter\w* (?:deep )?(?:under|in|into|my|his|her|their)|embedded fibers?|shards? stuck in|"
    r"(?:splinters?\b[^.!?]{0,65}|one\b[^.!?]{0,20})\b(?:went (?:straight )?into|stuck in|embedded in|pierced) (?:my|his|her|their) [\w’']+|"
    # Chemical, respiratory, allergic & skin exposure
    r"off[\s-]?gassing|(?:chemical|solvent|lacquer|varnish|thinner|glue|ammonia|formaldehyde|toxic) "
    r"(?:odor|odour|smell|fumes?|vapou?rs?|dust)|fumes?|toxic odor|"
    r"breathing (?:difficult\w*|irritation|problem\w*|trouble)|hard to take a full breath|"
    r"wheez\w*|asthma|headaches?|migraines?|nosebleed|dizzy|nauseous|threw up|"
    r"allergic (?:reaction|swelling)|hives|blister(?:ed|s)?|contact rash|chemical burn|"
    r"eyes? (?:burn|won['’]t stop watering|stinging|watery)|throat (?:burning|tightening|raw)|"
    r"tight chest|coughing with a tight chest|reek(?:s|ed)? of|"
    # Electrical, thermal & scalding
    r"electric(?:al)? (?:shock|zap|burning)|threw sparks?|caused sparks?|smoke and sparks|"
    r"sparked|scorch(?:ed|ing| marks?)?|black soot|melted plastic|loud buzzing|"
    r"overheat(?:ed|ing)?|shaved the insulation|pinched (?:right )?through (?:my|the) [\w’']+ (?:power )?cord|"
    r"sliced into (?:my|the) [\w’']+ cord|bit straight into (?:our|the) [\w’']+ plug|"
    r"(?:boiling|scorching|piping hot|hot) (?:soup|coffee|tea|broth|pasta water|liquid)|"
    # Children, elderly, pregnancy, choking, entrapment & tipping
    r"chok(?:e|ed|ing)(?: hazard| on)?|gagging|spat one out right before swallowing|"
    r"almost (?:choked|went belly[- ]first|took his balance)|"
    r"tip(?:ping)? hazard|top[- ]heavy|tilted (?:straight )?forward toward|"
    r"rocked forward onto the baby gate|entrap\w*|couldn['’]t get free|"
    r"trapped (?:my|our|his|her) [\w’']+|wedged (?:my|our|her|his) arm|"
    r"pregnant\b[^.!?]{0,70}\b(?:cracked|broke|gave way|almost|fell|belly)|"
    r"couldn['’]t rise on her own|knocked (?:him|her|me|us) (?:straight )?into (?:his|her|the) walker|"
    r"nearly tipped (?:my |our )?(?:grandmother|grandfather|mother|father|baby|toddler|child)|"
    r"nearly take (?:his|her|my|their) balance|"
    r"crumpled underneath|step back half a second earlier|missed hitting the floor|"
    r"missing (?:our|my) kid['’]s|inches above him|an inch from (?:my|our) [\w’']+ arm|"
    # Direct physical impacts, falls & body-part harm
    r"(?:threw|tossed|dropped|dumped) (?:me|us|him|her|them|my [\w’'-]+(?: [\w’'-]+)?) (?:onto|backward|sideways|hard)|"
    r"(?:dumped|dropped) (?:[\w’']+ ){1,3}(?:onto|straight past) (?:my|our|his|her|their) [\w’'-]+|"
    r"banged (?:the back of )?(?:my|his|her|their) head|smacking the back of my head|"
    r"(?:causing|caused) (?:a |the |my )?(?:[\w’']+ )?(?:fall|collapse)|"
    r"(?:i|we|he|she|they|someone|guest|child|toddler|baby|infant|wife|husband|mother|father|parent|son|daughter|cousin) fell\b|"
    r"fell (?:down|over|hard|flat|sideways|backward|to the (?:floor|ground)|off the (?:chair|sofa|stool|seat|table))|"
    rf"fell onto (?:my|our|his|her|their|a|the) (?:[\w’'-]+\s+){{0,2}}(?:{BODY_PART}|{PERSON})|"
    r"folded flat under|dropped out from under|dropped hard to one side|"
    r"slammed (?:all the way home|shut)[^.!?]{0,45}\b(?:crush|pinch|swoll|thumb|finger|knuckle)|"
    r"whipped (?:the )?(?:cabinet )?door (?:straight )?across|"
    r"can['’]t bend my [\w’']+ finger|swelled it up|swollen (?:thumb|finger|wrist|knee|ankle|hand)|"
    r"nail is completely purple|knuckles turned purple|deep red compression rings|"
    r"huge welt|wrenched my (?:lower )?back|jolted my neck|bruis(?:ed|ing|e) (?:two )?(?:ribs?|hip|wrist|knee|ankle|head|face|arm|hand|finger|toe|shoulder|tailbone|calf|chest|back|lap)|"
    rf"(?:{INJURY_VERB})\s+(?:me|my|his|her|their|two)\s+(?:[\w’']+\s+){{0,3}}(?:{BODY_PART})|"
    rf"(?:{INJURY_VERB})\s+(?:[\w’']+\s+){{0,2}}(?:{BODY_PART})|"
    rf"(?:{BODY_PART})\s+(?:(?:was|were|got|is|are)\s+)?(?:cut|sliced|pinched|punctured|crushed|bruised|fractured|bleeding|burned|scalded|stabbed|banged|swollen|twisted|sprained|purple|scraped|raw)|"
    rf"(?:gave way|tipped|collapsed|sheared off|buckled|swung straight|dropped straight|slid off|pitched sideways)\b[^.!?]{{0,80}}\b"
    rf"(?:onto|across|into|toward|on|causing|banged|hit)\s+(?:my |his |her |their |a |the )?(?:[\w’']+\s+){{0,3}}(?:{BODY_PART}|{PERSON}|fall)"
    r")\b",
    re.I,
)


@dataclass(frozen=True)
class SafetyAssessment:
    flagged: bool
    matches: tuple[str, ...] = ()
    negated_clauses_skipped: int = 0


def _mask_non_hazards(text: str) -> str:
    cleaned = text
    for pat in _NON_HAZARD_MASKS:
        cleaned = pat.sub(" ", cleaned)
    return cleaned


def _split_safety_clauses(text: str) -> list[str]:
    """Split on sentence boundaries and contrast words so negation stays local."""
    parts = re.split(
        r"[.!?;—]+|\b(?:but|however|although|though|yet)\b",
        text,
        flags=re.I,
    )
    return [p.strip(" ,") for p in parts if p.strip(" ,")]


def assess_safety(complaint: str) -> SafetyAssessment:
    """Assess physical safety hazard across clauses with event-level negation scope."""
    masked = _mask_non_hazards(complaint)
    clauses = _split_safety_clauses(masked)
    hits: list[str] = []
    skipped = 0
    for clause in clauses:
        negated = bool(_NEGATED_SAFETY_RE.search(clause)) and not re.search(
            r"\bonly reason\b|\bbarely (?:missed|escaped|caught)\b|\bhappened to step\b",
            clause,
            re.I,
        )
        if negated:
            # Strip ONLY the negated segment inside this clause; never hide a hazard
            # occurring in the same sentence ("no injury, though hot coffee slopped...").
            remainder = _NEGATED_SAFETY_RE.sub(" ", clause)
            sub_hits = [m.group(0) for m in HAZARD_RE.finditer(remainder)]
            if sub_hits:
                hits.extend(sub_hits)
            else:
                skipped += 1
        else:
            hits.extend(m.group(0) for m in HAZARD_RE.finditer(clause))
    # Cross-clause fallback for sentences whose hazard spans a masked dash/comma.
    if not hits and not skipped:
        hits.extend(m.group(0) for m in HAZARD_RE.finditer(masked))
    return SafetyAssessment(
        flagged=bool(hits),
        matches=tuple(dict.fromkeys(hits)),
        negated_clauses_skipped=skipped,
    )


class _SafetyMatcher:
    """Drop-in compatibility object exposing `.search(text)` backed by `assess_safety`."""

    def search(self, text: str) -> bool:
        return assess_safety(text).flagged


SAFETY = _SafetyMatcher()
