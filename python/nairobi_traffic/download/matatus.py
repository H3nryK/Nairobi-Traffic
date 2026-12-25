"""Get real matatu lines from our estates to town and place their stages on the road map.

Data: Digital Matatus (University of Nairobi, MIT, Columbia, Groupshot), 2019. Run get_map.py first.
"""
import csv, io, json, sys, urllib.request, zipfile
from collections import defaultdict
from pathlib import Path
import numpy as np
import nairobi_traffic as nt
from morning import CENTRE, ESTATES

URL = "https://digitalmatatus.com/data/GTFS_FEED_2019.zip"
SKIP = 60
saved = Path("cache/matatus_2019.zip")
if not saved.exists():
    saved.parent.mkdir(exist_ok=True)
    saved.write_bytes(urllib.request.urlopen(URL, timeout=60).read())
feed = zipfile.ZipFile(saved)

def table(name):
    return csv.DictReader(io.TextIOWrapper(feed.open(f"{name}.txt"), encoding="utf-8-sig"))

m = np.load("nairobi.npz")
nodes = int(m["nodes"])
city = nt.City(nodes, m["u"].tolist(), m["v"].tolist(), m["length"].tolist(),
               m["speed"].tolist(), m["lanes"].astype(float).tolist())

stops = {r["stop_id"]: (r["stop_name"], float(r["stop_lon"]), float(r["stop_lat"])) for r in table("stops")}
names = {r["route_id"]: r["route_short_name"] for r in table("routes")}
line_of = {r["trip_id"]: names[r["route_id"]] for r in table("trips")}
visits = defaultdict(list)
for r in table("stop_times"):
    visits[r["trip_id"]].append((int(r["stop_sequence"]), stops[r["stop_id"]]))

def km(lon, lat, place):
    return np.hypot((lon - place[0]) * 111.3, (lat - place[1]) * 110.6)

def place_stages(line):
    """Pick a junction for every stage. The nearest one may be on the wrong side of a dual
    carriageway, so try several and keep the set that makes the shortest drive. A stage that
    adds more than SKIP seconds has no good junction, so the matatu passes it."""
    options = []
    for _, lon, lat in line:
        away = 1000 * km(m["x"], m["y"], (lon, lat))   # metres to every junction
        close = np.argsort(away)[:6]
        close = close[away[close] < 150]
        if len(close):                             # stages outside the map are left out
            options.append([(int(n), away[n] / 5) for n in close])
    # Every hop from a stage to one of the next three (so up to two can be skipped)
    hops = [(i, j) for j in range(1, len(options)) for i in range(max(0, j - 3), j)]
    pairs = list({(a, b) for i, j in hops for a, _ in options[i] for b, _ in options[j]})
    trips = city.plan([a for a, _ in pairs], [b for _, b in pairs])
    drive = dict(zip(pairs, trips.empty_road_times()))
    # best[stage][junction] = (cost so far, junctions so far)
    best = [{n: (walk, [n]) for n, walk in options[0]}]
    for j in range(1, len(options)):
        best.append({b: min((cost + (j - i - 1) * SKIP + drive[a, b] + walk, path + [b])
                            for i in range(max(0, j - 3), j) for a, (cost, path) in best[i].items())
                     for b, walk in options[j]})
    path = min(best[-1].values())[1]
    return [n for i, n in enumerate(path) if i == 0 or n != path[i - 1]]

lines = []
for trip, stages in visits.items():
    line = [stop for _, stop in sorted(stages)]
    serves = [name for name, (lon, lat, _) in ESTATES.items()
              if any(km(s[1], s[2], (lon, lat)) < 1.5 for s in line)]
    to_town = km(*line[-1][1:], CENTRE) < 2 < km(*line[0][1:], CENTRE)
    if serves and to_town:
        lines.append({"line": line_of[trip], "from": line[0][0], "to": line[-1][0],
                      "serves": serves, "stages": place_stages(line)})

Path("matatus.json").write_text(json.dumps({"nodes": nodes, "lines": lines}, indent=1))
for x in lines:
    print(f"{x['line']:7s} {x['from']} -> {x['to']}: {len(x['stages'])} stages, serves {', '.join(x['serves'])}")
print(len(lines), "matatu lines saved")
