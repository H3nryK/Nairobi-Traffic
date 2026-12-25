# Nairobi traffic

A mini Nairobi for "what if?" questions: **what happens to everyone's morning if a road closes, gets
another lane, or if we build a new one?**

It simulates the same morning twice, before and after the change, and moves every car and matatu
second by second. Python asks the questions, Rust crunches the numbers.

## Set it up (once)

You need Python 3.11+, [Rust](https://rustup.rs) and [Node](https://nodejs.org) 22+.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
maturin develop --release               # builds the Rust half
nairobi get-map                         # Nairobi's roads, about 2 minutes
nairobi get-matatus                     # the matatu lines
cd web && npm install && npm run build  # builds the page
```

## Use it

```bash
nairobi serve                           # the live map, in your browser

# Or just the numbers:
nairobi close "Jogoo Road"
nairobi widen "Kasarani Mwiki Road" --lanes 1
nairobi build Kayole Town --lanes 2     # Town, an estate, or longitude,latitude
nairobi close "Thika Road" --cars 30000 --people 5000 --smart 80 --seed 2
```

`--smart` is the % of car drivers who avoid jams. Another `--seed` gives other random trips: try a few
before you believe a small difference.

## Where things are

| Folder | What it does |
|---|---|
| `src/` | **Rust, the engine.** `city` the map, `routing` finding the way, `traffic` moving everyone, `riders` matatu passengers, `lib` what Python can call |
| `python/nairobi_traffic/` | **Python, the questions.** `places` estates and census numbers, `roads` the map, `morning` who travels where, `changes` closing, widening and building, `experiment` before against after, `film` dots for the map, `server` what the page talks to, `download/` getting the data |
| `web/src/` | **The page**, in React. `App` ties it together, `idea` the question you are making, `Drawer` the panel, `TrafficMap` one map |
| `tests/` | Tiny cities where the right answer can be worked out by hand |
| `data/` | Downloads. Not in git |

After a change:

```bash
maturin develop --release    # if you changed Rust
pytest                       # always
cd web && npm run dev        # while working on the page (keep `nairobi serve` running too)
```

## What it knows, and what it does not

- Roads come from OpenStreetMap, estates from the 2019 census, matatu lines from Digital Matatus (2019).
- 60% of cars drive from Umoja, Kayole, Kasarani or Kibera to town. The rest go anywhere.
- Roads slow down as they fill, and a full road lets nobody in. There are no traffic lights.
- Matatus have 33 seats, stand 20 seconds at each stage and take shortcuts between stages, but they never
  switch to another line. If a closure cuts off a line, its passengers go to the nearest stage that is left.
- A new road is straight, 60 km/h, and joins the others only at its two ends. In real life a new road or
  lane also brings more cars after a while; here the number of cars stays the same.
- A closed, wider or new road does not change where people live or work, or when they leave.
- How many cars and passengers there are is your guess: use it to compare roads, not to predict minutes.
