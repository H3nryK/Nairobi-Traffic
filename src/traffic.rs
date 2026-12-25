//! The day itself: every vehicle moves one second at a time.

use crate::city::{City, NO_ROAD};
use crate::junctions::{Gates, Junctions};
use crate::riders::{Boarding, Riders};
use crate::routing::{with_search, Route, Trips};
use pyo3::prelude::*;
use rayon::prelude::*;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};

// Smart drivers: a tenth of them look at the traffic every 30 seconds,
// so each one looks every 5 minutes.
const LOOK_EVERY: usize = 30;
const TURNS: usize = 10;

type Routes = Vec<Option<Arc<Route>>>;

/// A vehicle on the move. What it needs every second is in here, so we do not have to look it up
/// in its route: with thousands of cars that is most of the work.
#[derive(Clone, Copy)]
struct Car {
    /// Metres along the current road.
    pos: f64,
    /// Its number.
    id: usize,
    /// How many roads of its route it has finished.
    step: usize,
    /// The current road, and the one after it (`NO_ROAD` at the end of the route).
    road: usize,
    next: usize,
    /// Does a matatu stop at the end of the current road?
    stage: bool,
}

impl Car {
    fn new(id: usize, route: &Route) -> Self {
        let mut car = Car { pos: 0.0, id, step: 0, road: NO_ROAD, next: NO_ROAD, stage: false };
        car.go_to(0, route);
        car
    }

    /// Now on step `step` of this route.
    fn go_to(&mut self, step: usize, route: &Route) {
        self.step = step;
        self.road = route.roads.get(step).copied().unwrap_or(NO_ROAD);
        self.next = route.roads.get(step + 1).copied().unwrap_or(NO_ROAD);
        self.stage = route.stages.binary_search(&step).is_ok();
    }
}

/// A road during the day. All together for the same reason.
struct Road {
    length: f64,
    speed: f64,
    /// How many cars fit on it.
    room: f64,
    /// How many are on it now.
    count: f64,
}

impl Road {
    /// Share of full speed when shared with `others`. Fuller = slower, never below 10%.
    fn pace(&self, others: f64) -> f64 {
        (1.0 - others / self.room).max(0.1)
    }

    /// Can one more car enter?
    fn has_space(&self) -> bool {
        self.count + 1.0 <= self.room
    }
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
    pub stop: Option<&'a Stop>,
}

/// Python can set this from another thread to end a day that nobody needs any more.
#[pyclass(frozen)]
#[derive(Default)]
pub struct Stop(AtomicBool);

#[pymethods]
impl Stop {
    #[new]
    fn new() -> Self {
        Self::default()
    }

    fn set(&self) {
        self.0.store(true, Ordering::Relaxed);
    }

    pub fn is_set(&self) -> bool {
        self.0.load(Ordering::Relaxed)
    }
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
    /// Smart drivers compare the road ahead with the best route in current traffic.
    /// They switch only if it saves at least 1 minute and 10% of the time left.
    /// A matatu only looks as far as its next stage, so it never skips one.
    fn avoid_jams(&self, orders: &Orders, now: usize, state: &[Road], active: &mut [Car],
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
            .map(|e| (self.cost[e] as f64 / state[e].pace(state[e].count)) as u64).collect();

        let known = &*routes;
        let cars = &*active;
        let better: Vec<(usize, Arc<Route>)> = looking.par_iter()
            .map(|&i| {
                let car = cars[i];
                let old = known[car.id].as_ref()?;
                let ahead = &old.roads[car.step..]; // the current road comes first
                let next_stage = old.stages.iter().find(|&&s| s > car.step).map(|s| s - car.step);
                let (now_on, later) = ahead.split_at(next_stage.map_or(ahead.len(), |s| s + 1));
                let (corner, end) = (self.v[now_on[0]], self.v[now_on[now_on.len() - 1]]);
                let stay: u64 = now_on[1..].iter().map(|&e| live[e]).sum();
                let limit = stay.checked_sub(60_000)?.min(stay * 9 / 10); // slower than this is not worth it
                if self.at_least(corner, end) > limit { return None; }
                let found = with_search(|search| self.route(search, &trips.closed, &live, corner, end, limit))?;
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
            active[i].go_to(0, &route); // the new route starts on the current road
            routes[active[i].id] = Some(route);
        }
    }

    /// The front cars of a ring of full roads all roll forward together,
    /// so every road in it loses one car and gains one.
    #[allow(clippy::too_many_arguments)]
    fn free_rings(&self, rings: &mut Rings, waiting: &mut [Car], routes: &Routes, state: &[Road],
                  gates: &mut Gates, leave_at: &mut [usize], visits: &mut Vec<(u32, u32)>, now: usize) {
        let Rings { front, walk } = rings;
        let mut blocked = Vec::new();
        for (i, car) in waiting.iter().enumerate() {
            if front[car.road] != NO_ROAD || !gates.open_in_ring(car.road, now) { continue; }
            if !state[car.next].has_space() {
                front[car.road] = i;
                blocked.push(car.road);
            }
        }
        // Follow "is waiting for" from road to road. Meeting our own path again = a ring.
        let mut moving = Vec::new();
        for (id, &begin) in blocked.iter().enumerate() {
            let mut e = begin;
            while front[e] != NO_ROAD && walk[e] == NO_ROAD {
                walk[e] = id;
                e = waiting[front[e]].next;
            }
            if front[e] == NO_ROAD || walk[e] != id { continue; }
            let ring = e;
            loop {
                moving.push(front[e]);
                e = waiting[front[e]].next;
                if e == ring { break; }
            }
        }
        for i in moving {
            let car = &mut waiting[i];
            gates.left(car.road, now);
            visits.push((car.id as u32, car.next as u32));
            car.go_to(car.step + 1, routes[car.id].as_ref().unwrap());
            car.pos = 0.0;
            leave_at[car.id] = 0;
        }
        for e in blocked {
            front[e] = NO_ROAD;
            walk[e] = NO_ROAD;
        }
    }

    fn take_picture(&self, film: &mut Film, active: &[Car], state: &[Road]) {
        film.sizes.push(active.len() as u32);
        for car in active {
            let road = &state[car.road];
            let waiting = car.pos >= road.length;
            film.road.push(car.road as u32);
            film.along.push((car.pos / road.length) as f32);
            film.pace.push(if waiting { 0.0 } else { road.pace(road.count - 1.0) as f32 });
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
        let mut state: Vec<Road> = (0..roads)
            .map(|e| Road { length: self.length[e], speed: self.speed[e], room: self.room[e], count: 0.0 }).collect();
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

        for (now, leaving) in leaving.iter().enumerate() {
            if orders.stop.is_some_and(Stop::is_set) { break; }
            gates.tick(now);
            home.extend(leaving);
            home.retain(|&c| { // true = still waiting at home
                let Some(route) = &routes[c] else { return false };
                let Some(&e) = route.roads.first() else { trip_times[c] = 0.0; return false };
                if !trips.via[c].is_empty() { boarding.stop(c, self.u[e], now); }
                if !state[e].has_space() { return true; }
                state[e].count += 1.0;
                visits.push((c as u32, e as u32));
                active.push(Car::new(c, route));
                false
            });
            if !smart.is_empty() && now % LOOK_EVERY == 0 {
                self.avoid_jams(orders, now, &state, &mut active, &mut routes);
            }
            let mut set_off = 0; // how many stopped waiting this second
            for (i, &car) in active.iter().enumerate() {
                let (mut car, mut stuck) = (car, false);
                let road = &state[car.road];
                car.pos += road.speed * road.pace(road.count - 1.0); // everyone but me
                while car.road != NO_ROAD && car.pos >= state[car.road].length {
                    let length = state[car.road].length;
                    if stage_time > 0 && car.stage {
                        if leave_at[car.id] == 0 { leave_at[car.id] = now + 1 + stage_time; }
                        boarding.stop(car.id, self.v[car.road], now);
                        if now < leave_at[car.id] {
                            car.pos = length; // passengers getting on
                            break;
                        }
                    }
                    if car.next != NO_ROAD && (!gates.open(car.road, now) || !state[car.next].has_space()) {
                        car.pos = length; // red light, or next road full: wait at the end of this one
                        stuck = true;
                        break;
                    }
                    car.pos -= length;
                    state[car.road].count -= 1.0;
                    gates.left(car.road, now);
                    leave_at[car.id] = 0;
                    if car.next != NO_ROAD {
                        state[car.next].count += 1.0;
                        visits.push((car.id as u32, car.next as u32));
                    }
                    car.go_to(car.step + 1, routes[car.id].as_ref().unwrap());
                }
                if car.road == NO_ROAD {
                    trip_times[car.id] = (now + 1 - depart[car.id]) as f64;
                    boarding.finish(car.id, now + 1);
                } else if stuck {
                    blocked.push(car);
                } else {
                    let road = &state[car.road];
                    gates.driving(car.road, road.length - car.pos, road.speed, now);
                    if i < waiting { set_off += 1; }
                    moving.push(car);
                }
            }
            moving.rotate_left(set_off); // they are behind the cars that were already moving
            waiting = blocked.len();
            active.clear();
            active.append(&mut blocked);
            active.append(&mut moving);
            self.free_rings(&mut rings, &mut active[..waiting], &routes, &state, &mut gates, &mut leave_at, &mut visits, now);
            if orders.film_every > 0 && now % orders.film_every == 0 {
                self.take_picture(&mut film, &active, &state);
            }
            if active.is_empty() && home.is_empty() && now >= last { break; } // everyone is home
        }
        Day { trip_times, boarded: boarding.boarded, arrived: boarding.arrived, film, visits }
    }
}
