//! Traffic lights and roundabouts: who has to wait at the end of a road.

use pyo3::prelude::*;

/// Seconds between two cars that leave from the same lane.
const CAR_GAP: f64 = 2.0;
/// To drive onto a roundabout you need this many seconds before the next car on it comes past.
const ROUNDABOUT_GAP: f64 = 4.0;

/// Seconds between two turns when nobody goes, so the junction can clear.
const CLEAR: usize = 5;
/// A light that watches the traffic ends a turn when no car has come through for this many seconds.
const QUIET: usize = 4;

/// The rules at the end of every road, worked out by Python (see `nairobi_traffic.junctions`).
#[pyclass(frozen, get_all)]
pub struct Junctions {
    /// Which light (or officer) stands at the end of each road, and in which of its turns the road may go.
    pub light: Vec<Option<(usize, usize)>>,
    /// How many seconds every turn of every light lasts.
    pub turns: Vec<Vec<usize>>,
    /// Does the light watch the traffic? Then a turn can end early, and that is its longest time.
    pub adjusts: Vec<bool>,
    /// The roads on a roundabout whose cars go before the cars from this road.
    pub first: Vec<Vec<usize>>,
}

/// What a light is doing.
struct Light {
    turn: usize,
    /// When this turn begins. Until then the junction clears.
    begin: usize,
    /// When the last car came through.
    last: usize,
    /// For every turn, until when it counts that somebody is waiting for it.
    wanted: Vec<usize>,
}

/// Watches the end of every road during the day. Without rules, everyone may always go.
pub struct Gates<'a> {
    rules: Option<&'a Junctions>,
    lanes: &'a [f64],
    lights: Vec<Light>,
    /// When the next car can leave each road that has a rule.
    ready: Vec<f64>,
    /// Until when a car on this piece of a roundabout is too close to go in front of it.
    busy: Vec<usize>,
    /// Is this a piece of a roundabout that others wait for?
    watched: Vec<bool>,
    /// Is there a rule at the end of this road? Most have none, so this saves looking for it.
    ruled: Vec<bool>,
}

impl<'a> Gates<'a> {
    pub fn new(rules: Option<&'a Junctions>, lanes: &'a [f64]) -> Self {
        let mut watched = vec![false; lanes.len()];
        for &e in rules.iter().flat_map(|r| r.first.iter().flatten()) { watched[e] = true; }
        let lights = rules.iter().flat_map(|r| &r.turns)
            .map(|turns| Light { turn: 0, begin: 0, last: 0, wanted: vec![0; turns.len()] }).collect();
        let ruled = match rules {
            Some(r) => r.light.iter().zip(&r.first).map(|(light, first)| light.is_some() || !first.is_empty()).collect(),
            None => vec![false; lanes.len()],
        };
        Gates { rules, lanes, lights, ready: vec![0.0; lanes.len()], busy: vec![0; lanes.len()], watched, ruled }
    }

    /// A new second begins: is it time for the next turn anywhere?
    pub fn tick(&mut self, now: usize) {
        let Some(rules) = self.rules else { return };
        for ((light, turns), &adjusts) in self.lights.iter_mut().zip(&rules.turns).zip(&rules.adjusts) {
            let mut next = (light.turn + 1) % turns.len();
            let mut over = now >= light.begin + turns[light.turn];
            if adjusts {
                // Skip turns that nobody waits for. If that is all of them, it just stays green
                let waiting = (1..turns.len()).map(|n| (light.turn + n) % turns.len()).find(|&t| light.wanted[t] >= now);
                over = waiting.is_some() && (over || now >= light.begin.max(light.last) + QUIET);
                next = waiting.unwrap_or(next);
            }
            if over {
                light.turn = next;
                light.begin = now + CLEAR;
            }
        }
    }

    /// May the next car leave road `e` now? If the light is red, the light sees it waiting.
    pub fn open(&mut self, e: usize, now: usize) -> bool {
        let Some(rules) = self.rules.filter(|_| self.ruled[e]) else { return true };
        if !self.green(rules, e, now) {
            if let Some((light, turn)) = rules.light[e] { self.lights[light].wanted[turn] = now + 1; }
            return false;
        }
        self.ready[e] < (now + 1) as f64 && rules.first[e].iter().all(|&r| self.busy[r] <= now)
    }

    /// The same for cars in a ring of full roads, that all wait for each other. They do not give way,
    /// and after a whole round in which nobody could go, one of them goes through red. Without that,
    /// two lights that are never green together could hold a ring forever.
    pub fn open_in_ring(&self, e: usize, now: usize) -> bool {
        let Some(rules) = self.rules.filter(|_| self.ruled[e]) else { return true };
        let round: usize = rules.light[e].map_or(0, |(light, _)| rules.turns[light].iter().map(|t| t + CLEAR).sum());
        now as f64 >= self.ready[e] + round as f64
            || (self.green(rules, e, now) && self.ready[e] < (now + 1) as f64)
    }

    fn green(&self, rules: &Junctions, e: usize, now: usize) -> bool {
        rules.light[e].is_none_or(|(light, turn)| self.lights[light].turn == turn && now >= self.lights[light].begin)
    }

    /// A car leaves road `e`: the one behind it needs a moment.
    pub fn left(&mut self, e: usize, now: usize) {
        let Some(rules) = self.rules.filter(|_| self.ruled[e]) else { return };
        if let Some((light, _)) = rules.light[e] { self.lights[light].last = now; }
        self.ready[e] = self.ready[e].max(now as f64) + CAR_GAP / self.lanes[e];
    }

    /// A car drives on road `e`, with `metres` to go. If that is a roundabout, it can keep others out.
    pub fn driving(&mut self, e: usize, metres: f64, speed: f64, now: usize) {
        if self.watched[e] && metres <= speed * ROUNDABOUT_GAP {
            self.busy[e] = now + 2; // the rest of this second and the next one
        }
    }
}
