# Anora's manual

Anora is a research workbench that runs on your own computer. It brings up a country's boundaries, joins your
datasets to them, lets you look at them on a map and test what you expect to find, and writes the Stata, R and Python
code that reproduces every number. Your projects are folders of files that you keep.

This manual is for the person using Anora. It is served by Anora itself, from this computer, and works with no
network: the search box at the top searches it here.

*This is the manual for the alpha, Anora 0.1. Where a step says what a screen shows, it was read from the app at that
version; a later version may word it differently.*

## In this manual

| Page | What it says |
|---|---|
| [Install](install.md) | uv, the three files of a release, the install line, Stata and R |
| [Your first study](first-study.md) | the start screen, the sample with no network, a real country with the network, behind a proxy |
| [The six sections](sections.md) | Data, Explore, Plan, Test, Code and Paper on the rail, then AI and Settings |
| [Licences and GADM](licences.md) | whose boundaries you use, and what may be passed on |
| [What leaves this computer](network.md) | the network ledger in Settings, the basemap, the AI, Stata and R |
| [Backups](backups.md) | what git holds and what it does not, and how data reach a co-author |
| [Uninstall](uninstall.md) | removing Anora, and what stays on the computer |
| [Troubleshooting](troubleshooting.md) | a port in use, a map drawn in software, a broken log, a problem report |

## The commands, in short

Anora is started from a terminal (Terminal on macOS, PowerShell on Windows). `anora --help` lists every command.

| Command | What it does |
|---|---|
| `anora start` | the start screen in your browser: recent projects, the sample, New study, open a folder, verify a package |
| `anora demo FOLDER` | writes the sample, a made-up country, into a new folder, with no network |
| `anora new FOLDER --country ISO3` | a new project: fetches the country's boundaries |
| `anora frame build --project FOLDER` | builds the frame (the units at every level and the hexagons) and runs its checks |
| `anora open --project FOLDER` | opens one project in your browser |

Both `anora start` and `anora open` serve Anora on this computer only (at `http://127.0.0.1:8750/` unless that port is
taken); nothing is served to the network. Ctrl+C in the terminal window stops it.

Each opens your browser with a one-time link, the address with `?once=` and a code after it, and prints that link in
the terminal (with `--no-browser` it only prints it). The link works once, within two minutes: it gives that browser a
key (a cookie) for this run of Anora, and then shows the page at its plain address. Only a page in a browser holding the
key can change the project; anywhere else, another browser or another user of the computer, the page can only read.
For a new link, press Enter in the terminal where Anora runs. On a computer others use, the link is briefly visible to
them in the list of running programs; one who opened it first would take the key, and your browser would then say the
link was used: stop Anora and start it again.
