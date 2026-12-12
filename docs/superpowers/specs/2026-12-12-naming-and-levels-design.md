# Naming datasets and showing their level (user items 4 and 5, first slice)

Intent: a person can name a dataset and its columns without opening recipes/<key>.toml, and wherever a
variable is picked the menu says which dataset it comes from in words, and the map's Data menu says each
dataset's level even when its title does not.

What changes where:
- src/anora/ingest/recipe.py: `set_names(project, key, title=None, labels=None)` writes the title and
  column labels into the recipe (None leaves a field as it is, "" clears it; an unknown column is refused).
- src/anora/cli.py: `anora data title KEY "Title"` and `anora data label KEY COLUMN "Label"`.
- src/anora/server/app.py: `PUT /api/datasets/{key}/names` {title?, labels?: {column: label}}, behind the
  X-Anora write guard like the verdicts route; answers the dataset as GET /api/datasets lists it.
- src/anora/analysis/context.py: a variable's group (the optgroup Explore and the Test form show) is its
  dataset's title when it has one, else the dataset key as before. Those pickers already list only the
  variables at the chosen unit, so the unit picker above them says the level.
- web/src/Data.tsx: "Rename" in each dataset of the Datasets list opens a small form (title, and a label
  per column); each dataset says its level and the frame's boundaries ("District · OCHA COD-AB
  2026-08-14", from anora.toml, nothing new tracked); the map's Data menu adds the level to a table's
  group when its title does not name it.
- A renamed variable keeps its key in sight (after a join a label alone loses where it came from):
  "label · key" in the map's Data menu, Explore's and the Test form's pickers; dataset and key in the
  tooltips of the Datasets list's column buttons and of Browse's headers.

Left out: Browse's column headers (one unit at a time, labels already shown) and the formula box (typed
names, no picker); editing other codebook fields (unit, direction, year, caveat) in the app.

Known cost: the recipe's bytes are in a test's data id (anora.analysis.log.data_id_full), so renaming a
dataset or a column marks the logged tests that read it as run on other data, as a hand edit does today.
The rename form says so. `anora rebuild` also sees the recipe as changed and imports the dataset again.
