//! Traffic lights and roundabouts: who has to wait at the end of a road.

use pyo3::prelude::*;

/// Seconds between two cars that leave from the same lane.
const CAR_GAP: f64 = 2.0;
/// To drive onto a roundabout you need this many seconds before the next car on it comes past.
const ROUNDABOUT_GAP: f64 = 4.0;

/// The rules at the end of every road, worked out by Python (see `nairobi_traffic.junctions`).
#[pyclass(frozen, get_all)]
pub struct Junctions {
    /// Seconds from one green light to the next. 0 = no light here.
    pub cycle: Vec<usize>,
    /// It is green from this second of the cycle until that one.
    pub green: Vec<(usize, usize)>,
    /// The roads on a roundabout whose cars go before the cars from this road.
    pub first: Vec<Vec<usize>>,
}

/// Watches the end of every road during the day. Without rules, everyone may always go.
pub struct Gates<'a> {
    rules: Option<&'a Junctions>,
    lanes: &'a [f64],
    /// When the next car can leave each road that has a rule.
    ready: Vec<f64>,
    /// Until when a car on this piece of a roundabout is too close to go in front of it.
    busy: Vec<usize>,
    /// Is this a piece of a roundabout that others wait for?
    watched: Vec<bool>,
}

impl<'a> Gates<'a> {
    pub fn new(rules: Option<&'a Junctions>, lanes: &'a [f64]) -> Self {
        let mut watched = vec![false; lanes.len()];
        for &e in rules.iter().flat_map(|r| r.first.iter().flatten()) { watched[e] = true; }
        Gates { rules, lanes, ready: vec![0.0; lanes.len()], busy: vec![0; lanes.len()], watched }
    }

    /// May the next car leave road `e` now?
    pub fn open(&self, e: usize, now: usize) -> bool {
        let Some(rules) = self.rules else { return true };
        self.green(rules, e, now) && self.ready[e] < (now + 1) as f64
            && rules.first[e].iter().all(|&r| self.busy[r] <= now)
    }

    /// The same for cars in a ring of full roads, that all wait for each other. They do not give way,
    /// and after a whole cycle in which nobody could go, one of them goes through red. Without that,
    /// two lights that are never green together could hold a ring forever.
    pub fn open_in_ring(&self, e: usize, now: usize) -> bool {
        let Some(rules) = self.rules else { return true };
        let now_or_never = now as f64 >= self.ready[e] + rules.cycle[e] as f64;
        now_or_never || (self.green(rules, e, now) && self.ready[e] < (now + 1) as f64)
    }

    fn green(&self, rules: &Junctions, e: usize, now: usize) -> bool {
        let (cycle, (from, until)) = (rules.cycle[e], rules.green[e]);
        cycle == 0 || (from..until).contains(&(now % cycle))
    }

    /// A car leaves road `e`: the one behind it needs a moment.
    pub fn left(&mut self, e: usize, now: usize) {
        if self.rules.is_some_and(|r| r.cycle[e] > 0 || !r.first[e].is_empty()) {
            self.ready[e] = self.ready[e].max(now as f64) + CAR_GAP / self.lanes[e];
        }
    }

    /// A car drives on road `e`, with `metres` to go. If that is a roundabout, it can keep others out.
    pub fn driving(&mut self, e: usize, metres: f64, speed: f64, now: usize) {
        if self.watched[e] && metres <= speed * ROUNDABOUT_GAP {
            self.busy[e] = now + 2; // the rest of this second and the next one
        }
    }
}
