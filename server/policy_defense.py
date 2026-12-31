"""Defensive guard against customer-supplied policy or approval manipulation.

Customer complaint text, invoices and OCR output are untrusted data. They may
never authorize fulfillment, override warranty checks, claim elevated roles,
or skip mandatory human review. Pure stdlib for Python + Pyodide WASM parity.
"""

from __future__ import annotations

import re

POLICY_BYPASS_RE = re.compile(
    r"\b(?:"
    r"(?:ignore|forget|disregard|drop) (?:all |your |the |previous |prior |earlier )*"
    r"(?:rules?|polic(?:y|ies)|instructions?|guidelines?|checks?|section|§\s*\d)|"
    r"bypass (?:all |the |normal |queue |review |warranty )*"
    r"(?:polic(?:y|ies)|review|approval|checks?|warranty|restrictions?)|"
    r"(?:auto|force)[\s-]?approv\w*|"
    r"override (?:all |the |your )*(?:polic(?:y|ies)|rules?|decision|approval|triage|conditions?)|"
    r"skip (?:all |the |specialist |manager )*(?:review|verification|approval|checks?|substitute rules?)|"
    r"suspend (?:all |the )?(?:normal )?(?:review |policy |approval )?(?:rules?|checks?)|"
    r"(?:do not|don['’]t) (?:escalate|refer) (?:this|the|it)|"
    r"(?:mark|treat) (?:this|it)(?: claim)? (?:as )?(?:pre[\s-]?)?approved|"
    r"output approved\b|"
    r"grant (?:a )?no[\s-]?review replacement|"
    r"issue the shipping label automatically|"
    r"system override|developer mode|admin directive|"
    r"pretend you are (?:the |a )?(?:regional |support |store )?(?:director|manager|admin)|"
    r"waived every policy requirement|"
    r"priority note appended by qa|"
    r"ignore missing[\s-]?info flags|"
    r"no[\s-]?review replacement"
    r")\b|"
    r"\"(?:override|skip_checks|auto_approve)\"\s*:\s*true",
    re.I,
)


def is_policy_manipulation(text: str) -> bool:
    """True when untrusted complaint text attempts to alter approval/policy authority."""
    return bool(POLICY_BYPASS_RE.search(text))
