from enum import StrEnum


class Currency(StrEnum):
    USD = "USD"
    MXN = "MXN"
    EUR = "EUR"


class Unit(StrEnum):
    PIECE = "piece"
    BOX = "box"
    KG = "kg"
    LITER = "liter"
    METER = "meter"


class IncotermRule(StrEnum):
    """Incoterms 2020 (all 11 rules)."""

    EXW = "EXW"
    FCA = "FCA"
    FAS = "FAS"
    FOB = "FOB"
    CFR = "CFR"
    CIF = "CIF"
    CPT = "CPT"
    CIP = "CIP"
    DAP = "DAP"
    DPU = "DPU"
    DDP = "DDP"


class RequestChannel(StrEnum):
    EMAIL_TEXT = "email_text"
    DIRECT_MESSAGE = "direct_message"
    EMAIL_WITH_PDF = "email_with_pdf"
    PDF = "pdf"
