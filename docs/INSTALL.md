<!-- PLAN_1_0 A3: check G2 (the collaborator installs alone from this page) not run. The three files come from the
release that .github/workflows/release.yml drafts when a v* tag is pushed (a draft only, by Rauf's ruling of 26
December 2026; it is published by hand). -->
# Installing Anora

*For the alpha (0.1): Rauf and one collaborator, macOS or Windows, no administrator rights needed. The commands
name version 0.1.0; use the version of the files you were given. Behind a proxy that inspects TLS, read step 2's
note first.*

## 1. Install uv (once)

uv installs Python and Anora's packages into your own user folder.

- macOS, in Terminal: `curl -LsSf https://astral.sh/uv/install.sh | sh`
- Windows, in PowerShell: `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`

Close the window and open a new one, so `uv` is found.

## 2. Install Anora

Put the three files from the release in one folder: `anora-0.1.0-py3-none-any.whl`,
`anora-0.1.0-constraints.txt` and `SHA256SUMS`. In that folder, check that they arrived whole:

- macOS: `shasum -a 256 -c SHA256SUMS` (every line ends in `OK`)
- Windows: `Get-FileHash anora-0.1.0-py3-none-any.whl` and `Get-FileHash anora-0.1.0-constraints.txt`; each hash
  must equal its line in `SHA256SUMS` (letter case aside)

Then install it (one line):

```
uv tool install --python 3.12 "anora[geo,server] @ ./anora-0.1.0-py3-none-any.whl" --constraints anora-0.1.0-constraints.txt
```

The constraints file pins every package to the versions the release was tested with, so two machines compute
with the same numpy and scipy. uv downloads Python 3.12 if the machine has none; it needs to reach PyPI and
GitHub once. About 700 MB are installed.

Behind a proxy that inspects TLS (an institution's own certificate authority), add `--system-certs` to the
same line, so uv trusts the certificates your system trusts. This was not tried behind such a proxy; if it
fails, send the error. Anora's own downloads (OCHA, GADM, an AI you connect) go through the proxy your system is set
to use, its automatic configuration script (a PAC file) included, and check certificates against your system's
certificate store; the manual's "Behind a proxy" (in "Your first study") says which proxy wins.

## 3. Open the sample

```
anora demo ~/anora-sample
anora open --project ~/anora-sample
```

On Windows write `$HOME\anora-sample` for `~/anora-sample`. `anora demo` writes the sample, a made-up country of
4 provinces and 48 districts with four datasets (from three files), without the network, in a few seconds. Every name and number
in it is made up and says so. `anora open` starts Anora on your own computer (nothing is served to the network)
and opens it in your browser at http://127.0.0.1:8750/; Ctrl+C in the window stops it. If another program holds
port 8750, add `--port 8751`.

The sample's survey file has two keys that do not match the map exactly, one misspelt district and one district whose
province is spelt otherwise: Data shows them, and they wait for you to confirm or leave out, as every inexact match
does in Anora.

To start a study of a real country: `anora new ~/my-study --country PAK` (any ISO code), then
`anora frame build --project ~/my-study` and `anora open --project ~/my-study`. These download boundaries, so they
need the network once.

## Stata and R (optional)

Anora writes every test's code in Stata, R and Python, and can run it on this computer to check that the numbers
agree. It finds the programs itself:

- Stata: Stata 16 to 19 in `/Applications/StataNow` or `/Applications/Stata` on macOS, and in
  `C:\Program Files\StataNow19` ... `C:\Program Files\Stata16` on Windows, the newest version first and MP, SE, BE,
  IC within one; else `stata-mp` or `StataMP-64` on the PATH. If yours is elsewhere, set `ANORA_STATA` to the
  program's full path (then only that path is looked at).
- R: `Rscript` on the PATH, else the newest `C:\Program Files\R\R-*\bin\Rscript.exe` on Windows or R's framework on
  macOS. If yours is elsewhere, set `ANORA_RSCRIPT` to Rscript's full path.

When a program is not found, the result says so and where Anora looked, and nothing else changes. Anora's R
code needs the packages sandwich and lmtest. When Anora runs R itself it installs nothing on its own: if R lacks
them, it says which are missing and does not run the code, and it installs them only after you say yes (the install
is a line in the network ledger, in Settings). To install them yourself, run in R:
`install.packages(c("sandwich", "lmtest"))`. (The R script Anora writes for you to run yourself installs them
when they are missing.)

## If something goes wrong

Copy the whole window's text, from the command you typed to the end, and send it with the version
(`uv tool list` shows it). Your settings (your initials, the page's settings such as theme and your CSS, the recent
projects, the network ledger) are kept outside your projects, in `~/Library/Application Support/anora` on macOS and
`%APPDATA%\anora` on Windows. The AI's key is in your system's keychain (in that folder's `ai.json` only where the
system has none).
Anora also keeps a log file of its own, `<settings folder>/logs/anora.log`: `~/Library/Application Support/anora/logs/anora.log`
on macOS and `%APPDATA%\anora\logs\anora.log` on Windows (older ones beside it, `anora.log.1` to `anora.log.4`).
It holds the versions Anora started with and each warning and error, with where in the code it happened, and
never a value of your data; send it too.

### The map says it is drawn in software

The browser is drawing the map without the graphics card (SwiftShader, llvmpipe or Microsoft Basic Render), where
each frame at the hexagons takes seconds. Anora then starts with the hexagons off and draws the units as outlines,
and one line over the map says so. Browse, in Data, lists the units' values as text. To get the graphics card back,
turn on the browser's graphics acceleration (in Chrome and Edge: Settings, System, "Use graphics acceleration when
available") and restart it; its `chrome://gpu` (or `edge://gpu`) page shows what it uses and why. To have the
hexagons anyway, slow as they are, choose "Turn hexagons on" in that line, or Settings, Basemap, Hexagons: Always on.

## Updating and removing

To move to a new release, remove the old one and install the new files as in step 2. Your projects are folders
of files and are not touched.

```
uv tool uninstall anora
```
