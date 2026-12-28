# Install

For the alpha (0.1): macOS or Windows, no administrator rights needed. The commands name version 0.1.0; use the
version of the files you were given.

## 1. Install uv (once)

uv installs Python and Anora's packages into your own user folder.

- macOS, in Terminal: `curl -LsSf https://astral.sh/uv/install.sh | sh`
- Windows, in PowerShell: `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`

Close the window and open a new one, so `uv` is found.

## 2. Install Anora

Put the three files from the release in one folder: `anora-0.1.0-py3-none-any.whl`, `anora-0.1.0-constraints.txt`
and `SHA256SUMS`. In that folder, check that they arrived whole:

- macOS: `shasum -a 256 -c SHA256SUMS` (every line ends in `OK`)
- Windows: `Get-FileHash anora-0.1.0-py3-none-any.whl` and `Get-FileHash anora-0.1.0-constraints.txt`; each hash
  must equal its line in `SHA256SUMS` (letter case aside)

Then install it (one line):

```
uv tool install --python 3.12 "anora[geo,server] @ ./anora-0.1.0-py3-none-any.whl" --constraints anora-0.1.0-constraints.txt
```

The constraints file pins every package to the versions the release was tested with, so two computers compute with
the same numpy and scipy. uv downloads Python 3.12 if the computer has none; it needs to reach PyPI and GitHub once.
About 700 MB are installed. This manual comes inside the same file.

**Behind a proxy that inspects TLS** (an institution's own certificate authority), add `--system-certs` to the same
line, so uv trusts the certificates your system trusts. This was not tried behind such a proxy; if it fails, send the
error (see [Troubleshooting](troubleshooting.md#reporting-a-problem)).

## 3. Check that it runs

```
anora demo ~/anora-sample
anora open --project ~/anora-sample
```

On Windows write `$HOME\anora-sample` for `~/anora-sample`. The first line writes the sample, a made-up country, with
no network; the second opens it in your browser. [Your first study](first-study.md) goes on from here.

## Stata and R (optional)

Anora writes every test's code in Stata, R and Python, and can run it on this computer to check that the numbers
agree. It finds the programs itself:

- Stata: Stata 16 to 19 in `/Applications/StataNow` or `/Applications/Stata` on macOS, and in
  `C:\Program Files\StataNow19` ... `C:\Program Files\Stata16` on Windows, the newest version first and MP, SE, BE,
  IC within one; else `stata-mp` or `StataMP-64` on the PATH. If yours is elsewhere, set `ANORA_STATA` to the
  program's full path (then only that path is looked at).
- R: `Rscript` on the PATH, else the newest `C:\Program Files\R\R-*\bin\Rscript.exe` on Windows or R's framework on
  macOS. If yours is elsewhere, set `ANORA_RSCRIPT` to Rscript's full path.

When a program is not found, the result says so and where Anora looked, and nothing else changes. Anora's R code needs
the packages sandwich and lmtest. When Anora runs R itself it installs nothing on its own: if R lacks them, it says
which are missing and does not run the code, and it installs them only after you say yes (the install is a line in
the [network ledger](network.md)). To install them yourself, run in R: `install.packages(c("sandwich", "lmtest"))`.
The R script Anora writes for you to run yourself installs them when they are missing.

## Updating

Settings, About, **Check for updates** says whether a newer release is out and links to its page; Anora asks nothing
of the internet for it unless you press it or say yes to checking once a day ([Updates](network.md#updates)).
To move to a new release, remove the old one (`uv tool uninstall anora`) and install the new files as in step 2. Your
projects are folders of files and are not touched.
