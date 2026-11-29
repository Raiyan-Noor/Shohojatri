"""The 64 districts of Bangladesh, for targeting campaign messages (COMPANION_SPEC §17).

Codes only. The names live in the message catalogue under `districts.*` in both languages,
because this is a fixed enumeration rather than user content — CLAUDE.md §6's `_bn`/`_en`
column rule is for things people write, not for a list that never changes.

Grouped by division so the picker can show headings; a parent in a district town looks for
their division first.

Pure data, no I/O.
"""

BY_DIVISION: dict[str, tuple[str, ...]] = {
    "barishal": (
        "barguna",
        "barishal",
        "bhola",
        "jhalokati",
        "patuakhali",
        "pirojpur",
    ),
    "chattogram": (
        "bandarban",
        "brahmanbaria",
        "chandpur",
        "chattogram",
        "coxs-bazar",
        "cumilla",
        "feni",
        "khagrachhari",
        "lakshmipur",
        "noakhali",
        "rangamati",
    ),
    "dhaka": (
        "dhaka",
        "faridpur",
        "gazipur",
        "gopalganj",
        "kishoreganj",
        "madaripur",
        "manikganj",
        "munshiganj",
        "narayanganj",
        "narsingdi",
        "rajbari",
        "shariatpur",
        "tangail",
    ),
    "khulna": (
        "bagerhat",
        "chuadanga",
        "jashore",
        "jhenaidah",
        "khulna",
        "kushtia",
        "magura",
        "meherpur",
        "narail",
        "satkhira",
    ),
    "mymensingh": (
        "jamalpur",
        "mymensingh",
        "netrokona",
        "sherpur",
    ),
    "rajshahi": (
        "bogura",
        "chapai-nawabganj",
        "joypurhat",
        "naogaon",
        "natore",
        "pabna",
        "rajshahi",
        "sirajganj",
    ),
    "rangpur": (
        "dinajpur",
        "gaibandha",
        "kurigram",
        "lalmonirhat",
        "nilphamari",
        "panchagarh",
        "rangpur",
        "thakurgaon",
    ),
    "sylhet": (
        "habiganj",
        "moulvibazar",
        "sunamganj",
        "sylhet",
    ),
}

CODES: frozenset[str] = frozenset(code for codes in BY_DIVISION.values() for code in codes)


def is_district(code: str) -> bool:
    return code in CODES
