# External data (not part of the challenge files)

## passenger_mix_un2024.csv
- What: for each of the 33 departure countries in the flight data, the share of its residents by nationality,
  for the 45 nationalities in the hotel data. `mix[country, nationality]` = residents of `country` born in
  `nationality` ÷ population of `country`; the diagonal = residents not born abroad ÷ population.
  Rows sum to less than 1 (the remainder is nationalities the hotel data does not track).
- Used for: the "other nationalities" assumption (who else is on a country's flights), overridable per country.
- Source: UN DESA Population Division, International Migrant Stock 2024 (bilateral stock by destination and
  origin; total population 2024). Licence CC BY 3.0 IGO. Name matching: "South Korea" = "Republic of Korea",
  "Turkey" = "Türkiye"; everything else matches by name.
- Derived on 2026-10-30 from the UN xlsx (kept in the reference repo: Archive/research/external/un_ims_2024/).

## country_attributes.csv
- What: one row per country (83 countries, including the 33 in the flight data), keyed by
  "Departure Country Name", with four scaled descriptors:
  `S_population_log_scaled_country` (log population), `E_gdp_ppp_log_scaled_country` (log GDP per person, PPP),
  `U_urban_share_scaled_country` (urban share of the population), `G_distance_log_scaled_country`
  (log distance to Abu Dhabi). Scaled so 0 is a typical country; the scale does not matter to tree models.
- Used for: describing a country with numbers, so a country the flight model has never seen can still be placed
  next to similar known ones (cold start).
- Source: gathered by the team from public sources (population, GDP PPP, urban share); copied on 2026-11-02 from
  the reference repo's attributes/ folder (dated 2026-10-12).

## city_attributes.csv
- What: one row per (country, city), 205 rows, same four descriptors with the suffix `_city`.
- Caveat: every city currently carries its COUNTRY's values exactly (checked: 0 of 205 differ), so this file
  adds no information beyond country_attributes.csv. 19 cities in the flight data are missing from it
  (0.03% of P2P). Real city values (city population, distance from the city) would be needed for it to help
  with new cities.
- Source: as country_attributes.csv.

## city_profiles.csv
- What: one row per departure city in the flight data (124), keyed by (country, city) in the flight data's
  spelling. Columns: place (the place matched), geonames_id, wikidata_id, latitude, longitude,
  coordinates_from, distance_to_abu_dhabi_km (WGS84 ellipsoid, Vincenty; Abu Dhabi = GeoNames 292968),
  is_capital (GeoNames feature code PPLC), population, population_year, note.
- Coordinates: 105 cities from the team's GeoNames matching (City_Provenance.csv, cities500, Oct 2026;
  distances agree with it to 0.05 km); the other 19 from Wikidata (P625). Airfields are mapped to the city they
  serve (Finkenwerder -> Hamburg, Chkalovsky -> Moscow, Sabiha Gokcen -> Istanbul); see `note`.
- Population: Wikidata P1082 (the preferred value, else the latest), retrieved 2026-11-02 through the Wikidata
  API. CAUTION - the definitions are not consistent: some entries are the city proper (Brussels 0.2M, Paris
  2.1M, Atlanta 0.5M, Manila 1.9M), others a metropolitan area, municipality or province (Beijing 21.9M,
  Delhi 26.5M, Istanbul 15.7M, Kuwait City 3.0M), Bahrain and Goa are the whole country / state, and the year
  ranges from 1989 (Gabala) to 2025. Differences of up to 10x come from the definition, not from the city, so
  the population column is not yet fit to be a model feature. Distance and capital are reliable.
  El Dabaa (Dabah) has no population on Wikidata.
- Licence: Wikidata CC0; GeoNames CC BY 4.0.
