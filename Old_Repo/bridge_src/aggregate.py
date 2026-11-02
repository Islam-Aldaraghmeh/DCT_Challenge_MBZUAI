"""
Regions: the level at which results are reported to planners.

The flight -> hotel link is estimated per nationality (where the signal is) but is far more accurate
summed into regions (research: weekly error ~22% per nationality vs ~15% per region, Western Europe 11%),
so the simulator reports by region with nationality as the drill-down. Learning the link directly at
region level was tried and was worse. Departure countries map to the same regions by name.
"""

REGION = {
    **{n: "Gulf" for n in ["SAUDI ARABIA", "KUWAIT", "QATAR", "OMAN", "BAHRAIN"]},
    **{n: "South Asia" for n in ["INDIA", "PAKISTAN"]},
    **{n: "Middle East & Africa" for n in ["EGYPT", "JORDAN", "LEBANON", "MOROCCO", "ISRAEL", "SOUTH AFRICA"]},
    **{n: "Russia & CIS" for n in ["RUSSIAN FEDERATION", "KAZAKHSTAN", "UZBEKISTAN", "AZERBAIJAN", "ARMENIA"]},
    **{n: "East Asia & Pacific" for n in ["CHINA", "JAPAN", "SOUTH KOREA", "PHILIPPINES", "AUSTRALIA"]},
    **{n: "Americas" for n in ["UNITED STATES OF AMERICA", "CANADA", "BRAZIL", "MEXICO"]},
    **{n: "Western Europe" for n in ["UNITED KINGDOM", "IRELAND", "FRANCE", "GERMANY", "NETHERLANDS", "BELGIUM",
                                     "SWITZERLAND", "AUSTRIA", "ITALY", "SPAIN", "DENMARK", "SWEDEN", "NORWAY", "FINLAND"]},
    **{n: "Eastern Europe & Turkey" for n in ["POLAND", "CZECHIA", "ROMANIA", "TURKEY"]},
}


def region_of(name):
    """Hotel nationality or flight departure country -> region (None if unknown)."""
    return REGION.get(str(name).upper())
