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
