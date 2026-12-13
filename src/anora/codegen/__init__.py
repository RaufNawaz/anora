"""Replication code for a logged test: a script that carries the test's own data and refits it elsewhere.

data.test_data picks the rows and columns the test read, as the viewer's testData; stata.stata_code and
r.r_code are ports of the viewer's generators and must match its recorded text character for character
(tests/parity/test_codegen_text.py), so numbers in them are printed with anora.stats.jsnum, as JavaScript
prints them. python.python_code (statsmodels) and spreg.spreg_code (PySAL, for a spatial refit) are Anora's own.
runlocal runs a script on this machine and compares what it prints with the logged estimates.
"""
