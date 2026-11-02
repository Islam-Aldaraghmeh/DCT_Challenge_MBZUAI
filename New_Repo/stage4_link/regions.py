"""
Stage 4 - the link: names and regions.

    nationality_of("United Kingdom")   -> "UNITED KINGDOM"    (flight departure country -> hotel nationality)
    region_of("UNITED KINGDOM")        -> "Western Europe"    (works for either spelling)
    own_countries(countries, nationalities) -> {nationality: its departure country}

The flight data names countries "United Kingdom"; the hotel data names nationalities "UNITED KINGDOM". Every
country in the flight data matches its nationality by upper case (checked: no exceptions), so the map is just
that. Regions are the level results are reported at: the link is estimated per nationality, where the signal
is, but per-nationality numbers are noisy and add up well into regions.
"""
REGION = {}
for name in ["SAUDI ARABIA", "KUWAIT", "QATAR", "OMAN", "BAHRAIN"]:
    REGION[name] = "Gulf"
for name in ["INDIA", "PAKISTAN"]:
    REGION[name] = "South Asia"
for name in ["EGYPT", "JORDAN", "LEBANON", "MOROCCO", "ISRAEL", "SOUTH AFRICA"]:
    REGION[name] = "Middle East & Africa"
for name in ["RUSSIAN FEDERATION", "KAZAKHSTAN", "UZBEKISTAN", "AZERBAIJAN", "ARMENIA"]:
    REGION[name] = "Russia & CIS"
for name in ["CHINA", "JAPAN", "SOUTH KOREA", "PHILIPPINES", "AUSTRALIA"]:
    REGION[name] = "East Asia & Pacific"
for name in ["UNITED STATES OF AMERICA", "CANADA", "BRAZIL", "MEXICO"]:
    REGION[name] = "Americas"
for name in ["UNITED KINGDOM", "IRELAND", "FRANCE", "GERMANY", "NETHERLANDS", "BELGIUM", "SWITZERLAND",
             "AUSTRIA", "ITALY", "SPAIN", "DENMARK", "SWEDEN", "NORWAY", "FINLAND"]:
    REGION[name] = "Western Europe"
for name in ["POLAND", "CZECHIA", "ROMANIA", "TURKEY"]:
    REGION[name] = "Eastern Europe & Turkey"


def nationality_of(country):
    """Flight departure country -> hotel nationality name."""
    return str(country).upper()


def region_of(name):
    """Hotel nationality or flight departure country -> region (None if unknown)."""
    return REGION.get(str(name).upper())


def regions():
    return sorted(set(REGION.values()))


def own_countries(countries, nationalities):
    """{nationality: its departure country} for the nationalities that have a departure country in `countries`."""
    own = {}
    for country in countries:
        nationality = nationality_of(country)
        if nationality in nationalities:
            own[nationality] = country
    return own
