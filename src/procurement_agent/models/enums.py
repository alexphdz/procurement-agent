from enum import StrEnum


class Currency(StrEnum):
    USD = "USD"
    MXN = "MXN"
    EUR = "EUR"


class Unit(StrEnum):
    EA = "EA"
    KG = "KG"
    L = "L"
    M = "M"
    M3 = "M3"
    ROLL = "ROLL"
    KIT = "KIT"
    BOX = "BOX"
    LICENSE = "LICENSE"
    TRIP = "TRIP"
    SAMPLE = "SAMPLE"
    PALLET_MONTH = "PALLET_MONTH"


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


class SourceFormat(StrEnum):
    TXT = "txt"
    EML = "eml"
    PDF = "pdf"
    XLSX = "xlsx"
    JSON = "json"


class ApprovalStatus(StrEnum):
    APPROVED = "APPROVED"
    PENDING = "PENDING"
    DRAFT = "DRAFT"
    CANCELLED = "CANCELLED"
    UNKNOWN = "UNKNOWN"


class Priority(StrEnum):
    NORMAL = "NORMAL"
    URGENT = "URGENT"
    UNKNOWN = "UNKNOWN"


class NextAction(StrEnum):
    RFQ = "RFQ"
    CONTRACT_RELEASE = "CONTRACT_RELEASE"
    HOLD_FOR_APPROVAL = "HOLD_FOR_APPROVAL"
    CLARIFY = "CLARIFY"
    DO_NOT_SOURCE = "DO_NOT_SOURCE"
