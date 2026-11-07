"""
Stage 4 - the link: names and regions.

    nationality_of("United Kingdom")   -> "UNITED KINGDOM"    (flight departure country -> hotel nationality)
    region_of("UNITED KINGDOM")        -> "Western Europe"    (works for either spelling)
    own_countries(countries, nationalities) -> {nationality: its departure country}

The flight data names countries "United Kingdom"; the hotel data names nationalities "UNITED KINGDOM". Every
country in the flight data matches its nationality by upper case (checked: no exceptions), so the map is just
that. Regions are the level results are reported at: the link is estimated per nationality, where the signal
is, but per-nationality numbers are noisy and add up well into regions.

Two blocks. The first is the 45 hotel nationalities (the markets with data). The second assigns every other
country in the world to the same 8 regions, by geography and travel market (the team's judgment, 7 Nov 2026), so
that a country new to the data always has a region to borrow its conversion rate from; a few are judgment calls
(Ukraine, Georgia, Moldova with Russia & CIS; Greece and Cyprus with Western Europe; the Caucasus with CIS).
ALIASES covers other spellings of the same country ("Russia", "USA", "Türkiye", "Viet Nam").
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
HOTEL_MARKETS = set(REGION)      # the 45 nationalities with hotel data

# ---------------------------------------------------------------------
# Every other country, same 8 regions (no data for these: a region is all they get)
# ---------------------------------------------------------------------
for name in ["UNITED ARAB EMIRATES", "YEMEN"]:
    REGION.setdefault(name, "Gulf")
for name in ["BANGLADESH", "SRI LANKA", "NEPAL", "MALDIVES", "BHUTAN", "AFGHANISTAN"]:
    REGION.setdefault(name, "South Asia")
for name in ["IRAQ", "SYRIA", "IRAN", "PALESTINE", "TUNISIA", "ALGERIA", "LIBYA", "SUDAN", "SOUTH SUDAN", "ETHIOPIA",
             "ERITREA", "DJIBOUTI", "SOMALIA", "KENYA", "UGANDA", "TANZANIA", "RWANDA", "BURUNDI", "NIGERIA", "GHANA",
             "SENEGAL", "COTE D'IVOIRE", "CAMEROON", "MALI", "NIGER", "CHAD", "MAURITANIA", "GAMBIA", "GUINEA",
             "GUINEA-BISSAU", "SIERRA LEONE", "LIBERIA", "BURKINA FASO", "TOGO", "BENIN", "GABON", "CONGO",
             "DEMOCRATIC REPUBLIC OF THE CONGO", "EQUATORIAL GUINEA", "CENTRAL AFRICAN REPUBLIC", "SAO TOME AND PRINCIPE",
             "ANGOLA", "ZAMBIA", "ZIMBABWE", "MOZAMBIQUE", "MALAWI", "BOTSWANA", "NAMIBIA", "LESOTHO", "ESWATINI",
             "MADAGASCAR", "MAURITIUS", "SEYCHELLES", "COMOROS", "CABO VERDE"]:
    REGION.setdefault(name, "Middle East & Africa")
for name in ["GEORGIA", "KYRGYZSTAN", "TAJIKISTAN", "TURKMENISTAN", "BELARUS", "MOLDOVA", "UKRAINE"]:
    REGION.setdefault(name, "Russia & CIS")
for name in ["NEW ZEALAND", "HONG KONG", "MACAO", "TAIWAN", "MONGOLIA", "NORTH KOREA", "THAILAND", "VIETNAM", "MALAYSIA",
             "SINGAPORE", "INDONESIA", "CAMBODIA", "LAOS", "MYANMAR", "BRUNEI", "TIMOR-LESTE", "PAPUA NEW GUINEA", "FIJI",
             "SAMOA", "TONGA", "VANUATU", "SOLOMON ISLANDS", "KIRIBATI", "MICRONESIA", "PALAU", "MARSHALL ISLANDS",
             "NAURU", "TUVALU"]:
    REGION.setdefault(name, "East Asia & Pacific")
for name in ["ARGENTINA", "CHILE", "COLOMBIA", "PERU", "VENEZUELA", "ECUADOR", "BOLIVIA", "PARAGUAY", "URUGUAY", "GUYANA",
             "SURINAME", "PANAMA", "COSTA RICA", "NICARAGUA", "HONDURAS", "EL SALVADOR", "GUATEMALA", "BELIZE", "CUBA",
             "DOMINICAN REPUBLIC", "HAITI", "JAMAICA", "TRINIDAD AND TOBAGO", "BAHAMAS", "BARBADOS", "PUERTO RICO",
             "SAINT LUCIA", "GRENADA", "SAINT VINCENT AND THE GRENADINES", "ANTIGUA AND BARBUDA", "SAINT KITTS AND NEVIS",
             "DOMINICA"]:
    REGION.setdefault(name, "Americas")
for name in ["PORTUGAL", "GREECE", "CYPRUS", "MALTA", "LUXEMBOURG", "ICELAND", "LIECHTENSTEIN", "MONACO", "ANDORRA",
             "SAN MARINO", "VATICAN CITY"]:
    REGION.setdefault(name, "Western Europe")
for name in ["HUNGARY", "SLOVAKIA", "SLOVENIA", "CROATIA", "BOSNIA AND HERZEGOVINA", "SERBIA", "MONTENEGRO",
             "NORTH MACEDONIA", "ALBANIA", "KOSOVO", "BULGARIA", "LITHUANIA", "LATVIA", "ESTONIA"]:
    REGION.setdefault(name, "Eastern Europe & Turkey")

# other spellings of the same country -> the name used above
ALIASES = {
    "RUSSIA": "RUSSIAN FEDERATION", "UNITED STATES": "UNITED STATES OF AMERICA", "USA": "UNITED STATES OF AMERICA",
    "US": "UNITED STATES OF AMERICA", "UK": "UNITED KINGDOM", "GREAT BRITAIN": "UNITED KINGDOM",
    "BRITAIN": "UNITED KINGDOM", "ENGLAND": "UNITED KINGDOM", "TÜRKIYE": "TURKEY", "TURKIYE": "TURKEY",
    "REPUBLIC OF KOREA": "SOUTH KOREA", "KOREA, REPUBLIC OF": "SOUTH KOREA", "KOREA": "SOUTH KOREA",
    "DEMOCRATIC PEOPLE'S REPUBLIC OF KOREA": "NORTH KOREA", "VIET NAM": "VIETNAM", "CZECH REPUBLIC": "CZECHIA",
    "IRAN (ISLAMIC REPUBLIC OF)": "IRAN", "IRAN, ISLAMIC REPUBLIC OF": "IRAN", "SYRIAN ARAB REPUBLIC": "SYRIA",
    "STATE OF PALESTINE": "PALESTINE", "PALESTINE, STATE OF": "PALESTINE", "IVORY COAST": "COTE D'IVOIRE",
    "CÔTE D'IVOIRE": "COTE D'IVOIRE", "UAE": "UNITED ARAB EMIRATES", "EMIRATES": "UNITED ARAB EMIRATES",
    "HOLLAND": "NETHERLANDS", "MACAU": "MACAO", "SWAZILAND": "ESWATINI", "BURMA": "MYANMAR", "EAST TIMOR": "TIMOR-LESTE",
    "CAPE VERDE": "CABO VERDE", "BOLIVIA (PLURINATIONAL STATE OF)": "BOLIVIA",
    "VENEZUELA (BOLIVARIAN REPUBLIC OF)": "VENEZUELA", "LAO PEOPLE'S DEMOCRATIC REPUBLIC": "LAOS",
    "UNITED REPUBLIC OF TANZANIA": "TANZANIA", "TANZANIA, UNITED REPUBLIC OF": "TANZANIA",
    "REPUBLIC OF MOLDOVA": "MOLDOVA", "MOLDOVA, REPUBLIC OF": "MOLDOVA", "TAIWAN, PROVINCE OF CHINA": "TAIWAN",
    "HONG KONG SAR": "HONG KONG", "MACEDONIA": "NORTH MACEDONIA", "KYRGYZ REPUBLIC": "KYRGYZSTAN",
    "BRUNEI DARUSSALAM": "BRUNEI", "CONGO, DEMOCRATIC REPUBLIC OF THE": "DEMOCRATIC REPUBLIC OF THE CONGO",
    "DR CONGO": "DEMOCRATIC REPUBLIC OF THE CONGO", "REPUBLIC OF THE CONGO": "CONGO", "GAMBIA, THE": "GAMBIA",
    "THE GAMBIA": "GAMBIA", "BAHAMAS, THE": "BAHAMAS", "THE BAHAMAS": "BAHAMAS", "MICRONESIA (FEDERATED STATES OF)": "MICRONESIA",
    "SLOVAK REPUBLIC": "SLOVAKIA", "REPUBLIC OF IRELAND": "IRELAND", "PHILIPPINES, THE": "PHILIPPINES",
}


def nationality_of(country):
    """Flight departure country -> hotel nationality name."""
    return str(country).upper()


def canonical_name(name):
    """The spelling the tables use (upper case, aliases resolved)."""
    upper = str(name).strip().upper()
    return ALIASES.get(upper, upper)


def region_of(name):
    """Hotel nationality or flight departure country -> region. None only for a name the world table lacks
    (every country should be there: add it, do not guess elsewhere)."""
    return REGION.get(canonical_name(name))


def is_market(name):
    """True for the 45 nationalities the hotel data has (measured rates); False for a country with a region only."""
    return canonical_name(name) in HOTEL_MARKETS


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
