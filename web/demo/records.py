"""The public rule bundle uses plain records in place of server-side Pydantic validation."""

from types import SimpleNamespace


class Record(SimpleNamespace):
    def model_copy(self, *, update):
        return type(self)(**(vars(self) | update))

    def model_dump(self):
        return vars(self)


class Photo(Record):
    result = "missing"
    detail = "No photo supplied."
    signal = score = conflict = None
    comparison = "unavailable"


class Invoice(Record):
    item_note = None
    items = ()
    needs_review = False


class Check(Record):
    guide_ref = None


class Finding(Record):
    options = ()
    photo_request = None
    safety_probability = None
    safety_source = None


Claim = Option = InvoiceItem = ProductMatch = EvidenceStep = EvidenceReport = Record


def suggest_part(product, complaint):
    # MiniLM provides reviewer hints only. A hint never establishes a part match.
    return None
