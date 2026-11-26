import sys
from pathlib import Path

# Make `import goldens` work from every test file.
HERE = Path(__file__).resolve().parent
for p in (HERE, HERE / "parity"):
    sys.path.insert(0, str(p))
