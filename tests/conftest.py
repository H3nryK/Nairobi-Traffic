"""A mini Nairobi for the tests: a grid of roads over the real estates, so no download is needed."""
import json

import numpy as np
import pytest

from nairobi_traffic.junctions import OFF, POLICE, WORKS, Light
from nairobi_traffic.places import CENTRE, ESTATES
from nairobi_traffic.roads import RoadMap

COLUMNS, ROWS = 35, 25   # a junction about every 550 metres


@pytest.fixture(scope="session")
def town(tmp_path_factory):
    folder = tmp_path_factory.mktemp("town")
    lon, lat = np.meshgrid(np.linspace(36.760, 36.935, COLUMNS), np.linspace(-1.325, -1.205, ROWS))
    x, y = lon.ravel(), lat.ravel()
    node = np.arange(len(x)).reshape(ROWS, COLUMNS)
    pairs, names = [], []
    for row in range(ROWS):
        for column in range(COLUMNS):
            for across, (r, c) in ((True, (row, column + 1)), (False, (row + 1, column))):
                if r < ROWS and c < COLUMNS:
                    a, b = int(node[row, column]), int(node[r, c])
                    pairs += [(a, b), (b, a)]
                    names += [f"Street {row}" if across else f"Avenue {column}"] * 2
    u, v = np.array(pairs).T
    bend = np.stack([(x[u] + x[v]) / 2, (y[u] + y[v]) / 2], axis=1)
    shape = np.stack([np.stack([x[u], y[u]], axis=1), bend, np.stack([x[v], y[v]], axis=1)], axis=1)
    np.savez(folder / "nairobi.npz", nodes=len(x), x=x, y=y, u=u, v=v,
             length=np.hypot((x[u] - x[v]) * 111_300, (y[u] - y[v]) * 110_600),
             speed=np.full(len(u), 12.0), lanes=np.ones(len(u), int), name=np.array(names),
             roundabout=np.zeros(len(u), bool),
             shape=shape.reshape(-1, 2), shape_at=np.arange(len(u) + 1) * 3)

    def junction(lon, lat):
        return int(np.hypot(x - lon, y - lat).argmin())

    lines = []
    for name, estate in ESTATES.items():
        middle = junction((estate.lon + CENTRE[0]) / 2, (estate.lat + CENTRE[1]) / 2)
        lines.append({"line": name, "stages": [junction(estate.lon, estate.lat), middle, junction(*CENTRE)]})
    (folder / "matatus.json").write_text(json.dumps({"nodes": len(x), "lines": lines}))
    lights = [Light(f"Light {row}", float(y[node[row, 12]]), float(x[node[row, 12]]), state, "")
              for row, state in ((6, WORKS), (8, POLICE), (10, OFF))]
    return RoadMap(folder / "nairobi.npz", lights)
