<div align="center">

# Nairobi traffic

**What happens to everyone's morning if we close a road, widen it, build a new one, or fix the traffic lights?**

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

This opens the live map in your browser. Pick **Close a road**, **Add lanes**, **New road** or
**Fix the lights**, press **Run**, and compare your ideas.

The first morning is ready in about 20 seconds. Then it tries the same change on four other mornings,
each with other random trips, and shows the average.

<details>
<summary><b>Just the numbers, in the terminal</b></summary>

<br>

```bash
nairobi close "Jogoo Road"
nairobi widen "Juja Road" --lanes 1
nairobi build Kayole Town --lanes 2
nairobi lights
```

`build` takes `Town`, an estate (`Umoja`, `Kayole`, `Kasarani`, `Kibera`) or `longitude,latitude`.

Every question also takes:

- `--cars 20000` how many cars
- `--people 10000` how many matatu passengers
- `--smart 50` the % of car drivers who avoid jams
- `--mornings 5` how many mornings to take the average of
- `--seed 1` another number gives other random trips

</details>

## What it found

Change in how many of 30,000 people arrive within an hour, on average over 5 mornings:

| Idea | Average | Single mornings |
|:--|--:|--:|
| New road, Kayole to town | **+3,321** | +2,977 to +3,664 |
| Kasarani Mwiki Road, 1 more lane | **+555** | +312 to +751 |
| Fix the 8 broken traffic lights | no clear effect | +11 to +336 |
| Jogoo Road, 1 more lane | no clear effect | −268 to +480 |
| Close Jogoo Road | **−1,105** | −857 to −1,226 |

As a check, four quiet streets were closed too. All four gave "no clear effect", as they should.

**Why don't the lights help more?** They do, but only where they are. On one morning, waiting at those 8
junctions fell by almost 90%. But that was just 4% of all the waiting in the city: most cars stood still
further east, on their way into town.

> [!TIP]
> One morning can be luck: closing a street that nobody uses already moves the matatu passengers by up to
> 6 points. The average of 5 mornings can still be off by 2.7, so smaller changes count as "no clear
> effect". Move the **Mornings to average** slider up to see smaller ones.

## How it works

1. **People** leave the estates for town, spread by the 2019 census. Others drive anywhere.
2. **Everyone** takes the fastest route. Some drivers look for a way around jams as they go.
3. **Roads** slow down as they fill, and a full road lets nobody in.
4. **Junctions** make people wait: at a red light, for police who let one side go for minutes, or for
   the cars already on a roundabout.
5. **Matatus** follow their real lines, stop at stages and fill up. Full ones drive past.

<details>
<summary><b>Which traffic lights work?</b></summary>

<br>

Nobody publishes a list, so this one is put together from the news and the map:

- **10 work.** The roads authority KURA said in 2023 that it
  [keeps lights running](https://kura.go.ke/news/intelligent-transport-systems/13363/) at 20 junctions, on
  the Western Ring Road, Ngong Road and the Eastern Missing Links. It does not name them, so most of these
  are a guess, and the other 10 are missing. New lights at 25 junctions are
  [due in February 2027](https://kura.go.ke/wp-content/uploads/2024/11/press-release-on-NAIROBI-ITS.pdf).
- **7 are broken, and police direct the cars**, mostly in the city centre. "All the traffic management
  lights in the City are not working", said a member of the
  [County Assembly](https://nairobiassembly.go.ke/ncca/wp-content/uploads/hansard/2025/29th-April-2025.pdf)
  in April 2025.
- **1 is broken** and everyone just drives.

Do you know better? Change `WORKS`, `POLICE` or `OFF` in the list at the top of
[`junctions.py`](python/nairobi_traffic/junctions.py), then start `nairobi serve` again.

</details>

<details>
<summary><b>Where things are</b></summary>

<br>

**`src/`** Rust, the engine

- `city` the map
- `routing` finding the way
- `traffic` moving everyone
- `riders` matatu passengers
- `junctions` waiting at lights and roundabouts
- `lib` what Python can call

**`python/nairobi_traffic/`** Python, the questions

- `places` estates and census numbers
- `roads` the map
- `junctions` the traffic lights, and which ones work
- `morning` who travels where
- `changes` closing, widening, building and fixing the lights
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

- Every light works on its own: it changes when nobody comes through any more, or after 27 to 53 seconds.
  Police let everyone have a turn once in 4 minutes. That time is a guess.
- At other junctions nobody waits for crossing cars, only for space on the next road.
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
