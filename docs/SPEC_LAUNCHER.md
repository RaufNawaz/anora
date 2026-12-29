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
  built, how many tests its log holds, and its outline from `build/frame/display/level_0.geojson`; whether it is a
  student's project (its `course_sheet.toml`) or holds a course or a lab (its `course/course.toml`), with the course's
  title (`anora.course.kind`); and the folder's own name before the path, which may be cut (copies of the sample
  share its name). A folder that is gone is "Not found", with "Remove from the list".
- Open a folder: a typed path (a page has no native folder dialog); a folder with no `anora.toml` is refused in one
  sentence; a project with no frame offers "Build the frame", a job.
- Open the sample: `anora demo` (`anora.sample.build`, offline) into a new or empty folder the person names, as a job.
- New study, four steps on one page as the vision draws them, each done step one line with Change (step 1 once the
  boundaries are read; steps 2 and 3 on their Done, step 2 as "3 of 4 ticked · label: ...", step 3 as the resolution,
  its hexagons and its mean cell):
  1. Where: country (ISO code), source (the providers of `anora.frame.providers`: OCHA COD-AB, GADM, or the person's
     own files with a file, id, name and parent column and level name per level, the columns read from the file).
     "Read the boundaries" is a job (`POST /api/start/parts`, `src/anora/server/study_steps.py`): fetched into a
     folder of the launcher's own (or `$ANORA_CACHE_DIR`), never the study's, and read; only the latest read is held,
     and let go (its folder removed) by a newer read, the build, or the launcher's end.
  2. Parts: every level-0 row of the boundaries read, with its id, the units under it and its area, each ticked
     (nothing is dropped by default), and the study's label (blank: the country's name; recorded as the person's in
     anora.toml's `[study_area]`). Local files with no country name typed give level 0's own name when it is one
     row, else the code typed in step 1, never one row's name for a level 0 of several (provinces).
  3. Hexagons: for each resolution offered (3 to 7, the default's range, then each finer one expected under the cell
     cap), the hexagons over the parts ticked, counted exactly as the frame builder makes them (the H3 cells whose
     centre lies in their union) up to 250,000 expected, above that the expected count marked "about"; the mean cell;
     and the map's data, an estimate stated as one (what `GET /api/grid` sends per hexagon: its id, its unit at each
     level, a flag); the draw time is not measured. Counted again (`POST /api/start/hexagons`) when a part is
     ticked or unticked. "None chosen" leaves the resolution to the default for the parts, as a blank did; a resolution
     chosen that the parts now ticked no longer offer goes back to "None chosen", and Build waits while the one chosen
     is not shown.
  4. Build: a new or empty folder; then a job: the files read copied into the folder's build/sources/
     (`anora.project.copy_sources`), the project written with the parts ticked and the label (`anora.project.create`'s
     `level0`, `study_area_label`), the frame built and checked (`anora.cli.build_project`).
  `POST /api/start/new` with the whole form and no `study` still builds in one job, every part kept.
- Verify a package: a replication package's folder or .zip, typed, checked as a job (`POST /api/start/verify`,
  `src/anora/server/package_check.py`) by Anora's own copy of the stdlib `verify_package.py` every package carries
  (`anora.export.verify_package`: the manifest, the log's hash chain, each logged test's Python script rerun where
  pandas is; the rule `anora verify` applies too), never the package's own, so a changed script in it fails its
  manifest like any file. The chain row is Anora's own check of `results/log.jsonl` (`anora.analysis.verify_log`),
  for a folder and a .zip alike, and the package's `results/verify_log.py` is never run (the script would run it
  when the package's own manifest lists it as unchanged, and anyone can write that manifest again). With no anchor, an intact chain shows only that the log's lines
  agree with one another, as the row says. Each check's PASS, FAIL or SKIP and its reason, as the script prints them
  (the chain's as Anora's checker words it), then the lines it prints after them, the verdict line counting the
  chain row shown. Nothing is opened or written: no project is mounted, the recent list is not touched; a .zip is
  unpacked, and the script's own temporary folders made, in one temporary folder of the job's, removed afterwards,
  a cancel included; Cancel kills the script and the reruns it started.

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
A15), as `anora frame build` refuses it. Stopping the launcher stops its jobs (below): one with a checkpoint keeps
it, the others undo what they wrote, as a cancel does. An error is one sentence (a `FetchError`'s first line).

## Checkpoints and Resume (PLAN_1_0 RESUME; Rauf, 27 December 2026)

What can stop each long job is mapped in docs/findings/resume_2026-12.md. The code is `src/anora/resume.py` (the
checkpoint and the Calls' numbers), `anora.analysis.jobs.Jobs` (waiting, Stop, Resume), `anora.fetch.download`
(partial files) and `src/anora/server/resume_routes.py` (a project's tests and runs). The Calls:

- **A limit** stops a job without anything being wrong with it: an HTTP 429 or 408 (from a download host or the AI's
  provider), the network dropping (no answer after the download's two immediate retries, `fetch.MAX_RETRIES`, or a
  file broken off mid-way), or the server stopping under it. Everything else is a failure and is never resumed: a
  refusal (any other 4xx, or a proxy that refuses the host), a 5xx, a hash that does not match the pinned SHA-256 or
  the file's `.sha256`, a failed check.
- **Auto resume** only where the limit says when it ends: a 429 or 408 with `Retry-After` (seconds or an HTTP date)
  waits that long; a 408 without it and a dropped network wait `resume.NETWORK_WAIT_S` = 30 s; a 429 without
  `Retry-After` and a wait over `resume.MAX_WAIT_S` = 600 s are not waited out. At most `resume.AUTO_TRIES` = 3
  automatic resumes a job (counted again from each Resume); then, or when the limit does not say, the job is stopped
  with Resume. While it waits, the job's state is `waiting` with `wait` (seconds left) and `limit` (`why`, `status`,
  `of`: the tries), shown as "trying again in N s (try 1 of 3)" with Stop. Jobs that wait out limits: the start
  screen's step 1 (`new-study-parts`), frame build, and New study's build (a whole-form POST that fetches), and a turn
  of the AI (`anora.ai.loop`; its countdown and Stop in the AI panel, Resume asking the same turn again from the
  conversation in memory, which is never written to the project). A test, a run in Stata, R or Python, the sample and
  Verify a package meet no rate limit or network and do not wait.
- **Checkpoints**: one folder per job, `checkpoint.json` in it (`{v, id, kind, args, steps, splittable, state, why,
  error, created, updated}`). The start screen's jobs keep theirs in the settings folder's `jobs/<job id>/`
  (`anora.ai.settings.folder()`), since they may have no project yet; a project's tests and runs in the project's
  `build/jobs/<job id>/` (gitignored with `build/`). A job's folder is removed once it is done, cancelled or failed;
  one stopped by a limit, by Stop or by the server stopping (or killed) stays until it is resumed to its end or
  discarded. Anora never removes one by itself, however old.
- **Splittable jobs** skip their finished steps when resumed. Step 1's read: each file fetched is a step, kept with
  its `.sha256` in the checkpoint's `files/` and reused; a file broken off is kept as `<file>.part`, with
  `<file>.part.json` naming the server's version of it (a strong ETag, else Last-Modified), and continued with `Range`
  and `If-Range` where the server answers 206 (a 200, the file changed, starts again from byte 0; a server naming no
  version keeps no part); the whole file is hashed at the end against the pinned SHA-256 when there is one, and a
  wrong hash keeps nothing. Reading the parts and counting the hexagons is quick and done again. A frame build: its
  downloads, as step 1's (into the project's `build/sources/`), then the frame built again from its start, never
  half written. A resumed job's output is byte for byte an uninterrupted one's (`tests/unit/test_resume_launcher.py`
  stops each at each of its steps).
- **Jobs that cannot be split** start again from their beginning when resumed, and say so (the job's `restarts`): a
  test and a run of a test's code (one estimate; one Stata or R process), and New study's build. A resumed test is
  logged once, exactly as an uninterrupted one (one line, the same hash rules): its checkpoint counts the log's
  entries when it is queued, and a test of the same specification logged past them (the server stopped after the line
  was written) is its result, never logged twice; a resumed run counts its test's `rerun` events the same way. A
  resumed job writes no half result of its own: the test's line is written in one append after its estimate is whole
  (`anora.analysis.log`); only a process killed inside that one write leaves a torn last line, which was never
  chained and which `anora log repair` moves aside, as before.
- **After a restart**: the start screen lists its jobs left (`GET /api/start/unfinished`) under Unfinished, each with
  Resume (`POST /api/start/jobs/{id}/resume`: queued again under its id from its checkpoint) and Discard (`POST
  /api/start/jobs/{id}/discard`: its checkpoint's folder removed, nothing else); the project's Test section lists its
  tests and runs left (`GET /api/unfinished`, `POST /api/jobs/{id}/resume`, `/discard`). A job of the running server
  stopped by a limit or Stop shows Resume and Discard on its own line (`POST /api/start/jobs/{id}/stop` and
  `/resume`). Every one of these writes goes through the write guard and the launch cookie.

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
  Settings are in `settings.json` in the settings folder (docs/SPEC_SETTINGS.md, Call 6), read and written through
  `GET`/`PUT /api/settings`: one file shared by the launcher, every project it mounts and every `anora open`, whatever
  the port; the browser keeps only a copy for the first paint. The layer shown (`anora.layer`) is still kept per
  origin in the browser.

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

- Checkpoints and Resume: New study's build (step 4) is not listed after a restart (step 1's boundaries are held in
  memory, not on disk); the specification curve, "every unit left out", grading a course's folder and writing a
  package are not split or made jobs; a planned test, a run of the workbench's code (`code-run`), running a package's
  code again (`rerun`), every unit left out, the specification curve, Verify a package and the sample have no
  checkpoint, so a server that stops drops them and nothing lists them after the restart; the laptop sleeping was not tried (a socket dropped on waking is a dropped
  network); a read held in memory when the server is killed leaves its `files/` folder (no checkpoint.json) in the
  settings folder's `jobs/`, as a temporary folder was left before (docs/findings/resume_2026-12.md).

- An address under `/p/<id>/` after the launcher restarted
  says the project is not open, where it could offer to open the recent project whose id it is (a GET that mounts a
  project was not added: any page could make the launcher swap projects).
- `NOT_BUILT_PAGE` (`server/app.py`) links to `/api/project` at the root, which under the mount is the launcher's; it
  is shown only when the front end is not built.
- "Check for updates" on the start screen; first-run questions (theme, updates).
- Verify a package runs `verify_package.py`'s three checks only: `anora verify`'s readme, sources, plan and Stata or R
  reruns, and the script's `--anchor` and `--source`, are not offered on the start screen. A package is named by a
  typed path, like a folder to open (a page has no native file dialog).
- New study's step 3 offers the resolutions listed and "none chosen" (the default), no longer a typed one; the draw
  cost is the map's bytes, estimated by a stated rule: how long a browser takes to draw the hexagons was not
  measured (it needs the target machines). Steps 2 and 3 on the OCHA and GADM paths were checked here only with a
  stand-in provider (`tests/unit/test_study_steps.py`).
- Own files first when offline (the page does not yet know it is offline).
- The OCHA and GADM paths of New study were checked here only with the HTTP seam replaced (`tests/unit/
  test_launcher.py`): this sandbox reaches neither host.
