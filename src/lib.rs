use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use rayon::prelude::*;
use std::cmp::Reverse;
use std::collections::BinaryHeap;
use std::sync::Arc;

const FAR: u64 = u64::MAX;
const NO_ROAD: usize = usize::MAX;
const LANDMARKS: usize = 8;

// Smart drivers: a tenth of them look at the traffic every 30 seconds,
// so each one looks every 5 minutes.
const LOOK_EVERY: usize = 30;
const TURNS: usize = 10;

/// A car on the move: which car, how many roads it has finished, metres along this one.
type Car = (usize, usize, f64);

/// One moment of film, one entry per moving car:
/// its road, how far along it (0 to 1), its share of full speed (0 = waiting), and its number.
type Frame = (Vec<usize>, Vec<f64>, Vec<f64>, Vec<usize>);

/// Drive times in milliseconds between one junction and every landmark.
#[derive(Clone, Copy)]
struct Signpost {
    to: [u64; LANDMARKS],
    from: [u64; LANDMARKS],
}

/// Working memory for one search, reused so each car does not start from scratch.
struct Search {
    dist: Vec<u64>,
    prev: Vec<usize>,
    touched: Vec<usize>,
    heap: BinaryHeap<Reverse<(u64, u64, usize)>>,
}

impl Search {
    fn new(nodes: usize) -> Self {
        Search {
            dist: vec![FAR; nodes],
            prev: vec![NO_ROAD; nodes],
            touched: Vec::new(),
            heap: BinaryHeap::new(),
        }
    }

    fn reset(&mut self) {
        for &n in &self.touched {
            self.dist[n] = FAR;
            self.prev[n] = NO_ROAD;
        }
        self.touched.clear();
        self.heap.clear();
    }
}

struct Route {
    roads: Vec<usize>,
    millis: u64,
    /// Steps (positions in `roads`) that end at a stage where a matatu stops.
    stages: Vec<usize>,
}

/// The road map. Python builds it once, then asks it questions.
#[pyclass(frozen)]
struct City {
    u: Vec<usize>,
    v: Vec<usize>,
    length: Vec<f64>,
    speed: Vec<f64>,
    room: Vec<f64>,
    cost: Vec<u64>,
    out: Vec<Vec<usize>>,
    signposts: Vec<Signpost>,
}

/// One planned route per vehicle.
#[pyclass(frozen)]
struct Trips {
    start: Vec<usize>,
    end: Vec<usize>,
    /// Stages each vehicle must pass, in order. Empty for cars.
    via: Arc<Vec<Vec<usize>>>,
    closed: Vec<bool>,
    routes: Vec<Option<Arc<Route>>>,
    /// How many cars had to be searched for, rather than reusing a known route.
    #[pyo3(get)]
    searched: usize,
}

#[pymethods]
impl Trips {
    /// How many stages each matatu stops at on the way. A closure can cut some off.
    fn stages_served(&self) -> Vec<usize> {
        self.routes.iter().map(|r| r.as_ref().map_or(0, |r| r.stages.len())).collect()
    }

    /// Seconds each trip would take on empty roads; -1 means there is no route.
    fn empty_road_times(&self) -> Vec<f64> {
        self.routes.iter()
            .map(|r| r.as_ref().map_or(-1.0, |r| r.millis as f64 / 1000.0))
            .collect()
    }
}

/// Plain search outwards from one junction to all others.
fn times_from(source: usize, next: &[Vec<usize>], far_end: &[usize], cost: &[u64]) -> Vec<u64> {
    let mut dist = vec![FAR; next.len()];
    let mut heap = BinaryHeap::new();
    dist[source] = 0;
    heap.push(Reverse((0u64, source)));
    while let Some(Reverse((d, n))) = heap.pop() {
        if d > dist[n] { continue; }
        for &e in &next[n] {
            let nd = d + cost[e];
            if nd < dist[far_end[e]] {
                dist[far_end[e]] = nd;
                heap.push(Reverse((nd, far_end[e])));
            }
        }
    }
    dist
}

impl City {
    /// A drive time from `n` to `t` that is never too high. It only uses known
    /// landmark times; closed roads and traffic can only make real trips longer.
    fn at_least(&self, n: usize, t: usize) -> u64 {
        let (a, b) = (&self.signposts[n], &self.signposts[t]);
        let mut best = 0;
        for k in 0..LANDMARKS {
            best = best
                .max(a.to[k].saturating_sub(b.to[k]))
                .max(b.from[k].saturating_sub(a.from[k]));
        }
        best
    }

    /// Fastest route from `s` to `t`, looking towards `t` first (A*).
    fn route(&self, search: &mut Search, closed: &[bool], cost: &[u64],
             s: usize, t: usize) -> Option<Arc<Route>> {
        search.reset();
        search.dist[s] = 0;
        search.touched.push(s);
        search.heap.push(Reverse((self.at_least(s, t), 0, s)));
        while let Some(Reverse((_, d, n))) = search.heap.pop() {
            if n == t { break; }
            if d > search.dist[n] { continue; }
            for &e in &self.out[n] {
                if closed[e] { continue; }
                let (m, nd) = (self.v[e], d + cost[e]);
                if nd < search.dist[m] {
                    if search.dist[m] == FAR { search.touched.push(m); }
                    search.dist[m] = nd;
                    search.prev[m] = e;
                    search.heap.push(Reverse((nd.saturating_add(self.at_least(m, t)), nd, m)));
                }
            }
        }
        if search.dist[t] == FAR { return None; }
        let mut roads = Vec::new();
        let mut n = t;
        while n != s {
            roads.push(search.prev[n]);
            n = self.u[search.prev[n]];
        }
        roads.reverse();
        Some(Arc::new(Route { roads, millis: search.dist[t], stages: Vec::new() }))
    }

    /// Route from `s` to `t` through every stage in `via`. Stages cut off by a closed road are skipped.
    fn journey(&self, search: &mut Search, closed: &[bool], s: usize, via: &[usize], t: usize)
               -> Option<Arc<Route>> {
        if via.is_empty() { return self.route(search, closed, &self.cost, s, t); }
        let any_closed = closed.contains(&true);
        let mut all = Route { roads: Vec::new(), millis: 0, stages: Vec::new() };
        let mut here = s;
        for &stage in via {
            // Do not drive into a stage that the closure has turned into a dead end
            if any_closed && self.route(search, closed, &self.cost, stage, t).is_none() { continue; }
            let Some(leg) = self.route(search, closed, &self.cost, here, stage) else { continue };
            if leg.roads.is_empty() { continue; }
            all.roads.extend(&leg.roads);
            all.millis += leg.millis;
            all.stages.push(all.roads.len() - 1);
            here = stage;
        }
        let leg = self.route(search, closed, &self.cost, here, t)?;
        all.roads.extend(&leg.roads);
        all.millis += leg.millis;
        Some(Arc::new(all))
    }

    /// Share of full speed on a road shared with `others`. Fuller = slower, never below 10%.
    fn pace(&self, e: usize, others: f64) -> f64 {
        (1.0 - others / self.room[e]).max(0.1)
    }

    /// Can one more car enter this road?
    fn has_space(&self, e: usize, count: &[f64]) -> bool {
        count[e] + 1.0 <= self.room[e]
    }

    /// Full roads can wait for each other in a ring (A for B, B for C, C for A), and then
    /// nobody could ever move. Here the front cars of such a ring all roll forward together,
    /// so every road in it loses one car and gains one.
    /// `front` and `walk` hold NO_ROAD for every road; they are passed in to be reused.
    fn free_rings(&self, active: &mut [Car], routes: &[Option<Arc<Route>>], count: &[f64],
                  front: &mut [usize], walk: &mut [usize], leave_at: &mut [usize], now: usize) {
        // front[e] = one car waiting at the end of road e to enter a full road
        let mut blocked = Vec::new();
        let next_road = |car: Car| routes[car.0].as_ref().unwrap().roads.get(car.1 + 1).copied();
        for (i, &car) in active.iter().enumerate() {
            let e = routes[car.0].as_ref().unwrap().roads[car.1];
            if car.2 < self.length[e] || front[e] != NO_ROAD || now < leave_at[car.0] { continue; }
            if next_road(car).is_some_and(|n| !self.has_space(n, count)) {
                front[e] = i;
                blocked.push(e);
            }
        }
        // Follow "is waiting for" from road to road. Meeting our own path again = a ring.
        let mut moving = Vec::new();
        for (id, &begin) in blocked.iter().enumerate() {
            let mut e = begin;
            while front[e] != NO_ROAD && walk[e] == NO_ROAD {
                walk[e] = id;
                e = next_road(active[front[e]]).unwrap();
            }
            if front[e] == NO_ROAD || walk[e] != id { continue; }
            let ring = e;
            loop {
                moving.push(front[e]);
                e = next_road(active[front[e]]).unwrap();
                if e == ring { break; }
            }
        }
        for i in moving {
            active[i].1 += 1;
            active[i].2 = 0.0;
            leave_at[active[i].0] = 0;
        }
        for e in blocked {
            front[e] = NO_ROAD;
            walk[e] = NO_ROAD;
        }
    }

    fn check(&self, trips: &Trips, depart: &[usize], smart: &[bool]) -> PyResult<()> {
        if depart.len() != trips.routes.len() || trips.closed.len() != self.u.len() {
            return Err(PyValueError::new_err("every car needs a departure time"));
        }
        if !smart.is_empty() && smart.len() != depart.len() {
            return Err(PyValueError::new_err("smart needs one True/False per car"));
        }
        Ok(())
    }

    /// Smart drivers compare the road ahead with the best route in current traffic.
    /// They switch only if it saves at least 1 minute and 10% of the time left.
    fn avoid_jams(&self, trips: &Trips, smart: &[bool], now: usize, count: &[f64],
                  active: &mut [Car], routes: &mut [Option<Arc<Route>>]) {
        let turn = now / LOOK_EVERY % TURNS;
        let looking: Vec<usize> = (0..active.len())
            .filter(|&i| smart[active[i].0] && active[i].0 % TURNS == turn
                    && trips.via[active[i].0].is_empty()) // matatus keep to their stages
            .collect();
        if looking.is_empty() { return; }
        let live: Vec<u64> = (0..self.cost.len())
            .map(|e| (self.cost[e] as f64 / self.pace(e, count[e])) as u64).collect();

        let known = &*routes;
        let cars = &*active;
        let better: Vec<(usize, Arc<Route>)> = looking.par_iter()
            .map_init(|| Search::new(self.out.len()), |search, &i| {
                let (c, step, _) = cars[i];
                let ahead = &known[c].as_ref()?.roads[step..]; // the current road comes first
                let (corner, end) = (self.v[ahead[0]], trips.end[c]);
                let stay: u64 = ahead[1..].iter().map(|&e| live[e]).sum();
                let worth_it = |millis: u64| millis + 60_000 <= stay && millis * 10 <= stay * 9;
                if !worth_it(self.at_least(corner, end)) { return None; }
                let found = self.route(search, &trips.closed, &live, corner, end)?;
                if !worth_it(found.millis) { return None; }
                let mut roads = vec![ahead[0]];
                roads.extend(&found.roads);
                Some((i, Arc::new(Route { roads, millis: found.millis, stages: Vec::new() })))
            })
            .flatten().collect();
        for (i, route) in better {
            routes[active[i].0] = Some(route);
            active[i].1 = 0; // the new route starts on the current road
        }
    }

    /// The driving rules. `look` gets to see all the cars after every second.
    fn simulate(&self, trips: &Trips, depart: &[usize], seconds: usize, smart: &[bool],
                stage_time: usize, mut look: impl FnMut(usize, &[Car], &[f64], &[Option<Arc<Route>>])) -> Vec<f64> {
        let mut routes = trips.routes.clone(); // smart drivers may change theirs
        let mut leaving = vec![Vec::new(); seconds];
        for (c, &d) in depart.iter().enumerate() {
            if d < seconds { leaving[d].push(c); }
        }
        let last = depart.iter().copied().max().unwrap_or(0);
        let mut times = vec![-1.0; depart.len()];
        let mut count = vec![0.0f64; self.u.len()];
        let mut leave_at = vec![0usize; depart.len()]; // when a matatu leaves its stage; 0 = not at one
        let mut front = vec![NO_ROAD; self.u.len()];
        let mut walk = vec![NO_ROAD; self.u.len()];
        let mut home: Vec<usize> = Vec::new(); // cars waiting to pull out
        let mut active: Vec<Car> = Vec::new();

        for now in 0..seconds {
            home.extend(&leaving[now]);
            home.retain(|&c| { // true = still waiting at home
                let Some(r) = &routes[c] else { return false };
                let Some(&e) = r.roads.first() else { times[c] = 0.0; return false };
                if !self.has_space(e, &count) { return true; }
                count[e] += 1.0;
                active.push((c, 0, 0.0));
                false
            });
            if !smart.is_empty() && now % LOOK_EVERY == 0 {
                self.avoid_jams(trips, smart, now, &count, &mut active, &mut routes);
            }
            let mut i = 0;
            while i < active.len() {
                let (c, mut step, mut pos) = active[i];
                let route = routes[c].as_ref().unwrap();
                let r = &route.roads;
                let e = r[step];
                pos += self.speed[e] * self.pace(e, count[e] - 1.0); // everyone but me
                while step < r.len() && pos >= self.length[r[step]] {
                    if stage_time > 0 && route.stages.binary_search(&step).is_ok() {
                        if leave_at[c] == 0 { leave_at[c] = now + 1 + stage_time; }
                        if now < leave_at[c] {
                            pos = self.length[r[step]]; // passengers getting on and off
                            break;
                        }
                    }
                    let next = r.get(step + 1);
                    if next.is_some_and(|&n| !self.has_space(n, &count)) {
                        pos = self.length[r[step]]; // next road is full: wait at the end of this one
                        break;
                    }
                    pos -= self.length[r[step]];
                    count[r[step]] -= 1.0;
                    step += 1;
                    leave_at[c] = 0;
                    if let Some(&n) = next { count[n] += 1.0; }
                }
                if step == r.len() {
                    times[c] = (now + 1 - depart[c]) as f64;
                    active.swap_remove(i);
                } else {
                    active[i] = (c, step, pos);
                    i += 1;
                }
            }
            self.free_rings(&mut active, &routes, &count, &mut front, &mut walk, &mut leave_at, now);
            look(now, &active, &count, &routes);
            if active.is_empty() && home.is_empty() && now >= last { break; } // everyone is home
        }
        times
    }
}

#[pymethods]
impl City {
    #[new]
    fn new(py: Python<'_>, nodes: usize, u: Vec<usize>, v: Vec<usize>, length: Vec<f64>,
           speed: Vec<f64>, lanes: Vec<f64>) -> PyResult<Self> {
        let roads = u.len();
        if [v.len(), length.len(), speed.len(), lanes.len()].iter().any(|&n| n != roads) {
            return Err(PyValueError::new_err("every road needs u, v, length, speed and lanes"));
        }
        if nodes == 0 || u.iter().chain(&v).any(|&n| n >= nodes) {
            return Err(PyValueError::new_err("a road points to a junction that does not exist"));
        }
        if speed.iter().any(|&s| s.is_nan() || s <= 0.0) {
            return Err(PyValueError::new_err("every road needs a speed above zero"));
        }
        py.detach(|| {
            let mut out = vec![Vec::new(); nodes];
            let mut into = vec![Vec::new(); nodes];
            for e in 0..roads {
                out[u[e]].push(e);
                into[v[e]].push(e);
            }
            let cost: Vec<u64> = (0..roads)
                .map(|e| (length[e] / speed[e] * 1000.0) as u64 + 1).collect();
            let room = (0..roads)
                .map(|e| (length[e] * lanes[e] / 7.0).max(1.0)).collect();

            // Landmarks spread around the edge of the city: each one is the
            // junction furthest from those already picked.
            let mut signposts =
                vec![Signpost { to: [FAR; LANDMARKS], from: [FAR; LANDMARKS] }; nodes];
            let mut nearest = times_from(0, &out, &v, &cost);
            for k in 0..LANDMARKS {
                let spot = (0..nodes).filter(|&n| nearest[n] != FAR)
                    .max_by_key(|&n| nearest[n]).unwrap_or(0);
                let (from, to) = rayon::join(
                    || times_from(spot, &out, &v, &cost),
                    || times_from(spot, &into, &u, &cost),
                );
                for n in 0..nodes {
                    signposts[n].from[k] = from[n];
                    signposts[n].to[k] = to[n];
                    nearest[n] = if k == 0 { from[n] } else { nearest[n].min(from[n]) };
                }
            }
            Ok(City { u, v, length, speed, room, cost, out, signposts })
        })
    }

    /// Plan the fastest route for every vehicle with all roads open.
    /// `via` lists the stages each one must pass (empty for cars); leave it out if all are cars.
    #[pyo3(signature = (start, end, via=vec![]))]
    fn plan(&self, py: Python<'_>, start: Vec<usize>, end: Vec<usize>, mut via: Vec<Vec<usize>>)
            -> PyResult<Trips> {
        let nodes = self.out.len();
        if via.is_empty() { via = vec![Vec::new(); start.len()]; }
        if via.len() != start.len() || via.iter().flatten().any(|&n| n >= nodes) {
            return Err(PyValueError::new_err("via needs one list of junctions per vehicle"));
        }
        if start.len() != end.len() || start.iter().chain(&end).any(|&n| n >= nodes) {
            return Err(PyValueError::new_err("every car needs a start and end on the map"));
        }
        let closed = vec![false; self.u.len()];
        let routes = py.detach(|| (0..start.len()).into_par_iter()
            .map_init(|| Search::new(nodes), |s, c| self.journey(s, &closed, start[c], &via[c], end[c]))
            .collect());
        Ok(Trips { searched: start.len(), start, end, via: Arc::new(via), closed, routes })
    }

    /// Plan again with some roads closed. Cars that never used them keep their route.
    fn replan(&self, py: Python<'_>, trips: &Trips, closed: Vec<bool>) -> PyResult<Trips> {
        if closed.len() != self.u.len() || trips.closed.len() != self.u.len() {
            return Err(PyValueError::new_err("closed needs one True/False per road"));
        }
        // A known route is only still the fastest if no road has reopened.
        let reopened = trips.closed.iter().zip(&closed).any(|(&was, &is)| was && !is);
        let keeps = |c: usize| !reopened && trips.routes[c].as_ref()
            .is_none_or(|r| r.roads.iter().all(|&e| !closed[e]));
        let (routes, searched) = py.detach(|| {
            let todo: Vec<usize> = (0..trips.routes.len()).filter(|&c| !keeps(c)).collect();
            let found: Vec<_> = todo.par_iter()
                .map_init(|| Search::new(self.out.len()),
                          |s, &c| self.journey(s, &closed, trips.start[c], &trips.via[c], trips.end[c]))
                .collect();
            let mut routes = trips.routes.clone();
            for (&c, r) in todo.iter().zip(found) { routes[c] = r; }
            (routes, todo.len())
        });
        Ok(Trips { start: trips.start.clone(), end: trips.end.clone(), via: trips.via.clone(),
                   closed, routes, searched })
    }

    /// Drive every car, second by second. Gives seconds per trip; -1 means it never arrived.
    /// `smart` marks the drivers who reroute around jams; leave it out for none.
    /// `stage_time` is how many seconds a matatu stops at each stage.
    #[pyo3(signature = (trips, depart, seconds, smart=vec![], stage_time=20))]
    fn drive(&self, py: Python<'_>, trips: &Trips, depart: Vec<usize>, seconds: usize,
             smart: Vec<bool>, stage_time: usize) -> PyResult<Vec<f64>> {
        self.check(trips, &depart, &smart)?;
        Ok(py.detach(|| self.simulate(trips, &depart, seconds, &smart, stage_time, |_, _, _, _| {})))
    }

    /// Same as `drive`, but also records where the cars are every `every` seconds.
    #[pyo3(signature = (trips, depart, seconds, every, smart=vec![], stage_time=20))]
    fn film(&self, py: Python<'_>, trips: &Trips, depart: Vec<usize>, seconds: usize,
            every: usize, smart: Vec<bool>, stage_time: usize) -> PyResult<(Vec<f64>, Vec<Frame>)> {
        self.check(trips, &depart, &smart)?;
        if every == 0 {
            return Err(PyValueError::new_err("every must be at least 1 second"));
        }
        Ok(py.detach(|| {
            let mut frames = Vec::new();
            let times = self.simulate(trips, &depart, seconds, &smart, stage_time, |now, active, count, routes| {
                if now % every != 0 { return; }
                let mut frame: Frame = Default::default();
                for &(c, step, pos) in active {
                    let e = routes[c].as_ref().unwrap().roads[step];
                    frame.0.push(e);
                    frame.1.push(pos / self.length[e]);
                    let waiting = pos >= self.length[e];
                    frame.2.push(if waiting { 0.0 } else { self.pace(e, count[e] - 1.0) });
                    frame.3.push(c);
                }
                frames.push(frame);
            });
            (times, frames)
        }))
    }
}

#[pymodule]
fn nairobi_traffic(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<City>()?;
    m.add_class::<Trips>()?;
    Ok(())
}
