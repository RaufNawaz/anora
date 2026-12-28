# What leaves this computer

Anora runs on your computer and works with no network once a project's boundaries are fetched. Its server answers this
computer only (127.0.0.1). It asks another computer for something only for the reasons below, and writes each request
in the network ledger, which you can read in Settings.

## When Anora uses the network

| What | Host | When |
|---|---|---|
| Boundaries from OCHA | data.humdata.org (HDX) and the file's own address | New study or `anora new` with OCHA, and `anora frame build` when the file is not yet on this computer |
| Boundaries from GADM | geodata.ucdavis.edu | the same, with GADM |
| Your proxy's configuration script | the address your system names | before such a download, when your system uses one ([behind a proxy](first-study.md#behind-a-proxy)) |
| The basemap's tiles | tiles.openfreemap.org | only if you choose OpenFreeMap in Settings, Basemap |
| An AI | the provider you connect (api.anthropic.com, api.openai.com, or the address you give) | only once you connect one with your own key, and only what you grant |
| R packages | R's own package repository (cloud.r-project.org unless your R names another) | only after you say yes to installing sandwich and lmtest |
| Stata and R | whatever they reach on their own | when Anora reruns a test in them |
| Checking for a newer Anora | api.github.com | only when you press **Check for updates** in Settings, About, or, if you said yes to checking by itself, at most once a day when Anora opens |

The sample, a project built from local files, the map's own basemap (Natural Earth's land, lakes and ice come with
Anora) and this manual need no network.

## The network ledger: Settings, Network

Open **Settings** at the foot of the rail; its **Network: what left this machine** group shows:

- what the page may reach besides Anora: the OpenFreeMap basemap, "permitted, by your choice in Basemap" or "not
  permitted", with why it matters ("Tile requests show the area on screen to the tile host");
- that Stata and R may use the network when Anora reruns a test in them, and which of them were found here. Anora
  cannot see their requests, so each rerun is listed as one that may;
- that Anora installs an R package only after you say yes, and lists the install;
- every request Anora made or permitted, newest first, the last 50 (**Show all** for the rest): the time (UTC), what
  it was, the host, the size, and what caused it. **Read it again** reads the ledger anew.

| What | Means |
|---|---|
| Request | a request Anora's own program made: a download, the AI |
| Page | requests the page made to a host you permitted (the basemap's tiles), counted by the page |
| Blocked | a request the page tried and its security policy refused |
| Permission | a host permitted or withdrawn, and by what |
| May use the network | a program Anora started that may use the network on its own (a rerun in Stata or R) |
| R install | R packages installed after you said yes |

The ledger records the host only: never the rest of the address, and nothing of a project (no path, file, dataset,
variable or prompt). It is kept on this computer in `logs/ledger.jsonl` in Anora's settings folder (Settings shows the
full path), outside every project, so it is never committed, packaged or exported with one.

| System | Anora's settings folder |
|---|---|
| macOS | `~/Library/Application Support/anora/` |
| Windows | `%APPDATA%\anora\` |
| Linux | `~/.config/anora/` |

## What the page may load

Every page Anora serves, this manual included, carries a security policy that lets it load from Anora's own server
only. A host is added to it only when you opt in (the OpenFreeMap basemap, which reloads the page once so the policy
lets it through), and a request the policy refuses is a Blocked line in the ledger. Your own CSS can still name
another site (a `url(` or an `@import`); Settings warns when it does, since that site would learn each time Anora is
opened.

## Updates

Anora never checks for a newer version unasked. **Check for updates** in Settings, About asks api.github.com for the
latest release's version number when you press it, and says the answer there: whether a newer version is out, when it
was published, and a link to its release page. The request carries no query and no detail of you, this computer or a
project (its User-Agent is `anora-update-check`), and each check is a Request line in the network ledger with the
answer.

A day or more after you first open Anora, one line at the top of the map asks once whether Anora may check by
itself, once a day: it is off until you say yes. After either answer it is never shown again; Settings, About,
**Check by itself** changes it, and each change is a Permission line in the ledger. When it is on, Anora checks at most
once a day when it opens, and shows a small note only when a newer version is out.

Anora downloads and installs nothing: to update, follow the release page and [Install, Updating](install.md#updating).
The desktop app shows the same link and says to install the new release's desktop app from it; it does not update
itself (that needs signed builds, which are not decided).
Your choice is kept in `updates.json` in Anora's settings folder. To turn every check off on a computer, for example
one that must not reach the internet, set the environment variable `ANORA_UPDATE_FEED` to `off` before starting Anora.

## The AI

The AI is optional and off until you connect one. Its key is kept in your system's keychain (the macOS Keychain or
Windows Credential Manager), or in your settings folder (`ai.json`) where the system has none; never in a project,
and it is never shown again. The AI section says which holds it. Nothing is sent to it without your grant for that kind of access, and each request
it makes is a ledger line without the prompt or the key.
