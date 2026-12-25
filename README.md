<div align="center">

# Nairobi traffic

**What happens to everyone's morning if a road closes, gets another lane, or if we build a new one?**

![Python 3.11+](https://img.shields.io/badge/Python-3.11+-257de0)
![Rust](https://img.shields.io/badge/Rust-engine-dc3c3d)
![React](https://img.shields.io/badge/React-live_map-f2a600)

[Set it up](#set-it-up) · [Use it](#use-it) · [What it found](#what-it-found) · [How it works](#how-it-works) · [Limits](#limits)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/map-dark.webp">
  <img src="docs/map-light.webp" width="100%" alt="Two maps of Nairobi side by side: a normal day, and the same morning with Jogoo Road closed. Jams move to Umoja and Kayole.">
</picture>

</div>

It simulates one Nairobi morning twice, **before and after** the change, and moves 20,000 cars and about
370 matatus second by second. Python asks the questions, Rust crunches the numbers.

## On your phone too

The drawer becomes a sheet you can swipe, and the maps stack.

<p align="center">
  <img src="docs/phone-plan.webp" width="32%" alt="Phone: a new road planned by tapping its two ends, A and B, on the map">
  <img src="docs/phone-map.webp" width="32%" alt="Phone: the normal day above the day with Jogoo Road closed">
  <img src="docs/phone-result.webp" width="32%" alt="Phone: the drawer slid up to show the results">
</p>

<p align="center"><sub>Tap two ends to plan a road · Watch both mornings · Swipe up for the numbers</sub></p>

## Set it up

You need Python 3.11+, [Rust](https://rustup.rs) and [Node](https://nodejs.org) 22.12+.

**1. Get the code**

```bash
git clone https://github.com/H3nryK/Nairobi-Traffic.git
cd Nairobi-Traffic
```

**2. Build the simulator**

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
maturin develop --release
```

**3. Download the roads and matatu lines** (a few minutes)

```bash
nairobi get-map
nairobi get-matatus
```

**4. Build the page**

```bash
cd web
npm install
npm run build
```

## Use it

```bash
nairobi serve
```

This opens the live map in your browser. Pick **Close a road**, **Add lanes** or **New road**, press
**Run**, and compare your ideas.

<details>
<summary><b>Just the numbers, in the terminal</b></summary>

<br>

```bash
nairobi close "Jogoo Road"
nairobi widen "Juja Road" --lanes 1
nairobi build Kayole Town --lanes 2
```

`build` takes `Town`, an estate (`Umoja`, `Kayole`, `Kasarani`, `Kibera`) or `longitude,latitude`.

Every question also takes:

- `--cars 20000` how many cars
- `--people 10000` how many matatu passengers
- `--smart 50` the % of car drivers who avoid jams
- `--seed 1` another number gives other random trips

</details>

## What it found

Change in how many of 30,000 people arrive within an hour:

| Idea | People |
|:--|--:|
| New road, Kayole to town | **+2,649** |
| Kasarani Mwiki Road, 1 more lane | **+459 to +883** |
| Jogoo Road, 1 more lane | no clear effect |
| Close Jogoo Road | **−482 to −1,543** |

The new road was tried with one set of random trips, the others with three.

> [!TIP]
> Small differences can be pure chance. Press **Shuffle the trips** and run again before you believe one.

## How it works

1. **People** leave the estates for town, spread by the 2019 census. Others drive anywhere.
2. **Everyone** takes the fastest route. Some drivers look for a way around jams as they go.
3. **Roads** slow down as they fill, and a full road lets nobody in.
4. **Matatus** follow their real lines, stop at stages and fill up. Full ones drive past.

<details>
<summary><b>Where things are</b></summary>

<br>

**`src/`** Rust, the engine

- `city` the map
- `routing` finding the way
- `traffic` moving everyone
- `riders` matatu passengers
- `lib` what Python can call

**`python/nairobi_traffic/`** Python, the questions

- `places` estates and census numbers
- `roads` the map
- `morning` who travels where
- `changes` closing, widening and building
- `experiment` before against after
- `film` dots for the map
- `server` what the page talks to
- `download/` getting the data

**`web/src/`** The page, in React

- `App` ties it together
- `idea` the question you are making
- `Drawer` the panel
- `TrafficMap` one map

**`tests/`** Tiny cities where the right answer can be worked out by hand

**`data/`** Downloads. Not in git

</details>

<details>
<summary><b>Changing the code</b></summary>

<br>

After a change in Rust:

```bash
maturin develop --release
```

After any change:

```bash
pytest
```

While working on the page, keep `nairobi serve` running and start this next to it:

```bash
cd web
npm run dev
```

</details>

## Limits

Use it to **compare ideas, not to predict exact minutes**. How many cars and passengers there are is
your guess.

<details>
<summary><b>What it leaves out</b></summary>

<br>

- There are no traffic lights.
- 60% of cars drive from Umoja, Kayole, Kasarani or Kibera to town. The rest go anywhere.
- Matatus have 33 seats, stand 20 seconds at each stage and never switch to another line. If a closure
  cuts off a line, its passengers go to the nearest stage that is left.
- A new road is straight, 60 km/h, and joins the others only at its two ends.
- In real life a new road or lane brings more cars after a while. Here the number of cars stays the same.
- Nobody moves house, changes job or leaves at another time because of the change.

</details>

## Thanks to

Roads and map © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, drawn by
[OpenFreeMap](https://openfreemap.org). Matatu lines from [Digital Matatus](https://digitalmatatus.com)
(2019). Estates from the 2019 census by [KNBS](https://www.knbs.or.ke).
