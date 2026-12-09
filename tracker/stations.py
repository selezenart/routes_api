"""Stations the collector polls (SOW starting list).

EVA numbers: look them up with ``python -m tracker.cli stations "<name>"``.

Week 7 added 14 stations (second block). All 14 new EVA numbers were verified on 2026-12-09
by the user with ``python -m tracker.cli stations "<name>"`` (Aschaffenburg Hbf via the plan
endpoint).
"""

STATIONS: dict[str, str] = {
    "8000157": "Heilbronn Hbf",
    "8000096": "Stuttgart Hbf",
    "8000284": "Nürnberg Hbf",
    "8001844": "Erlangen",
    "8000260": "Würzburg Hbf",
    "8000105": "Frankfurt(Main)Hbf",
    "8000261": "München Hbf",
    # Week 7 additions (verified 2026-12-09):
    "8000244": "Mannheim Hbf",
    "8000156": "Heidelberg Hbf",
    "8000191": "Karlsruhe Hbf",
    "8000299": "Pforzheim Hbf",
    "8000170": "Ulm Hbf",
    "8000067": "Crailsheim",
    "8000017": "Bad Friedrichshall Hbf",
    "8000013": "Augsburg Hbf",
    "8000183": "Ingolstadt Hbf",
    "8000309": "Regensburg Hbf",
    "8000122": "Treuchtlingen",
    "8000025": "Bamberg",
    "8000150": "Hanau Hbf",
    "8000010": "Aschaffenburg Hbf",
}
