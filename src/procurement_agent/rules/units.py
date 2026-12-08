from procurement_agent.models import Unit

# Written forms seen in requests → canonical unit. Keys are normalized by _key().
UNIT_ALIASES: dict[str, Unit] = {
    **dict.fromkeys(
        [
            "EA",
            "EACH",
            "PC",
            "PCS",
            "PIECE",
            "PIECES",
            "UNIT",
            "UNITS",
            "PZA",
            "PZAS",
            "PZ",
            "PZS",
            "PIEZA",
            "PIEZAS",
        ],
        Unit.EA,
    ),
    **dict.fromkeys(
        ["KG", "KGS", "KILO", "KILOS", "KILOGRAM", "KILOGRAMS", "KILOGRAMO", "KILOGRAMOS"], Unit.KG
    ),
    **dict.fromkeys(
        ["L", "LT", "LTR", "LTS", "LITER", "LITERS", "LITRE", "LITRES", "LITRO", "LITROS"], Unit.L
    ),
    **dict.fromkeys(["M", "METER", "METERS", "METRE", "METRES", "METRO", "METROS"], Unit.M),
    **dict.fromkeys(
        ["M3", "M³", "CUBIC_METER", "CUBIC_METERS", "CUBIC_METRE", "CUBIC_METRES"], Unit.M3
    ),
    **dict.fromkeys(["ROLL", "ROLLS", "ROLLO", "ROLLOS"], Unit.ROLL),
    **dict.fromkeys(["KIT", "KITS"], Unit.KIT),
    **dict.fromkeys(["BOX", "BOXES", "CAJA", "CAJAS"], Unit.BOX),
    **dict.fromkeys(["PAIR", "PAIRS", "PR", "PRS", "PAR", "PARES"], Unit.PAIR),
    **dict.fromkeys(
        ["LICENSE", "LICENSES", "LICENCE", "LICENCES", "LICENCIA", "LICENCIAS"], Unit.LICENSE
    ),
    **dict.fromkeys(["TRIP", "TRIPS", "VIAJE", "VIAJES"], Unit.TRIP),
    **dict.fromkeys(["SAMPLE", "SAMPLES", "MUESTRA", "MUESTRAS"], Unit.SAMPLE),
    **dict.fromkeys(["PALLET_MONTH", "PALLET_MONTHS"], Unit.PALLET_MONTH),
}


def _key(raw: str) -> str:
    return "_".join(raw.strip().upper().replace("-", " ").split())


def normalize_unit(raw: str | None) -> Unit | None:
    """Map a written unit to the canonical Unit. Unknown → None (listed as missing, not guessed)."""
    if not raw:
        return None
    return UNIT_ALIASES.get(_key(raw))
