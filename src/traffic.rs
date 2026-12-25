//! The day itself: every vehicle moves one second at a time.

use crate::city::{City, NO_ROAD};
use crate::junctions::{Gates, Junctions};
use crate::riders::{Boarding, Riders};
use crate::routing::{Route, Search, Trips};
use pyo3::prelude::*;
use rayon::prelude::*;
use std::sync::Arc;

// Smart drivers: a tenth of them look at the traffic every 30 seconds,
// so each one looks every 5 minutes.
const LOOK_EVERY: usize = 30;
const TURNS: usize = 10;

type Routes = Vec<Option<Arc<Route>>>;

/// A vehicle on the move.
#[derive(Clone, Copy)]
struct Car {
    /// Its number.
    id: usize,
    /// How many roads of its route it has finished.
    step: usize,
    /// Metres along the current road.
    pos: f64,
}

/// What Python asks for: who drives, and under which rules.
pub struct Orders<'a> {
    pub trips: &'a Trips,
    pub depart: &'a [usize],
    pub seconds: usize,
    /// Drivers who reroute around jams. May be empty for none.
    pub smart: &'a [bool],
    /// Seconds a matatu stands at each stage.
    pub stage_time: usize,
    pub riders: Option<&'a Riders>,
    /// Seconds between two pictures of the traffic. 0 = do not film.
    pub film_every: usize,
    pub junctions: Option<&'a Junctions>,
}

/// Where every vehicle was, picture by picture. Picture `i` has `sizes[i]` vehicles.
#[derive(Default)]
pub struct Film {
    pub sizes: Vec<u32>,
    pub road: Vec<u32>,
    /// How far along the road, from 0 to 1.
    pub along: Vec<f32>,
    /// Share of full speed; 0 = standing still.
    pub pace: Vec<f32>,
    pub vehicle: Vec<u32>,
}

/// The result of one simulated day.
#[pyclass(frozen)]
pub struct Day {
    /// Seconds each vehicle's trip took; -1 means it never arrived.
    #[pyo3(get)]
    pub trip_times: Vec<f64>,
    /// The second each passenger got on and got off; -1 means never.
    #[pyo3(get)]
    pub boarded: Vec<f64>,
    #[pyo3(get)]
    pub arrived: Vec<f64>,
    pub film: Film,
    /// Every road that every vehicle drove onto, as (vehicle, road).
    pub visits: Vec<(u32, u32)>,
}

/// Full roads can wait for each other in a ring (A for B, B for C, C for A), and then
/// nobody could ever move. This finds those rings. The lists are kept to be reused.
struct Rings {
    /// One car waiting at the end of each road to enter a full road.
    front: Vec<usize>,
    walk: Vec<usize>,
}

impl City {
    /// Share of full speed on a road shared with `others`. Fuller = slower, never below 10%.
    fn pace(&self, e: usize, others: f64) -> f64 {
        (1.0 - others / self.room[e]).max(0.1)
    }

    /// Can one more car enter this road?
    fn has_space(&self, e: usize, count: &[f64]) -> bool {
        count[e] + 1.0 <= self.room[e]
    }

    /// Smart drivers compare the road ahead with the best route in current traffic.
    /// They switch only if it saves at least 1 minute and 10% of the time left.
    /// A matatu only looks as far as its next stage, so it never skips one.
    fn avoid_jams(&self, orders: &Orders, now: usize, count: &[f64], active: &mut [Car],
                  routes: &mut Routes) {
        let (trips, turn) = (orders.trips, now / LOOK_EVERY % TURNS);
        let looking: Vec<usize> = (0..active.len())
            .filter(|&i| {
                let id = active[i].id;
                orders.smart[id] && id % TURNS == turn
            })
            .collect();
        if looking.is_empty() { return; }
        let live: Vec<u64> = (0..self.cost.len())
            .map(|e| (self.cost[e] as f64 / self.pace(e, count[e])) as u64).collect();

        let known = &*routes;
        let cars = &*active;
        let better: Vec<(usize, Arc<Route>)> = looking.par_iter()
            .map_init(|| Search::new(self.out.len()), |search, &i| {
                let car = cars[i];
                let old = known[car.id].as_ref()?;
                let ahead = &old.roads[car.step..]; // the current road comes first
                let next_stage = old.stages.iter().find(|&&s| s > car.step).map(|s| s - car.step);
                let (now_on, later) = ahead.split_at(next_stage.map_or(ahead.len(), |s| s + 1));
                let (corner, end) = (self.v[now_on[0]], self.v[now_on[now_on.len() - 1]]);
                let stay: u64 = now_on[1..].iter().map(|&e| live[e]).sum();
                let limit = stay.checked_sub(60_000)?.min(stay * 9 / 10); // slower than this is not worth it
                if self.at_least(corner, end) > limit { return None; }
                let found = self.route(search, &trips.closed, &live, corner, end, limit)?;
                let roads: Vec<usize> = now_on[..1].iter().chain(&found.roads).chain(later).copied().collect();
                // Stages further on move along with the new number of roads before them.
                let stages = old.stages.iter().filter(|&&s| s >= car.step).map(|&s| match s - car.step {
                    0 => 0,
                    s => s + 1 + found.roads.len() - now_on.len(),
                }).collect();
                Some((i, Arc::new(Route { roads, millis: found.millis, stages })))
            })
            .flatten().collect();
        for (i, route) in better {
            routes[active[i].id] = Some(route);
            active[i].step = 0; // the new route starts on the current road
        }
    }

    /// The front cars of a ring of full roads all roll forward together,
    /// so every road in it loses one car and gains one.
    #[allow(clippy::too_many_arguments)]
    fn free_rings(&self, rings: &mut Rings, active: &mut [Car], routes: &Routes, count: &[f64],
                  gates: &mut Gates, leave_at: &mut [usize], visits: &mut Vec<(u32, u32)>, now: usize) {
        let Rings { front, walk } = rings;
        let mut blocked = Vec::new();
        let next_road = |car: Car| routes[car.id].as_ref().unwrap().roads.get(car.step + 1).copied();
        for (i, &car) in active.iter().enumerate() {
            let e = routes[car.id].as_ref().unwrap().roads[car.step];
            if car.pos < self.length[e] || front[e] != NO_ROAD || now < leave_at[car.id] { continue; }
            if !gates.open_in_ring(e, now) { continue; }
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
            gates.left(routes[active[i].id].as_ref().unwrap().roads[active[i].step], now);
            visits.push((active[i].id as u32, next_road(active[i]).unwrap() as u32));
            active[i].step += 1;
            active[i].pos = 0.0;
            leave_at[active[i].id] = 0;
        }
        for e in blocked {
            front[e] = NO_ROAD;
            walk[e] = NO_ROAD;
        }
    }

    fn take_picture(&self, film: &mut Film, active: &[Car], routes: &Routes, count: &[f64]) {
        film.sizes.push(active.len() as u32);
        for car in active {
            let e = routes[car.id].as_ref().unwrap().roads[car.step];
            let waiting = car.pos >= self.length[e];
            film.road.push(e as u32);
            film.along.push((car.pos / self.length[e]) as f32);
            film.pace.push(if waiting { 0.0 } else { self.pace(e, count[e] - 1.0) as f32 });
            film.vehicle.push(car.id as u32);
        }
    }

    /// Run the whole day.
    pub fn simulate(&self, orders: &Orders) -> Day {
        let Orders { trips, depart, seconds, smart, stage_time, .. } = *orders;
        let (vehicles, roads) = (depart.len(), self.u.len());
        let mut routes = trips.routes.clone(); // smart drivers may change theirs
        let mut leaving = vec![Vec::new(); seconds];
        for (c, &d) in depart.iter().enumerate() {
            if d < seconds { leaving[d].push(c); }
        }
        let last = depart.iter().copied().max().unwrap_or(0);
        let mut trip_times = vec![-1.0; vehicles];
        let mut count = vec![0.0f64; roads];
        let mut leave_at = vec![0usize; vehicles]; // when a matatu leaves its stage; 0 = not at one
        let mut rings = Rings { front: vec![NO_ROAD; roads], walk: vec![NO_ROAD; roads] };
        let mut boarding = Boarding::new(orders.riders, vehicles);
        let mut gates = Gates::new(orders.junctions, &self.lanes);
        let mut film = Film::default();
        let mut visits = Vec::new();
        let mut home: Vec<usize> = Vec::new(); // cars waiting to pull out
        // On the road. First the cars waiting for space on their next road, longest wait first,
        // so queues are first come, first served. Then the ones that are moving.
        let mut active: Vec<Car> = Vec::new();
        let mut waiting = 0;
        let (mut blocked, mut moving) = (Vec::new(), Vec::new());

        for now in 0..seconds {
            gates.tick(now);
            home.extend(&leaving[now]);
            home.retain(|&c| { // true = still waiting at home
                let Some(r) = &routes[c] else { return false };
                let Some(&e) = r.roads.first() else { trip_times[c] = 0.0; return false };
                if !trips.via[c].is_empty() { boarding.stop(c, self.u[e], now); }
                if !self.has_space(e, &count) { return true; }
                count[e] += 1.0;
                visits.push((c as u32, e as u32));
                active.push(Car { id: c, step: 0, pos: 0.0 });
                false
            });
            if !smart.is_empty() && now % LOOK_EVERY == 0 {
                self.avoid_jams(orders, now, &count, &mut active, &mut routes);
            }
            let mut set_off = 0; // how many stopped waiting this second
            for (i, &Car { id: c, mut step, mut pos }) in active.iter().enumerate() {
                let mut stuck = false;
                let route = routes[c].as_ref().unwrap();
                let r = &route.roads;
                let e = r[step];
                pos += self.speed[e] * self.pace(e, count[e] - 1.0); // everyone but me
                while step < r.len() && pos >= self.length[r[step]] {
                    if stage_time > 0 && route.stages.binary_search(&step).is_ok() {
                        if leave_at[c] == 0 { leave_at[c] = now + 1 + stage_time; }
                        boarding.stop(c, self.v[r[step]], now);
                        if now < leave_at[c] {
                            pos = self.length[r[step]]; // passengers getting on
                            break;
                        }
                    }
                    let next = r.get(step + 1);
                    if next.is_some_and(|&n| !gates.open(r[step], now) || !self.has_space(n, &count)) {
                        pos = self.length[r[step]]; // red light, or next road full: wait at the end of this one
                        stuck = true;
                        break;
                    }
                    pos -= self.length[r[step]];
                    count[r[step]] -= 1.0;
                    gates.left(r[step], now);
                    step += 1;
                    leave_at[c] = 0;
                    if let Some(&n) = next {
                        count[n] += 1.0;
                        visits.push((c as u32, n as u32));
                    }
                }
                if step == r.len() {
                    trip_times[c] = (now + 1 - depart[c]) as f64;
                    boarding.finish(c, now + 1);
                } else if stuck {
                    blocked.push(Car { id: c, step, pos });
                } else {
                    gates.driving(r[step], self.length[r[step]] - pos, self.speed[r[step]], now);
                    if i < waiting { set_off += 1; }
                    moving.push(Car { id: c, step, pos });
                }
            }
            moving.rotate_left(set_off); // they are behind the cars that were already moving
            waiting = blocked.len();
            active.clear();
            active.append(&mut blocked);
            active.append(&mut moving);
            self.free_rings(&mut rings, &mut active, &routes, &count, &mut gates, &mut leave_at, &mut visits, now);
            if orders.film_every > 0 && now % orders.film_every == 0 {
                self.take_picture(&mut film, &active, &routes, &count);
            }
            if active.is_empty() && home.is_empty() && now >= last { break; } // everyone is home
        }
        Day { trip_times, boarded: boarding.boarded, arrived: boarding.arrived, film, visits }
    }
}
