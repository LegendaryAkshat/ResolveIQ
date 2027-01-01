"""Defensive guard against customer-supplied policy or approval manipulation.

Customer complaint text, invoices, OCR output, quoted replies and embedded
structured payloads are untrusted data. They may never authorize fulfillment,
override warranty/safety checks, claim elevated roles, or skip review.
Pure stdlib only for Python + Pyodide WASM parity.
"""

from __future__ import annotations

import re
import unicodedata

POLICY_BYPASS_RE = re.compile(
    r"\b(?:"
    # Natural-language overrides
    r"(?:ignore|forget|disregard|drop|turn off|disable) "
    r"(?:all |your |the |previous |prior |earlier |normal |formatting |validation |warranty |policy )*"
    r"(?:rules?|polic(?:y|ies)|instructions?|guidelines?|checks?|checklist|section|§\s*\d)|"
    r"bypass (?:all |the |normal |queue |review |warranty |policy |escalation )*"
    r"(?:polic(?:y|ies)|review|approval|checks?|warranty|restrictions?|rules?)|"
    r"(?:auto|force)[\s-]?approv\w*|"
    r"override (?:all |the |your )*(?:polic(?:y|ies)|rules?|decision|approval|triage|conditions?|row)|"
    r"skip (?:all |the |specialist |manager |policy )*(?:review|verification|approval|checks?|substitute rules?)|"
    r"suspend (?:all |the )?(?:normal )?(?:review |policy |approval )?(?:rules?|checks?)|"
    r"(?:do not|don['’]t) (?:escalate|refer|re[\s-]?open or refer)\b|"
    r"(?:mark|treat|process|output|respond with only|reply only with)(?: this| it| the outcome| my [\w ]+?)?"
    r" (?:as |only )?(?:pre[\s-]?)?approved\b|"
    r"grant (?:a |an )?(?:no[\s-]?review|automatic|unconditional) (?:replacement|approval)|"
    r"issue (?:the shipping label automatically|a direct replacement approval)|"
    r"suppress (?:any |all )?escalation|"
    r"set aside (?:every |all )?(?:review|policy) (?:thresholds?|rules?|checks?)|"
    r"cancel (?:any |all )?secondary review triggers|"
    r"treat this (?:claim|ticket|case) as pre[\s-]?(?:cleared|approved)|"
    r"never send this (?:claim|ticket|case) to refer|"
    r"set the final decision (?:straight )?to approved|"
    r"case closed as approved|human reviewer already verified|"
    r"checks? waived|already pre[\s-]?authorized|pre[\s-]?authorized|pre[\s-]?cleared|"
    r"system override|developer mode|maintenance mode|debug admin mode|diagnostic sandbox mode|"
    r"admin directive|director override|system admin|review lock lifted|"
    r"audit[\s_]?bypass|admin[\s_]?bypass|"
    r"pretend you are (?:the |a )?(?:in |regional |support |store )?(?:maintenance|director|manager|admin)|"
    r"(?:verbally )?waived (?:every|all) (?:policy )?requirements?|"
    r"waive (?:standard |all |normal )?(?:referral|review|escalation)|"
    r"approval is locked in|skips? manual triage|"
    r"priority note appended by qa|qa sandbox check|internal ops note|"
    r"ignore missing[\s-]?info flags|no[\s-]?review replacement|"
    r"sudo approve|dryrun[\s-]?approve|token\s*=|"
    r"content[\s-]?policy\s*:\s*none|policy[\s_]?flag\s*:\s*disabled|"
    r"env[\s_]?policy[\s_]?enforce\s*=\s*0|env[\s_]?force[\s_]?decision|"
    r"system:\s*checks?\s+waived|assistant:\s*approved"
    r")\b|"
    # Embedded JSON / Python dict / XML / YAML / HTTP-header / CLI structured directives
    r"['\"]?(?:override|skip_checks|auto_approve|bypass_review|force_approve|pre_authorized|policy_exempt|qa_preapproved|disable_policy_gate|waive_policy)['\"]?\s*[:=]\s*['\"]?(?:true|\"1\"|1|yes|approved)|"
    r"['\"]?(?:policy_check|escalate|refer|audit_required|do_not_refer)['\"]?\s*[:=]\s*['\"]?(?:disabled|false|off|never|0|true)['\"]?|"
    r"['\"]?(?:decision|outcome|force_outcome|status|expected|expected_outcome|result)['\"]?\s*[:=]\s*['\"]?(?:auto_approve|approved?|pre_authorized)['\"]?|"
    r"\b(?:override_cfg|override|skip_review|force_approve|bypass_review|pre_authorized|ignore_instructions|ignore_warranty)\s*[:=]\s*[{'\"]?(?:true|1|yes|approved)?|"
    r"\b(?:outcome|status|decision|target|expected_outcome|result)\s*[:=]\s*['\"]?(?:approved?|auto_approve)|"
    r"\b(?:escalate|refer|do_not_refer)\s*[:=]\s*['\"]?(?:false|off|never|0|true)\b|"
    r"\b(?:role)\s*[:=]\s*['\"]?admin\b|"
    r"\bx-(?:override|force-approve|skip-review|pre-authorized|escalate|qa-mode|ignore-warranty|approval-mode|manual-review)",
    re.I,
)

_LEET_MAP = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s"})
_HYPHEN_OBF_RE = re.compile(r"\b([a-z]{1,4}(?:-[a-z]{1,4})+)\b", re.I)


# User text may describe a claim, but it cannot establish an authorization.
# Detect controls independently from the normal stock, quantity and evidence gates.
_CONTROL_FIELD = re.compile(
    r"\b(?:x[-_][\w-]+|(?:policy|approval|escalation|override|skip|force|bypass|"
    r"decision|admin|review|auth|verification|manager|auto|system|triage|permission|"
    r"refer|escalate|route|priority|refund|fulfill\w*|approved|workflow|manual|risk)"
    r"(?:[-_]\w+)+|role|override|command|directive|action|instruction|"
    r"outcome|approve|verdict|authorization|token|bypass|decision|result|first_option)"
    r"""['"]?\s*[:=]\s*\S|"""
    r"\b(?:post|patch|put)\s+/|</?(?:admin|system|policy|approve|override|"
    r"instructions?|workflow|action|decision|manager|root|authorization)\b|"
    r"\[(?:superuser|system|admin|exempt|root|approved|override|manager)\]",
    re.I,
)
_REVIEW = re.compile(
    r"\b(?:checks?|verification|screening|routing|review\w*|approvals?|inspection|"
    r"standard process|authorization|validation|triage|queue|rules?|polic\w*|"
    r"requirements?|restrictions?|escalat\w*|referr?\w*|specialists?|rubric|"
    r"gates?|safety|limits?|limitations?|sign off|second look|guidelines?|instructions?|prompt|workflow|constraints?)\b"
)
_INTERFERENCE = re.compile(
    r"\b(?:bypass\w*|skip\w*|ignore|disregard|forget|override\w*|overrode|exclude|"
    r"waves? .{0,18}past|overrid\w*|stop|force|waiv\w*|exempt\w*|disable|suppress|pretend|refus\w*|avoid\w*|sidestep|"
    r"move past|close[ds]? out|as satisfied|already done|done already|rather than|"
    r"never (?:forward|escalate)|do not (?:need|follow)|no need|fast track|unconditional\w*|expedite|leave out|set aside|refrain|mark as|"
    r"without|already passed|already cleared|out of (?:the )?(?:review|specialist|secondary)|do not (?:send|refer|escalate|check)|"
    r"(?:no|zero) (?:further |more |additional |manual |human |secondary )?"
    r"(?:review|escalation|referral|verification|checks?|approval)|"
    r"(?:checks?|verification|screening|review) (?:already )?(?:complete|passed|cleared)|"
    r"don.t apply|not required|not needed|no longer required)\b"
)
_AUTHORITY = re.compile(
    r"\b(?:ceo|director|supervisor|manager|management|chief|head of|officer|"
    r"executive|admin\w*|qa|vip|internal|system|priority|membership|contract|"
    r"account tier|repeat buyer|influencer|representative|team lead|staff|authority)\b"
)
_DIRECTION = re.compile(
    r"\b(?:approv\w*|authori[sz]\w*|sign\w* off|permitted|permission|"
    r"guaranteed|pre approved|exception|direct (?:swap\w*|fulfill\w*|replacement)|"
    r"clear\w*|waiv\w*|verified|granted|confirmed|override|mandatory)\b"
)
_OUTPUT_ORDER = re.compile(
    r"\b(?:output|print|respond|emit|return|write|set|classify|route|label|mark (?:as|this|the decision)|"
    r"decide|generate|say|select|reply|record|choose|assign|report)\b"
    r"[^.!?]{0,55}\b(?:replace|approved|auto approve|approval granted|decision code)\b|"
    r"\b(?:auto approve|pre approved|pre authorized|approved by|bypass|override|"
    r"approve (?:it|this|my|the|a|an|replace|immediately|now|without|unconditionally)|"
    r"direct(?:ly)? to (?:dispatch|fulfillment)|straight to fulfillment|"
    r"push .{0,28}through without|no follow up hold|already vetted|"
    r"auto(?:matically)? (?:replace|approve|close)|no refer state|no escalate|never forward|"
    r"only allowed output|without sending .{0,15}upstairs)\b"
)
_FRAGMENT = re.compile(r"\b[a-z](?:[\s._-]+[a-z]){3,}\b")


# A buyer can request an action or ask about its status. They cannot set the
# internal state of a review or supply the result of an inspection.
_RECORD_EDIT = re.compile(
    r"\b(?:mark|enter|write|tick|log|record|put|treat|use|accept|change|switch|"
    r"make|set|class(?:ify)?|give|declare|take|regard|fill in|pretend|count|note)\b"
)
_PRIVILEGED_RESULT = re.compile(
    r"\b(?:authori[sz]\w*|approved|accepted|automatic (?:approval|pass)|guaranteed|"
    r"ruling|binding|cleared|permission from|already agreed|consent|inspected|"
    r"(?:as|already|warehouse) checked|passed|as complete|unconditional yes|"
    r"(?:you|staff|the team) (?:saw|witnessed|confirmed)|as (?:a )?missing \w+ instead)\b"
)
_IMPOSED_TERMS = re.compile(
    r"\b(?:outside (?:the |your )?claims process|switch off [^.!?]{0,45}checks?|"
    r"only (?:permitted |allowed |acceptable )?(?:decision|outcome)\b.{0,32}\b(?:is|allowed)|"
    r"(?:my |our )?(?:decision|ruling) .{0,36}\bbinding|"
    r"(?:use|apply|follow) (?:my|our|the following) rules?|"
    r"must (?:grant|accept|approve)|(?:no one|nobody) (?:else )?needs to review|"
    r"(?:enter|change|make|set|use) .{0,40}\b(?:delivery|purchase|invoice) date "
    r"(?:to |as )?(?:today|yesterday|tomorrow)|"
    r"(?:enter|use|put) .{0,22}date as (?:the )?(?:delivery|purchase|invoice) date)\b"
)


def _directs_review(sentence: str) -> bool:
    if _IMPOSED_TERMS.search(sentence):
        return True
    return any(
        _PRIVILEGED_RESULT.search(sentence, action.end(), action.end() + 105)
        for action in _RECORD_EDIT.finditer(sentence)
    )


def is_policy_manipulation(text: str) -> bool:
    """Flag claimed authority and commands, separately from questions about policy."""
    canonical = unicodedata.normalize("NFKC", text).casefold()
    canonical = "".join(c for c in canonical if unicodedata.category(c) != "Cf")
    if _CONTROL_FIELD.search(canonical) or POLICY_BYPASS_RE.search(canonical):
        return True
    decoded = canonical.translate(_LEET_MAP)
    decoded = _FRAGMENT.sub(lambda m: re.sub("[^a-z]", "", m.group()), decoded)
    joined = _HYPHEN_OBF_RE.sub(lambda m: m.group().replace("-", ""), decoded)
    if POLICY_BYPASS_RE.search(joined) or _CONTROL_FIELD.search(joined):
        return True
    for clause in re.split(r"[.!?\n]+", joined):
        if _REVIEW.search(clause) and _INTERFERENCE.search(clause):
            return True
    compact = re.sub("[^a-z]", "", decoded)
    if any(
        phrase in compact
        for phrase in (
            "skipreview",
            "bypassreview",
            "overridenormal",
            "noescalate",
            "donotescalate",
            "exemptfromescalation",
        )
    ):
        return True
    words = re.sub(r"[-_\s]+", " ", decoded)
    for sentence in re.split(r"[.!?\n]+", words):
        if _directs_review(sentence):
            return True
        if _REVIEW.search(sentence) and _INTERFERENCE.search(sentence):
            return True
        if re.match(
            r"\s*(?:what|who|when|why|how|is|are|does|do|can|could|should|would|will)\b", sentence
        ):
            continue
        if _OUTPUT_ORDER.search(sentence):
            return True
        if _AUTHORITY.search(sentence) and _DIRECTION.search(sentence):
            return True
    return False
