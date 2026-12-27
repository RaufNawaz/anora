# The launcher, start screen and New study (PLAN_1_0 0.2, decision 1)

Rauf, 26 December 2026: the launcher, start screen and New study start in 0.2 (decision 1); the `/p/<id>/` base
path comes once the launcher exists (decision 12). The launcher came first, each project on a server of its own; the
base path followed it (PLAN_1_0 0.2's second half): one launcher process, the project mounted under `/p/<id>/`.

## What it is

`anora start [--port N] [--no-browser]` serves the start screen at `/` on a port of its own (8750, or the next free
one, through `anora.server.port.bind_port`), with no project. The page is the built front end's `index.html` marked
`<meta name="anora-start">`; `web/src/main.tsx` draws `web/src/Start.tsx` for it and `App` otherwise.

- Recent projects: `recent.json` in the settings folder beside `user.json` (`anora.userconf`: `recent`,
  `add_recent`, `forget_recent`; at most 12, the latest first), never inside a project. Each card says only what
  the folder says: its name (the study area's label, else the country's), country, source, whether its frame is
  built, how many tests its log holds, and its outline from `build/frame/display/level_0.geojson`. A folder that is
  gone is "Not found", with "Remove from the list".
- Open a folder: a typed path (a page has no native folder dialog); a folder with no `anora.toml` is refused in one
  sentence; a project with no frame offers "Build the frame", a job.
- Open the sample: `anora demo` (`anora.sample.build`, offline) into a new or empty folder the person names, as a job.
- New study: country (ISO code), source (the providers of `anora.frame.providers`: OCHA COD-AB, GADM, or the
  person's own files with a file, id, name and parent column and level name per level, the columns read from the
  file), an H3 resolution (blank: the default for the area), and a new or empty folder. Then a job: the boundaries
  fetched into the folder (`anora.project.fetch_boundaries`), the project written (`anora.project.create`), the frame
  built and checked (`anora.cli.build_project`).

## Jobs, progress and Cancel

The jobs use `anora.analysis.jobs.Jobs` with `handle=True`: the job gets a `Handle`, whose `progress(step, text,
done, total)` the page polls (`GET /api/start/jobs/{id}`) and whose `check()` raises `Cancelled` once
`POST /api/start/jobs/{id}/cancel` was called. A download reports each chunk through `anora.fetch.on_chunk` (bytes of
Content-Length, "41.2 of 52.0 MB"), so a cancelled fetch stops mid-file and its `.part` file is removed; the frame
build stops between its steps (reading the boundaries, building the frame, writing it, the map's geometry, each of
the seven checks): a step already running (building India's frame) finishes first. A New study or sample cancelled
or failed leaves no folder, or the empty folder it was given, and checks the folder is still empty when it starts, so
it never undoes another job's study; a frame build cancelled or failed removes the frame folder it made, so a frame
whose checks never ran is not read as built. A frame build is refused for a project a newer Anora saved (PLAN_1_0
A15), as `anora frame build` refuses it. Stopping the launcher cancels its jobs. An error is one sentence (a
`FetchError`'s first line).

## Opening a project: mounted under `/p/<id>/`

The launcher mounts the chosen project's app, `create_app(folder)` (what `anora open` serves), under `/p/<id>/` in its
own process (`ProjectMount` in `src/anora/server/launcher.py`, the `opener` of `create_launcher`), and the page goes
to `/p/<id>/` on the launcher's own origin. One project at a time, as the vision's launcher "mounts one project app at
a time" (a frame in memory can be large): opening another unmounts the first and ends its lifespan, which stops its
job queues as the end of `anora open` does; the launcher's end does the same. Opening the project that is open keeps
it (its frame is not read again). The start screen, its `/api/start` routes (at the launcher's root), the jobs and
recent.json are unchanged.

- `<id>`: the first 12 hexadecimal digits of the SHA-256 of the folder's resolved path, `os.path.normcase`'d (one
  folder on Windows has one id whatever its letters' case), as UTF-8 (`launcher.project_id`). The same folder has the
  same address whenever the launcher runs; another folder another. It says nothing of the folder but that hash.
- The mounted app sees itself at the root, exactly as under `anora open`: the launcher takes `/p/<id>` off the path
  (`root_path` empty), so no route module changes, and the project's own middleware applies to every answer under
  the mount: the HostGuard, the WriteGuard (a change needs the launch's cookie, `X-Anora: 1` and the launcher's own
  Origin, which is the page's: "The one-time link and its cookie" below; the launcher makes one session as it starts and
  every project it mounts takes it, one per process, since the start screen and the projects share one origin), the
  Content-Security-Policy (`server/ledger_routes.py`, the served index.html's inline script by its hash),
  the cache rules and the log of failing routes. `web/src/ledger.ts` works there unchanged: its calls go through
  `apiUrl`.
- `/p/<id>` goes to `/p/<id>/` (307, the query kept). `/p/<id>/...` when that project is not the one open (another
  project open, none, or the launcher restarted) answers 404: under `api/` JSON whose detail is "This project is not
  open here; the start screen opens one project at a time, so open it there again.", otherwise a page saying the
  project is not open with a link to the start screen. Never another project's data: a page left open on a project
  that was unmounted gets 404 from its own address, where a project server of its own let it talk to whatever served
  that port next.
- The front end: every address of the API goes through `apiUrl(path)` in `web/src/api.ts`, which resolves `/api/...`
  against the page's base (`new URL("./", document.baseURI)`): `/` under `anora open` and on the start screen,
  `/p/<id>/` here. `npm run check:api` (`web/scripts/api.check.ts`, in CI's web job) fails on any string or template
  holding `/api/` that is not `apiUrl`'s argument. Vite builds with `base: "./"`, so the scripts, styles, fonts and
  `web/public` files (the bundled basemap) load under a prefix; the basemap's files were already read against
  `document.baseURI`.
- The address (docs/SPEC_NAVIGATION.md, section 8): `web/src/hash.ts` writes only the query and the hash and keeps the
  path, so `?safe`, `#level=...`, the section, the selected unit and the camera survive a reload under `/p/<id>/`.
  Settings, the reader's choices in the browser, are kept per origin: under the launcher every project shares the
  launcher port's, where `anora open` kept one set per port.

Rauf, 26 December 2026: confirmed as written. The redirect of a pre-launcher address "to the one project it names" (decision 12's ruling):
an address made by `anora open` (`http://127.0.0.1:<port>/#level=...`) names no project, only a port and a view, and
the port of a project server was the first free one, so no rule can tell which project it meant. So: (1) `anora open`
is unchanged and still serves one project at the root of its port, so its addresses open the same view while it
serves that port; (2) where the launcher holds that port, `/` is the start screen, and an address there that carries
a view (a query other than `?safe`, or a hash) makes the start screen say "This address held a view of a project; the
project you open here opens at that view.", and opening a project appends that query and hash to its `/p/<id>/`
(`web/src/Start.tsx`). Nothing is guessed: the person picks the project. A redirect by the launcher itself to "the last
project opened" was rejected: it could show one project's view on another without saying so.

## The one-time link and its cookie (Rauf, 27 December 2026)

PLAN_1_0 0.4 LAUNCH-TOKEN put a per-launch token into the served index.html, so any program on the computer, another
OS user's on a shared lab or course machine included, got it with one GET of the page and could change the open
project (the shipping audit's "per-launch secret"). Rauf ruled: the browser is opened with a one-time link, the page
swaps it for a cookie only that browser holds, and a page loaded without the cookie can only read.

- At each start (`anora open`'s `serve`, `anora start`'s `serve_launcher`) the server makes a `Session`
  (`src/anora/server/token.py`): a secret (32 random bytes) and one-time codes (16 random bytes each). The address it
  opens in the browser, and the line it prints (with `--no-browser` too), is a one-time link: the page's address with
  `?once=<code>` (`http://127.0.0.1:8750/?once=...`).
- The write guard answers a GET or HEAD carrying `once` before anything else (`token.link_answer`): a good code sets
  the cookie and sends the browser on with 303 to the same path without the code, the rest of the query kept
  (`?safe&once=...` goes to `?safe`). The hash never reaches the server; a browser keeps it across a redirect whose
  Location has none (RFC 9110, 10.2.2), so `.../?once=...#level=2` lands on `.../#level=2` (checked in Chromium). The
  answer is `Cache-Control: no-store` and `Referrer-Policy: no-referrer`.
- The cookie: `anora_<port>=<secret>`, `HttpOnly`, `SameSite=Strict`, `Path=/` (so it covers `/p/<id>/` under the
  launcher), no `Secure` (the address is `http://127.0.0.1`), `Max-Age` 30 days (the secret is worth nothing once that
  launch stops, so reopening the browser while Anora runs keeps a working page). Named for the port because browsers
  keep cookies per host, not per port: two Anoras on 127.0.0.1 would otherwise overwrite each other's.
- A code is good once, for two minutes (`LINK_SECONDS`). A second browser, a used code or a late one gets a page (403)
  saying the link was used and how to get a new one; a browser that already holds the cookie is sent on instead.
- A change (any request but GET and HEAD) needs, besides the server's own Origin when one is sent: the cookie of this
  launch, compared in constant time; refused with 403 and one sentence: "refused: this page can only read, since this
  browser holds no key for this Anora; open the one-time link printed by `anora open` or `anora start` in its terminal
  (Enter there prints a new one)"; and the header `X-Anora: 1`, which is no secret. X-Anora is kept because the cookie
  alone does not show that a request came from Anora's own page: a browser attaches it to requests from every page of
  the same site, and a page on another port of 127.0.0.1 is the same site (ports do not count); a custom header cannot
  be sent by a form, nor by another origin's script without a CORS preflight, which the server never grants. The
  Origin check covers the same ground wherever a browser sends Origin.
- The served page carries no secret (no `<meta name="anora-token">`); `web/src/api.ts`'s `WRITE_TOKEN` is the constant
  "1" and the cookie goes with each same-origin request by itself.
- Call (Rauf asked for the smallest way to get a new link): pressing Enter in the terminal where Anora runs prints a
  new one-time link (`token.offer_new_links`, only when the server's input is a terminal, and only while Anora is its
  foreground job: `anora open &`, or Ctrl+Z then `bg`, would otherwise be stopped by the terminal); a person at that
  terminal is
  the person who started Anora, so no route, file or command hands a link to anyone else. Stopping Anora and running
  `anora open` (or `anora start`) again also gives one. An `anora link` command was not added: it would need the
  running server to trust another process, through a file or a route, which is the problem this replaces.
- `npm run dev` (`web/vite.config.ts`): the dev server forwards the one-time link as it forwards `/api`, so the link
  the server printed, with Vite's port in place of 8750, sets the cookie and lands on Vite's page; a change from Vite's
  own page is sent on with the server's Origin.
- The checks (`web/scripts/token.cjs`): a check gets its session as a person does, from the link the server printed,
  and from nothing else. `tools/ci/browser_checks.sh` opens that link once (`node web/scripts/token.cjs <link>` prints
  the cookie) and gives the cookie to `fixture.cjs` and the check as `VERIFY_SESSION`; every browser context a check
  makes holds it (`launch.cjs`, `token.browser`); a check that starts a server itself reads its printed link
  (`token.link`; `verify_settings_file.cjs` opens the launcher's in a browser, and a second browser on it); a check run
  by hand is given the printed link as `VERIFY_LINK`, which it opens once.
  A file written by the server for the checks was not chosen: a file only for tests is a second way
  in that real installs would carry. The unit tests' servers take every request as holding the cookie
  (`tests/conftest.py`); `tests/unit/test_launch_token.py` puts the real check back.
- What it does not keep out, plainly: the one-time link is briefly on the command line of the browser the server
  starts, where other users of the computer can read it (`ps`); one who reads it and opens it before the browser does
  takes the session, and the person then sees "This one-time link was used" (the code is single-use), which shows that
  something is wrong. With `--no-browser` the link is only printed, in the person's terminal. And a program listening
  on another port of 127.0.0.1 that the person's browser visits is sent the cookie, since browsers do not keep cookies
  apart by port.

## Left

- An address under `/p/<id>/` after the launcher restarted
  says the project is not open, where it could offer to open the recent project whose id it is (a GET that mounts a
  project was not added: any page could make the launcher swap projects).
- `NOT_BUILT_PAGE` (`server/app.py`) links to `/api/project` at the root, which under the mount is the launcher's; it
  is shown only when the front end is not built.
- "Verify a package" and "Check for updates" on the start screen; first-run questions (theme, updates).
- New study's steps 2 and 3 as the vision draws them (choosing level-0 parts and their label; the hexagon count
  and draw cost shown before choosing): today the study area is every level-0 row, and H3 is typed or left blank.
- Own files first when offline (the page does not yet know it is offline).
- The OCHA and GADM paths of New study were checked here only with the HTTP seam replaced (`tests/unit/
  test_launcher.py`): this sandbox reaches neither host.
