# The launcher, start screen and New study (PLAN_1_0 0.2, decision 1)

Rauf, 26 December 2026: the launcher, start screen and New study start in 0.2 (decision 1); the `/p/<id>/` base
path comes once the launcher exists (decision 12), but not in this change, because the header and rail are being
restyled in the same weeks and the front end's absolute `/api/` strings and Vite's `base` stay as they are until a
later lane moves them.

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

## Opening a project: its own server, for now

Choice: the launcher starts the chosen project's own server, `anora open --project F --no-browser` as it is, in a
child process on the first free port after the launcher's, reads its ready line, and the page goes to that address.
One project at a time: opening another stops the first; the launcher's end stops it.

Why, and not the launcher switching project in its own process: the front end calls `/api/...` at the root of its
origin, so a project must be served at the root of some origin until the base path comes. Serving it from the
launcher's own origin would put the project and the start screen at the same `/`. A project server of its own needs
no change to `server/app.py`, the route modules or the front end, and is exactly what `anora open` runs today.
One at a time because the vision's launcher "mounts one project app at a time", and a frame in memory can be large.

What follows with the base path (decision 12): `create_launcher`'s `opener` is the one seam. It becomes "mount
`create_app(folder)` under `/p/<id>/` in the launcher's process and answer `/p/<id>/`"; the start screen, its
`/api/start` routes (which stay at the root), the jobs and recent.json do not change. Until then, as with `anora open`
today, a page left open on a project whose server was stopped talks to whatever serves that port next; under
`/p/<id>/` an old project's address no longer reaches another project.

## Left

- The `/p/<id>/` base path (decision 12) and the redirect of a pre-launcher address to the one project it names.
- "Verify a package" and "Check for updates" on the start screen; first-run questions (theme, updates).
- New study's steps 2 and 3 as the vision draws them (choosing level-0 parts and their label; the hexagon count
  and draw cost shown before choosing): today the study area is every level-0 row, and H3 is typed or left blank.
- Own files first when offline (the page does not yet know it is offline).
- The OCHA and GADM paths of New study were checked here only with the HTTP seam replaced (`tests/unit/
  test_launcher.py`): this sandbox reaches neither host.
