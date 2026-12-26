// Semantic Rust mirror of min_sort_repro.blood (zero deps, zero unsafe).
// Compile: rustc -O -C codegen-units=1 -C overflow-checks=false min_sort_repro.rs -o min_sort_repro_rs
use std::cmp::Ordering;
use std::hint::black_box;
use std::time::Instant;

fn splitmix64(state: &mut u64) -> u64 {
    *state = state.wrapping_add(0x9e3779b97f4a7c15);
    let mut z = *state;
    z = (z ^ (z >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
    z = (z ^ (z >> 27)).wrapping_mul(0x94d049bb133111eb);
    z ^ (z >> 31)
}

fn make_scores(n: usize, seed: u64) -> Vec<f64> {
    let mut scores = Vec::with_capacity(n);
    let mut st = seed;
    let inv = 1.0f64 / 9007199254740992.0f64;
    for _ in 0..n {
        let z = splitmix64(&mut st);
        scores.push((z >> 11) as f64 * inv);
    }
    scores
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let mut n: usize = 1_000_000;
    let seed: u64 = 2026122606;
    let mut warmup: usize = 1;
    let mut i = 1;
    while i < args.len() {
        match args[i].as_str() {
            "--n" if i + 1 < args.len() => { n = args[i + 1].parse().unwrap_or(1_000_000); i += 2; }
            "--warmup" if i + 1 < args.len() => { warmup = args[i + 1].parse().unwrap_or(1); i += 2; }
            _ => { i += 1; }
        }
    }
    let scores = make_scores(n, seed);
    let mut sink = 0u64;
    for _ in 0..warmup {
        let mut ord: Vec<u64> = (0..n as u64).collect();
        ord.sort_by(|&a, &b| {
            let sa = scores[a as usize];
            let sb = scores[b as usize];
            if sa > sb { Ordering::Less } else if sa < sb { Ordering::Greater } else { Ordering::Equal }
        });
        sink ^= black_box(ord[0]);
    }
    let mut order: Vec<u64> = (0..n as u64).collect();
    let t0 = Instant::now();
    order.sort_by(|&a, &b| {
        let sa = scores[a as usize];
        let sb = scores[b as usize];
        if sa > sb { Ordering::Less } else if sa < sb { Ordering::Greater } else { Ordering::Equal }
    });
    let dt = t0.elapsed().as_nanos() as u64;
    let mut seen = vec![false; n];
    let mut ok = order.len() == n;
    for k in 0..order.len() {
        let idx = order[k] as usize;
        if idx >= n || seen[idx] { ok = false; } else { seen[idx] = true; }
        if k > 0 && scores[order[k - 1] as usize] < scores[idx] { ok = false; }
    }
    black_box(sink);
    println!("{{\"lang\":\"rust\",\"n\":{n},\"sort_ns\":{dt},\"ok\":{ok},\"first_idx\":{},\"last_idx\":{}}}", order[0], order[n - 1]);
}
