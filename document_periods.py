"""Display recognized release months without changing the source worksheet."""
import re


MONTH_NAMES = (
    'Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni',
    'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember',
)
MONTH_ALIASES = {
    alias: number
    for number, aliases in enumerate((
        ('jan', 'januari', 'january'),
        ('feb', 'februari', 'february'),
        ('mar', 'maret', 'march'),
        ('apr', 'april'),
        ('mei', 'may'),
        ('jun', 'juni', 'june'),
        ('jul', 'juli', 'july'),
        ('agu', 'ags', 'agt', 'agst', 'agustus', 'aug', 'august'),
        ('sep', 'sept', 'september'),
        ('okt', 'oktober', 'oct', 'october'),
        ('nov', 'november'),
        ('des', 'desember', 'dec', 'december'),
    ), 1)
    for alias in aliases
}


def format_document_period(value):
    """Expand month/year labels; retain unfamiliar or ambiguous text verbatim.

    Two-digit years belong to 2000–2099. Full dates and free-form ranges are
    deliberately left as entered because they are not a single release month.
    """
    candidate = value.strip()
    iso = re.fullmatch(r'([0-9]{4})-(0[1-9]|1[0-2])', candidate)
    if iso:
        year, month = map(int, iso.groups())
    else:
        named = re.fullmatch(r'([A-Za-z]+)\.?(?:\s*[-/]\s*|\s+)([0-9]{4}|[0-9]{2})',
                             candidate)
        if not named:
            return value
        alias, year_text = named.groups()
        month = MONTH_ALIASES.get(alias.casefold())
        if month is None:
            return value
        year = int(year_text) + (2000 if len(year_text) == 2 else 0)
    if year == 0:
        return value
    return f'{MONTH_NAMES[month - 1]} {year}'
