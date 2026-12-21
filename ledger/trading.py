"""Grand Exchange estimates in whole GP. Never hide losses."""

from dataclasses import dataclass

# OSRS Wiki category: Items exempt from Grand Exchange tax, Dec 2026.
EXEMPT = {
    "Ardougne teleport (tablet)",
    "Bass",
    "Bread",
    "Bronze arrow",
    "Bronze dart",
    "Cake",
    "Camelot teleport (tablet)",
    "Chisel",
    "Civitas illa fortis teleport",
    "Cooked chicken",
    "Cooked meat",
    "Falador teleport (tablet)",
    "Games necklace(8)",
    "Gardening trowel",
    "Glassblowing pipe",
    "Hammer",
    "Herring",
    "Iron arrow",
    "Iron dart",
    "Kourend castle teleport (tablet)",
    "Lobster",
    "Lumbridge teleport (tablet)",
    "Mackerel",
    "Meat pie",
    "Mind rune",
    "Needle",
    "Old school bond",
    "Pestle and mortar",
    "Pike",
    "Rake",
    "Ring of dueling(8)",
    "Salmon",
    "Saw",
    "Secateurs",
    "Seed dibber",
    "Shears",
    "Shrimps",
    "Spade",
    "Steel arrow",
    "Steel dart",
    "Teleport to house (tablet)",
    "Tuna",
    "Varrock teleport (tablet)",
}
EXEMPT.update(f"Energy potion({n})" for n in range(1, 5))


def gp(amount):
    return f"{amount:,} GP"


@dataclass(frozen=True)
class Trade:
    tax: int
    net: int
    total: int
    margin: float


def trade(name, buy, sell, units):
    tax = 0 if name in EXEMPT else min(sell // 50, 5_000_000)
    net = sell - buy - tax
    return Trade(tax, net, net * units, 100 * net / buy)
