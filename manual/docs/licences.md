# Licences and GADM

Every boundary file and dataset in a project has a licence, as its publisher states it. Anora records it in the
project's `sources.tsv`, beside the file's address and SHA-256, and acts on it when anything leaves the project.

## The boundary sources

| Source | Licence | What Anora passes on |
|---|---|---|
| OCHA COD-AB (from HDX) | as the HDX record states it, per country | the unit tables and geometry, when the licence allows redistribution (a Creative Commons or Open Data Commons licence); otherwise as for GADM |
| GADM | "The data are freely available for academic use and other non-commercial use. Redistribution or commercial use is not allowed without prior permission." (quoted from GADM's licence page, read 26 November 2026) | nothing of the boundaries: ids only |
| local files | what you give it (`anora new --licence`, `--publisher`) | as that licence allows |

`anora new` prints whether the project's boundaries are redistributable, and `anora.toml` records it.

## GADM: fetched on this computer, never shared

A GADM project downloads GADM's file to this computer, into the project's `build/sources/`, which is in the project's
`.gitignore`. Anora never passes GADM's files on:

- **Replication packages** (`anora export`, Paper's export) carry the unit ids and their parents' ids, not names,
  areas or geometry. The package's README says how to fetch the file and gives its SHA-256, so a referee rebuilds it
  on their own computer.
- **Data bundles** (`anora bundle`) never hold a boundary file, a GADM file least of all: each co-author fetches the
  boundaries with `anora frame build`.
- **Course packs** (`anora course pack`) of a GADM project leave out `build/`, the frame and its boundary files with
  it: each student copies the datasets in and runs `anora rebuild`, which fetches the boundaries again.
- Keep `build/` out of git, as the project's `.gitignore` already does.

Using GADM for commercial work, or passing its files on, needs GADM's own permission; Anora does not decide that for
you.

## Your datasets

Anora never copies a dataset's raw file into a replication package, whatever its licence: the package holds the values
matched to units and the README gives the raw file's SHA-256. `anora bundle` prints each file's licence as
`sources.tsv` records it, and says so when none is recorded. Restricted data travel only under your own data
agreement.

## The software inside Anora

Anora is built with other people's software: Python packages, the map's JavaScript packages, the desktop app's
interpreter and its Rust crates, the basemap and the manual's theme. Settings, About, **Show the third-party notices**
shows the list this copy carries, each part with its licence and the licence text it asks for, and **Save the SBOM**
saves the same list as a software bill of materials (`sbom.cdx.json`, CycloneDX). The Python package and every desktop
installer carry the two files: the desktop app beside its `sidecar` folder, the package inside its own folder.

## The sample

The sample's files are made up for the sample and carry CC0-1.0.
