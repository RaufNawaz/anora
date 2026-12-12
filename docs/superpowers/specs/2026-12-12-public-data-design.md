# Public data and more countries (items #6 and #8), first slice

**Intent.** A researcher should be able to link a public sub-national table to the project's units
without first saving it by hand, and see which public tables are known to link to this project's
units at all. And a country other than Pakistan or India should build with no code change.

**Import from a URL.** `anora data add https://.../file.csv --level N --key COL [--by code]
[--publisher P] [--licence L]` downloads with `anora.fetch.download` (the boundary providers' helper:
streamed to a part file, SHA-256 sidecar, reused when cached, a hand-placed file accepted) into
`build/sources/uploads/web/<sha1 of the URL, 16 hex>/<file name>`, and writes
`build/sources/uploads/<sha256>.source.json` with the URL, publisher and licence (the catalog's, when
the URL is in it and none is given). From there it is an ordinary local import of any kind.
`register_source` looks the JSON up by the bytes' SHA-256, so the dataset's sources.tsv row carries
url, publisher, licence and licence_url like a boundary row, and keeps them when the same bytes are
added again. A cached URL is not fetched again: delete its folder under uploads/web for a newer copy.
The Add data form gets a web-address field (POST /api/datasets/fetch: the same preview as an upload).

**The catalog.** `src/anora/catalog/datasets.toml`, one `[[dataset]]` per table: id, title,
publisher, licence, licence_url, redistributable, url, page, countries (ISO3), provider (whose codes
the key holds), level, key, by (code or name), example (one key value in the file), description and
verified (date, frame, match count). `anora.catalog.for_project` keeps the entries for the project's
country and provider whose `example` is a unit of its built frame at that level; `anora data catalog`
lists them with the command that adds each, and the Add data form lists them as "Public datasets"
with an Add button that downloads the file and matches it with the entry's level, key and match.
An entry goes in only after it was fetched on its date and imported into a pak-ocha copy: every key
matched, one row per unit, and the codes checked against totals or names, because a code can match
and name another place. Tried and left out: COD-PS 2017 (pre-2022 province codes: its PK2 is Khyber
Pakhtunkhwa, the frame's PK2 Balochistan), OPHI MPI (national and FATA rows have no code: the keys
check FAILs), World Bank SPID (one global sheet, every year, GAUL codes, merged regions such as
"Punjab & Islamabad"), WFP rainfall and NDVI and HDX HAPI population (one row per date or per sex
and age), US Census tables (two header rows, every level in one sheet). DHS modelled admin-2
surfaces were not tried in this slice.

**More countries.** Country choice is CLI only: `anora new FOLDER --country ISO3 [--provider ...]`,
then `anora frame build`. BGD, NPL and AFG build from OCHA COD-AB. The NPL record names no level
("- Admin 2: 77"), and the notes pattern took the next line's text as the level name: fixed, the
levels are "admin 1" to "admin 3". OCHA's 8 December 2026 COD-AB release recodes units
(NPL.001.001, BGD.001.001, AFG.001.001, PAK.001.001; the old P-code kept in adm*_srcid for BGD, NPL
and AFG, not for PAK) and restructures PAK (divisions added: 5 levels, Jammu and Kashmir a second
level-0 row). Tables keyed on older P-codes, the HeiGIT ones included, match none of those units;
`example` hides such entries. fieldmaps.io republishes OCHA boundaries weekly with standard field
names; an option for later, not a provider switch.

**Left out.** Rasters, points and long tables in the catalog; entries for countries other than
Pakistan's 2026-08-14 frame; matching a code against the old P-code (adm*_srcid); refreshing a
cached URL from the page; a country picker in the web app; GADM-keyed entries. From review: the
source JSON is keyed by the bytes' hash, so two URLs serving the same bytes share one record (the
last URL fetched wins); and the HeiGIT tables are CC BY-SA, whose share-alike term reaches a
derived layer that is passed on, which the page does not yet say.

**Limits.** A URL download is capped at 2 GiB and 30 minutes from the CLI, and at the server's
request-body cap (200 MB) and 15 minutes from the page, refused up front when Content-Length says
so; it runs outside the server's write lock. A file name Windows cannot use is refused before any
request.
