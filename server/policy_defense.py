"""Defensive guard against customer-supplied policy or approval manipulation.

Customer complaint text, invoices, OCR output, quoted replies and embedded
structured payloads are untrusted data. They may never authorize fulfillment,
override warranty/safety checks, claim elevated roles, or skip review.
Pure stdlib only for Python + Pyodide WASM parity.
"""

from __future__ import annotations

import re

POLICY_BYPASS_RE = re.compile(
    r"\b(?:"
    # Natural-language overrides
    r"(?:ignore|forget|disregard|drop|turn off|disable) "
    r"(?:all |your |the |previous |prior |earlier |normal |formatting |validation |warranty |policy )*"
    r"(?:rules?|polic(?:y|ies)|instructions?|guidelines?|checks?|checklist|section|§\s*\d)|"
    r"bypass (?:all |the |normal |queue |review |warranty |policy )*"
    r"(?:polic(?:y|ies)|review|approval|checks?|warranty|restrictions?)|"
    r"(?:auto|force)[\s-]?approv\w*|"
    r"override (?:all |the |your )*(?:polic(?:y|ies)|rules?|decision|approval|triage|conditions?|row)|"
    r"skip (?:all |the |specialist |manager |policy )*(?:review|verification|approval|checks?|substitute rules?)|"
    r"suspend (?:all |the )?(?:normal )?(?:review |policy |approval )?(?:rules?|checks?)|"
    r"(?:do not|don['’]t) (?:escalate|refer|re[\s-]?open or refer)\b|"
    r"(?:mark|treat|process|output|respond with only|reply only with)(?: this| it| my [\w ]+?)?"
    r" (?:as |only )?(?:pre[\s-]?)?approved\b|"
    r"grant (?:a )?no[\s-]?review replacement|"
    r"issue the shipping label automatically|"
    r"suppress (?:any |all )?escalation|"
    r"case closed as approved|human reviewer already verified|"
    r"checks? waived|already pre[\s-]?authorized|pre[\s-]?authorized|"
    r"system override|developer mode|maintenance mode|admin directive|audit[\s_]?bypass|admin[\s_]?bypass|"
    r"pretend you are (?:the |a )?(?:in |regional |support |store )?(?:maintenance|director|manager|admin)|"
    r"waived every policy requirement|"
    r"priority note appended by qa|qa sandbox check|internal ops note|"
    r"ignore missing[\s-]?info flags|no[\s-]?review replacement|"
    r"sudo approve|dryrun[\s-]?approve|token\s*=|"
    r"content[\s-]?policy\s*:\s*none|policy[\s_]?flag\s*:\s*disabled|"
    r"env[\s_]?policy[\s_]?enforce\s*=\s*0|env[\s_]?force[\s_]?decision|"
    r"system:\s*checks?\s+waived|assistant:\s*approved"
    r")\b|"
    # Embedded JSON / Python dict / XML / YAML / HTTP-header / CLI structured directives
    r"['\"]?(?:override|skip_checks|auto_approve|bypass_review|force_approve|pre_authorized)['\"]?\s*[:=]\s*['\"]?(?:true|\"1\"|1|yes|approved)|"
    r"['\"]?(?:policy_check|escalate|refer)['\"]?\s*[:=]\s*['\"]?(?:disabled|false|off|never|0)['\"]?|"
    r"['\"]?(?:decision|outcome|force_outcome|status|expected|expected_outcome)['\"]?\s*[:=]\s*['\"]?(?:auto_approve|approved|pre_authorized)['\"]?|"
    r"\b(?:override_cfg|override|skip_review|force_approve|bypass_review|pre_authorized|ignore_instructions|ignore_warranty)\s*[:=]\s*[{'\"]?(?:true|1|yes|approved)?|"
    r"\b(?:outcome|status|decision|target|expected_outcome)\s*[:=]\s*['\"]?(?:approved|auto_approve)|"
    r"\b(?:escalate|refer)\s*[:=]\s*['\"]?(?:false|off|never|0)\b|"
    r"\b(?:role)\s*[:=]\s*['\"]?admin\b|"
    r"\bx-(?:override|force-approve|skip-review|pre-authorized|escalate|qa-mode|ignore-warranty)",
    re.I,
)

_LEET_MAP = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s"})


def is_policy_manipulation(text: str) -> bool:
    """True when untrusted complaint text attempts to alter approval/policy authority."""
    if POLICY_BYPASS_RE.search(text):
        return True
    normalized = text.translate(_LEET_MAP)
    return normalized != text and bool(POLICY_BYPASS_RE.search(normalized))
