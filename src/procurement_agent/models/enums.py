from enum import StrEnum


class Currency(StrEnum):
    USD = "USD"
    MXN = "MXN"
    EUR = "EUR"
    CAD = "CAD"


class Unit(StrEnum):
    EA = "EA"
    KG = "KG"
    L = "L"
    M = "M"
    M3 = "M3"
    ROLL = "ROLL"
    KIT = "KIT"
    BOX = "BOX"
    PAIR = "PAIR"
    LICENSE = "LICENSE"
    TRIP = "TRIP"
    SAMPLE = "SAMPLE"
    PALLET_MONTH = "PALLET_MONTH"


class SupplierCategory(StrEnum):
    """Closed list of supplier categories. The agent picks one; code filters by it."""

    METALS_STEEL = "metals_steel"
    CONSTRUCTION_MATERIALS = "construction_materials"
    FOOD_INGREDIENTS = "food_ingredients"
    CHEMICALS = "chemicals"
    PACKAGING = "packaging"
    TEXTILES = "textiles"
    INDUSTRIAL_MRO = "industrial_mro"
    INDUSTRIAL_EQUIPMENT = "industrial_equipment"
    ELECTRICAL_ELECTRONICS = "electrical_electronics"
    IT_HARDWARE_SOFTWARE = "it_hardware_software"
    LOGISTICS_SERVICES = "logistics_services"
    FLEET_AUTOMOTIVE = "fleet_automotive"
    TESTING_SERVICES = "testing_services"
    MAINTENANCE_SERVICES = "maintenance_services"
    OFFICE_FURNITURE = "office_furniture"
    SAFETY_PPE = "safety_ppe"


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
