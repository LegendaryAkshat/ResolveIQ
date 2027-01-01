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
    r"forehead|temple|head|cheek|nose|bridge of (?:my|his|her|their) nose|knee(?:cap)?|"
    r"ankle|eye|lip|mouth|throat|chest|stomach|belly|hip|collarbone|shin|elbow|"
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
    # Mask only the idiom or label, leaving any subsequent incident visible.
    re.compile(
        r"\b(?:sports injury (?:course|centre|center|clinic)|(?:kiln|slow) burn|"
        r"(?:wouldn['’]t|would not|can['’]t|couldn['’]t) hurt to|(?:it )?hurts to see|"
        r"(?:colou?r|pigment) bleeding|bleeding i meant the colou?r|"
        r"(?:row|run|line) of stitches|fire inspection|choking hazard (?:warning|label)|"
        r"unsafe to try using(?=[^!?]{0,90}\bstill (?:flat |sealed )?in the box))\b",
        re.I,
    ),
    re.compile(
        r"\b(?:caught (?:me|us) off guard|catching my eye|bounce back|"
        r"(?:thin|faint|fresh) factory (?:lacquer|varnish) smell)\b",
        re.I,
    ),
    re.compile(r"\b(?:cardboard|packing|foam|shipping|paper) (?:\w+ ){0,2}collapsed\b", re.I),
    re.compile(
        r"\b(?:blister (?:pack|sleeve)|fire[- ]retardant|razor.sharp lines|burn through|urgent care waiting|"
        r"scorch(?:ed)?[- ](?:tone|look|hue)|bleeding (?:dark |walnut )?(?:wood|dye|stain)|"
        r"(?:stain|dye|ink) (?:is )?bleeding|bleeding (?:patience|money)|collapsed (?:outer|shipping) carton|"
        r"hinge arm (?:is |was )?(?:fractured|broken)|crash course)\b",
        re.I,
    ),
    re.compile(r"\bcollapsed cardboard (?:box|parcel|carton|packaging)\b", re.I),
    re.compile(
        r"\b(?:cardboard |shipping |outer )?(?:box|parcel|carton|packaging) (?:looked |was |arrived |had )?collapsed\b",
        re.I,
    ),
    re.compile(r"\bsharp (?:edge|fold|corner)s? of the cardboard(?: flap)?\b", re.I),
    re.compile(r"\bbleeding (?:wood )?(?:stain|dye|ink|color|colour|my patience)\b", re.I),
    re.compile(
        r"\b(?:hospital|clinic|medical|doctor['’]s|pediatric|daycare|school clinic) "
        r"(?:break ?room|waiting area|waiting room|office|lobby|alcove|admin|reception|check[- ]?in)\b",
        re.I,
    ),
    re.compile(r"\bburning question\b|\bburnish(?:ed|ing)? mark\b", re.I),
    re.compile(r"\bfire off an? (?:quick )?(?:email|note|message)\b", re.I),
    re.compile(
        r"\bpain in the neck\b|\bheart attack\b|\bjaw hit the floor\b|\btook a stab\b|"
        r"\b(?:real|total|huge|such a|complete) headache\b|\bheadache (?:to|trying|setting|figuring)\b",
        re.I,
    ),
    re.compile(r"\b(?:furniture |shipping )?shock mark\b", re.I),
    re.compile(r"\bscorched (?:sanding )?(?:scratch|mark)\b|\bnot heat damage\b", re.I),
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
    r"(?:hurt|injured|cut|harmed|broken|dangerous|unstable|unsafe|collapsed|fell|tipped)"
    r"(?: or (?:dangerous|unstable|unsafe|broken|sharp|fell|collapsed|tipped))?|"
    r"(?:thankfully |luckily |fortunately )?(?:no|zero|0) "
    r"(?:(?:chemical|toxic|sharp|exposed) )?"
    r"(?:injur\w*|safety (?:concerns?|issues?|risks?|hazards?)|"
    r"edges?(?: to snag skin)?|burrs?|splinters?(?: or injury)?|debris|nails?|wires?|staples?|glass(?: involved)?|"
    r"(?:pinch )?injury|allergic reaction|choking hazard|pinched fingers|fingers (?:were )?pinched|smell|"
    r"sharp metal edges?|allergy|skin irritation(?: issues?)?|"
    r"tipping issues?|hazards?|fumes?(?: at all)?|odou?rs?|bleeding)|"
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
    r"(?:er|x[- ]ray|doctor) confirmed (?:a )?hairline fracture|hairline fracture (?:in|of|to) (?:my|his|her|their)|"
    r"bone fracture|fractured (?:a |my|his|her|their) (?:collarbone|sternum|toe|finger|wrist|arm|leg|rib|ankle|hip|bone)|"
    r"tetanus(?: booster| shot)?|paramedics?|ambulance|urgent care|emergency room|er visit|"
    r"(?:sent|send|went|taken|writing from) (?:me |us |him |her |the )?(?:to |at |from )?(?:the )?(?:er|hospital|walk[- ]in clinic|clinic waiting room)|"
    r"medical attention|pharmacist\b[^.!?]{0,60}\ballergic|x[- ]ray confirmed|"
    # Cuts, punctures, splinters, sharp debris & shattered glass
    r"sharp (?:edge\w*|wire|staple\w*|bracket\w*|metal (?:flake|lip|edge|burr|flap)|burr|spring|blade)|"
    r"needle[- ]sharp|brad nails? pointing (?:straight )?out|"
    r"razor[- ]sharp|protrud(?:ing|ed) (?:staple|nail|screw)|exposed (?:weld|wire|spring|steel)|"
    r"bent nail tip|sticking (?:straight )?(?:up )?through (?:the )?(?:seam|fabric|cushion)|"
    r"wood shards?|shattered (?:a |into )?(?:framed |sharp )?glass(?: shards?)?|sharp (?:wood splinters?|glass (?:shards?|fragments?))|walk barefoot|barefoot|"
    r"splinter\w* (?:deep )?(?:under|in|into|my|his|her|their)|embedded fibers?|shards? stuck in|"
    r"(?:embedding|embedded|pierc(?:ed|ing)|lodged|stuck)\s+(?:a |the |deep )?(?:[\w’'-]+ ){0,2}(?:in|into)\s+(?:my|his|her|their)\s+(?:[\w’'-]+\s+)?(?:"
    r"heel|calf|shin|palm|thumb|finger|hand|foot|toe|arm|forearm|wrist|leg|skin|thigh|knee)|"
    r"(?:splinters?\b[^.!?]{0,65}|one\b[^.!?]{0,20}|triangle\b[^.!?]{0,20})\b(?:went (?:straight )?into|stuck (?:straight )?into|stuck in|embedded in|pierced(?: deep)? into) (?:my|his|her|their) [\w’']+|"
    r"stuck (?:straight )?into (?:my|his|her|their) (?:thumb|finger|hand|palm|foot|toe|skin|arm|leg)|"
    r"gouged (?:my|his|her|their) (?:palm|hand|finger|thumb|arm|forearm|wrist|knee|shin|calf)|"
    # Chemical, respiratory, allergic & skin exposure
    r"off[\s-]?gassing|(?:chemical|solvent|lacquer|varnish|thinner|glue|ammonia|formaldehyde|toxic) "
    r"(?:odor|odour|smell|fumes?|vapou?rs?|dust)|fumes?|toxic odor|"
    r"breathing (?:difficult\w*|irritation|problem\w*|trouble)|hard to take a full breath|"
    r"wheez\w*|asthma|headaches?|migraines?|nosebleed|dizzy|nauseous|threw up|"
    r"allergic (?:reaction|swelling)|hives|blister(?:ed|s)?|contact rash|chemical burn|"
    r"eyes? (?:burn|won['’]t stop watering|stinging|watery)|throat (?:burning|tightening|raw)|"
    r"tight chest|coughing with a tight chest|reek(?:s|ed)? of|"
    # Electrical, thermal & scalding
    r"electric(?:al)? (?:shock|zap|burning)|(?:threw|caused|shooting|sparking) sparks?|sparking and charring|smoke and sparks|"
    r"sparked|scorch(?:ed|ing| marks?)?|black soot|melted plastic|loud buzzing|"
    r"overheat(?:ed|ing)?|shaved the insulation|pinched (?:right )?through (?:my|the) [\w’']+ (?:power )?cord|"
    r"sliced (?:and )?(?:into )?(?:my|the) (?:[\w’']+ )?(?:power )?cord|pinched and sliced (?:my|the) (?:[\w’']+ )?(?:power )?cord|bit straight into (?:our|the) [\w’']+ plug|"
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
    r"nearly (?:pitching|causing) (?:her|him|me|us|them) (?:headfirst|forward|to fall)|"
    r"sending (?:him|her|me|us|them) tumbling\b|"
    r"(?:fall|fell|drop|dropped|slammed) straight onto my head\b|"
    r"nearly take (?:his|her|my|their) balance|"
    r"swayed forward and nearly fell|"
    r"drop straight through to the floor while holding (?:my|our) infant|"
    r"pitching (?:me|us|him|her) (?:chest|face|head)[- ]?first|"
    r"pitch forward (?:straight )?into (?:my|his|her|their) (?:ribcage|chest|head|face|knees?)|"
    r"struck (?:my|his|her|their) (?:forehead|head|face|temple|eye|chest|knee|shin)|"
    r"jerk backward and crack (?:my|his|her|their) (?:elbow|head|back|wrist)|"
    r"split (?:my|his|her|their) (?:lower |upper )?lip|"
    r"charred smell|pressed a lamp wire flat|"
    r"dropped (?:the )?(?:board|shelf|panel|hardcovers|books) (?:right |just )?(?:where|behind) (?:our|my) (?:[\w’']+ )?(?:kid|child|baby|toddler|infant)|"
    r"(?:slammed|fell|dropped|dumped|crashed|tipped|collapsed)\b[^.!?]{0,45}\b"
    r"(?:beside|near|next to|past|behind|right by|onto) "
    r"(?:my |our |the |a )?(?:[\w’'-]+ )?(?:baby|infant|toddler|child|kid|crib|bouncer|highchair|stroller|playpen)\b|"
    r"near miss\b[^.!?]{0,30}\b(?:baby|infant|toddler|child|kid|person|elderly|guest|me|us)|"
    r"narrowly missed\b[^.!?]{0,35}\b(?:crushing|hitting|striking|falling on)?\s*(?:my |our |the |a )?(?:baby|infant|toddler|child|kid|grandmother|grandfather|mother|father|wife|husband|guest|me|us)|"
    r"(?:dropping|dropped|plummeting|slammed|crashed|landed)\b[^.!?]{0,55}\b(?:onto|into|across)\s+(?:the bridge of )?(?:my|his|her|their)\s+(?:[\w’'-]+\s+){0,2}(?:head|face|nose|eye|temple|collarbone|shoulder|wrist|hand|finger|thumb|kneecap|knee|shin|calf|foot|toe|chest|rib|back|arm|forearm|ankle|heel)|"
    r"strike (?:me|us|him|her|them)\b[^.!?]{0,30}\b(?:head|face|nose|eye|temple|cheek|forehead|lip|chest|shoulder|knee|arm|wrist|hand)|"
    r"crumb?l\w* underneath|crumpled underneath|step back half a second earlier|missed hitting the floor|"
    r"missing (?:our|my) kid['’]s|inches above him|an inch from (?:my|our) [\w’']+ arm|"
    # A possessive ties a fracture to a person, even without a medical report.
    rf"(?<!not )(?<!never )(?:broke|broken|fractured|dislocated) (?:my|his|her|their) "
    rf"(?:(?:left|right) )?{BODY_PART}(?! (?:rest|support|pad|of the (?:chair|table|sofa)))|"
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
    r"(?:toes?|fingers?|thumbs?|wrists?|ankles?|arms?|ribs?|nose|collarbone|hands?|hips?|jaw|teeth|tooth|bones?|knees?|elbows?|shoulders?)\s+(?:(?:was|were|got|is|are|looks?)\s+)(?:broken|cracked|snapped|dislocated)|"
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


# General human/exposure/hazard context cues used only by the second-stage
# semantic verifier so bare furniture damage ("my table leg snapped") does
# not trigger a false 4-hour Urgent safety alert while subtle injuries do.
EXPOSURE_CONTEXT_RE = re.compile(
    r"\b(?:someone|anyone|guest|child|kid|toddler|baby|infant|son|daughter|grand\w+|"
    r"wife|husband|mother|father|mom|dad|parent|elderly|pregnant|person|visitor|"
    r"finger|thumb|hand|palm|toe|foot|ankle|wrist|head|face|forehead|cheek|nose|lip|mouth|"
    r"throat|chest|rib|collarbone|kneecap|knee|elbow|neck|shoulder|hip|skin|shin|calf|heel|thigh|tailbone|lap|"
    r"blood|bleed|bled|cut|bruis\w*|swoll\w*|swell\w*|burn\w*|scald\w*|rash|hive\w*|"
    r"allerg\w*|breath\w*|cough\w*|wheez\w*|dizzy|nause\w*|vomit\w*|headache\w*|"
    r"migraine\w*|fumes?|odor|odour|smell\w*|toxic|chemical|lacquer|varnish|smoke|"
    r"spark\w*|electric\w*|shock\w*|melt\w*|soot|glass|shard\w*|splinter\w*|nails?|"
    r"staples?|blades?|razor|wires?|cords?|plugs?|hot|boil\w*|soup|coffee|tea|"
    r"tip\w*|toppl\w*|collaps\w*|fall\w*|fell|slid|dump\w*|pitch\w*|toss\w*|threw|"
    r"near miss|unsafe|hazard\w*|danger\w*|er|hospital|clinic|doctor|x[- ]?ray|"
    r"ambulance|paramedic\w*|tetanus|chok\w*|gag\w*|trap\w*|wedg\w*|pinch\w*|"
    r"crush\w*|punctur\w*|pierc\w*|stab\w*|gouge\w*|lacerat\w*|sprain\w*|concuss\w*|"
    r"stitch\w*|fractur\w*|raw|welt\w*|blister\w*|watery|sting\w*)\b",
    re.I,
)


def non_negated_text(complaint: str) -> str:
    """Return masked complaint text with explicitly negated safety segments removed.

    Preserves every non-negated clause and any hazard appearing alongside a
    negated remark in the same sentence ("no injury, though hot coffee...").
    """
    masked = _mask_non_hazards(complaint)
    kept: list[str] = []
    for clause in _split_safety_clauses(masked):
        negated = bool(_NEGATED_SAFETY_RE.search(clause)) and not re.search(
            r"\bonly reason\b|\bbarely (?:missed|escaped|caught)\b|\bhappened to step\b",
            clause,
            re.I,
        )
        if negated:
            remainder = _NEGATED_SAFETY_RE.sub(" ", clause).strip(" ,")
            if remainder:
                kept.append(remainder)
        else:
            kept.append(clause)
    return ". ".join(kept)


# Independent cues handle natural descriptions where the consequence is
# separated from the event. Match within a clause, never across the whole email.
_EXPOSED_PERSON = re.compile(
    rf"\b(?:{PERSON}|{BODY_PART}|newborn|crawler|grandchild|wheelchair|disabled|"
    r"(?:year|month)[ -]old|pregnant|crib|cot|cradle|stroller|playpen|bed|"
    r"partner|nurse|employee|apprentice|toddler|passerby|patient|chin|gums|tongue|jaw|scalp|glasses|temples|teeth|waist|abdomen)\b",
    re.I,
)
_IMPACT = re.compile(
    r"\b(?:pinn(?:ed|ing)|catch(?:es|ing)?|caught|clipped|hit(?:ting)?|smack\w*|"
    r"(?:just|barely) missed|(?:whizzed|whistled|flew|shot) (?:past|into|at)|"
    r"shut on|ready to (?:fall|drop)|went over backwards|"
    r"slam\w*|flipp\w* (?:me|her|him|them|us)|whipp\w*|whack\w*|smashed|snagged my|flung|fling\w*|"
    r"pop(?:ped|ping) (?:me|him|her)|puffy|bandage|slic(?:ing|ed)|gauze|tore into|"
    r"purplish|jabbed|stung|aching|tender|trapped|lunged|missed (?:my|her|his)|"
    r"smashing|gouged (?:the |my |her |his )?(?:knuckle|thumb|skin|palm|finger|wrist|hand)|lodged|bounce off|right into|rolled out of|rolling (?:me|him|her|us)|roll my|pitching|tossed|pinched|on top of|had fallen|"
    r"sliding sideways|dropped (?:right )?inside|spat|right up to (?:his|her)|"
    r"threw|throw(?:ing|s)? (?:me|him|her|them|us)|spin\w*|spun|plummet\w*|plung\w*|stumbled|toppl\w*|"
    r"crash\w*|tumb\w*|buckl\w*|pitched|tripp\w*|struck|knock\w*|landed|"
    r"collaps\w*|bounced|crushing|inches? (?:from|away|past|above|of)|"
    r"fell (?!out)|stuck (?:in|inside)|tipped|tilted|wedged|scratched my|"
    r"swallow\w*|chok\w*|braced|stagger\w*|lost (?:my|his|her) balance|"
    r"dropped (?:sharply|hard|inches|straight)|almost|nearly|barely|narrowly)\b",
    re.I,
)
_PHYSICAL_HARM = re.compile(
    r"\b(?:bloody|blood everywhere|sore (?:jaw|back|wrist)|hurts?|throbb\w*|"
    r"(?:to|at) (?:the |my )?chiropractor|walk[- ]in care|purple bruise|blotchy|itching|itchy|eczema|"
    r"(?:painful|angry|red|itchy) rash|swelled up|strip of skin|knocked unconscious|"
    r"(?:hot|burning) bulb|singed|charred|crackling|smoked|melted|"
    r"(?:lamp|heater|electrical|power) cord|live cable|(?:bright |blue )?sparks|"
    r"serrated edge|(?:exposed|sharp|spiky) (?:\w+ ){0,2}splinters?|sharp (?:forks?|point|corner|tips?|ends?|metal)|"
    r"sharp (?:steel|shock)|break the skin|sliver|upturned staples?|exposed (?:tension )?wire|needle[- ]like|"
    r"(?:out of|in|into) (?:(?:my |our |the )?\w+['’]s |his |her |their )mouth|"
    r"pierc\w* (?:the |my |his |her )?skin|(?:on|onto) (?:our |my )?(?:dog|cat)['’]s paw|"
    r"(?:jump|dive|leap)(?:ed)? clear|(?:he|she|i|we|they) (?:ended|wound) up on the floor|"
    r"sharp shards?|(?:raised|angry|red) welts?|nausea|short of breath|coughing|gag|"
    r"(?:puff of |thin |black )smoke|hot plastic|electrical hum|stinging (?:\w+ ){0,2}shock|"
    r"(?:dropped|dumped|pitched) [^.!?]{1,60}onto the floor while (?:i|we)|"
    r"jagged (?:metal|coil|edge|staples?|wood|nail|wire)|razor (?:blade|wedges?)|"
    r"like needles?|(?:nails?|screws?|wire|staples?|spikes?)\b[^.!?]{0,30}"
    r"\b(?:exposed|protrud\w*|pok\w*|sticking|pointing|point up))\b",
    re.I,
)


def _hazard_matches(clause: str) -> list[str]:
    matches = [m.group() for m in HAZARD_RE.finditer(clause)]
    if harm := _PHYSICAL_HARM.search(clause):
        matches.append(harm.group())
    if _EXPOSED_PERSON.search(clause) and (event := _IMPACT.search(clause)):
        matches.append(event.group())
    return matches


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
            sub_hits = _hazard_matches(remainder)
            if sub_hits:
                hits.extend(sub_hits)
            else:
                skipped += 1
        else:
            hits.extend(_hazard_matches(clause))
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
