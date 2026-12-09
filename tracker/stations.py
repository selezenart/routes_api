"""Stations the collector polls (SOW starting list).

EVA numbers: look them up with ``python -m tracker.cli stations "<name>"``.

Week 7 added 14 stations (second block). All 14 new EVA numbers were verified on 2026-12-09
by the user with ``python -m tracker.cli stations "<name>"`` (Aschaffenburg Hbf via the plan
endpoint).

Week 9 grew the list to 50: 24 more German stations (access lines and regional hubs) and 5
stations abroad. EVA numbers were checked by the user on 2026-12-09 with the stations search;
Aalen Hbf and Landshut(Bay)Hbf were not found by name and were confirmed via the plan endpoint.
Stations abroad (UIC country prefix other than 80) only carry the trains DB reports, mostly
cross-border long-distance services, so they suit international connections from Germany.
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
    # Week 9: access to the lines abroad
    "8000207": "Köln Hbf",
    "8000240": "Mainz Hbf",
    "8070003": "Frankfurt(M) Flughafen Fernbf",
    "8000290": "Offenburg",
    "8000107": "Freiburg(Breisgau) Hbf",
    "8000298": "Passau Hbf",
    "8000320": "Rosenheim",
    # Week 9: Rhine-Main / Neckar
    "8000068": "Darmstadt Hbf",
    "8000031": "Bensheim",
    "8000055": "Bruchsal",
    "8005578": "Sinsheim(Elsenz) Hbf",
    # Week 9: Wurttemberg
    "8000235": "Ludwigsburg",
    "8000038": "Bietigheim-Bissingen",
    "8000002": "Aalen Hbf",
    "8000330": "Schwäbisch Hall-Hessental",
    "8000127": "Göppingen",
    # Week 9: Franconia / Upper Palatinate / Bavaria
    "8000009": "Ansbach",
    "8000032": "Schweinfurt Hbf",
    "8000479": "Kitzingen",
    "8004305": "Neumarkt(Oberpf)",
    "8000078": "Donauwörth",
    "8000139": "Günzburg",
    "8000217": "Landshut(Bay)Hbf",
    "8000115": "Fulda",
    # Week 9: abroad (only DB-reported trains, mostly long-distance)
    "8700011": "Paris Est",
    "5400014": "Praha hl.n.",
    "8400058": "Amsterdam Centraal",
    "8500010": "Basel SBB",
    "8100002": "Salzburg Hbf",
}
