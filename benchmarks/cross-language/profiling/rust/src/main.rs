use std::cmp::Ordering;
use std::fs;
use std::hint::black_box;
use std::path::PathBuf;
use std::time::Instant;

const BMDS_MAGIC: &[u8; 8] = b"BMDS0001";
const BMSCR_MAGIC: &[u8; 8] = b"BMSCR001";
const FNV1A_OFFSET: u64 = 14695981039346656037;
const FNV1A_PRIME: u64 = 1099511628211;

#[inline]
fn fnv_u64(h: u64, x: u64) -> u64 {
    (h ^ x).wrapping_mul(FNV1A_PRIME)
}

#[inline]
fn fnv_f64(h: u64, x: f64) -> u64 {
    fnv_u64(h, x.to_bits())
}

#[derive(Clone, Copy)]
struct CompSum {
    hi: f64,
    lo: f64,
}

#[inline]
fn add_comp(s: CompSum, x: f64) -> CompSum {
    let t = s.hi + x;
    let c = if s.hi.abs() >= x.abs() {
        (s.hi - t) + x
    } else {
        (x - t) + s.hi
    };
    CompSum { hi: t, lo: s.lo + c }
}

fn read_u32_le(data: &[u8], off: usize) -> u32 {
    u32::from_le_bytes([data[off], data[off + 1], data[off + 2], data[off + 3]])
}

fn read_u64_le(data: &[u8], off: usize) -> u64 {
    u64::from_le_bytes([
        data[off], data[off + 1], data[off + 2], data[off + 3],
        data[off + 4], data[off + 5], data[off + 6], data[off + 7],
    ])
}

fn read_f64_le(data: &[u8], off: usize) -> f64 {
    f64::from_bits(read_u64_le(data, off))
}

struct Normalized {
    rows: usize,
    cols: usize,
    values: Vec<f64>,
    constant: Vec<u8>,
    weights: Vec<f64>,
}

fn read_and_normalize_bmds(path: &PathBuf) -> Normalized {
    let data = fs::read(path).expect("read bmds");
    assert!(data.len() >= 48 && &data[0..8] == BMDS_MAGIC, "bad bmds magic");
    assert_eq!(read_u32_le(&data, 8), 1);
    assert_eq!(read_u32_le(&data, 12), 1);
    let rows = read_u64_le(&data, 16) as usize;
    let cols = read_u64_le(&data, 24) as usize;
    let w_len = read_u64_le(&data, 32) as usize;
    let d_len = read_u64_le(&data, 40) as usize;
    let n_elems = rows * cols;
    let mut raw = Vec::with_capacity(n_elems);
    let mut off = 48;
    for i in 0..n_elems {
        raw.push(read_f64_le(&data, off + i * 8));
    }
    off += n_elems * 8;
    let mut weights = Vec::with_capacity(w_len);
    for i in 0..w_len {
        weights.push(read_f64_le(&data, off + i * 8));
    }
    off += w_len * 8;
    let dirs = &data[off..off + d_len];

    let mut out = vec![0.0f64; n_elems];
    let mut constant = vec![0u8; cols];
    for j in 0..cols {
        let mut lo = raw[j];
        let mut hi = lo;
        for i in 1..rows {
            let x = raw[i * cols + j];
            if x < lo { lo = x; }
            if x > hi { hi = x; }
        }
        if hi == lo {
            constant[j] = 1;
            continue;
        }
        let span = hi - lo;
        let is_cost = dirs[j] == 1;
        for i in 0..rows {
            let k = i * cols + j;
            let x = raw[k];
            out[k] = if is_cost { (hi - x) / span } else { (x - lo) / span };
        }
    }
    Normalized { rows, cols, values: out, constant, weights }
}

fn read_bmscr(path: &PathBuf) -> Vec<f64> {
    let data = fs::read(path).expect("read bmscr");
    assert!(data.len() >= 16 && &data[0..8] == BMSCR_MAGIC, "bad bmscr magic");
    let n = read_u64_le(&data, 8) as usize;
    assert_eq!(data.len(), 16 + n * 8, "truncated bmscr");
    let mut out = Vec::with_capacity(n);
    for i in 0..n {
        out.push(read_f64_le(&data, 16 + i * 8));
    }
    out
}

fn topsis_checksum(rows: usize, cols: usize, w: &[f64], dp: &[f64], dm: &[f64], sc: &[f64], rk: &[u64]) -> u64 {
    let mut h = FNV1A_OFFSET;
    h = fnv_u64(h, 248);
    h = fnv_u64(h, rows as u64);
    h = fnv_u64(h, cols as u64);
    for &v in w { h = fnv_f64(h, v); }
    for &v in dp { h = fnv_f64(h, v); }
    for &v in dm { h = fnv_f64(h, v); }
    for &v in sc { h = fnv_f64(h, v); }
    for &r in rk { h = fnv_u64(h, r); }
    h
}

fn topsis_full_uninstrumented(z: &Normalized) -> (Vec<f64>, Vec<f64>, Vec<f64>, Vec<f64>, Vec<u64>) {
    let rows = z.rows;
    let cols = z.cols;
    // Phase A: bounds validation (matches BloodModel validated API)
    let mut lo = vec![1.0f64; cols];
    let mut hi = vec![0.0f64; cols];
    for i in 0..rows {
        let base = i * cols;
        for j in 0..cols {
            let x = z.values[base + j];
            assert!(x.is_finite() && x >= 0.0 && x <= 1.0);
            if x < lo[j] { lo[j] = x; }
            if x > hi[j] { hi[j] = x; }
        }
    }
    for j in 0..cols {
        assert_eq!(z.constant[j] != 0, lo[j] == hi[j]);
    }
    // Phase B: effective weights
    let mut peak = 0.0f64;
    for j in 0..cols {
        let wt = z.weights[j];
        assert!(wt.is_finite() && wt >= 0.0);
        if z.constant[j] == 0 && wt > peak { peak = wt; }
    }
    assert!(peak > 0.0);
    let mut w = vec![0.0f64; cols];
    let mut acc = CompSum { hi: 0.0, lo: 0.0 };
    for j in 0..cols {
        if z.constant[j] == 0 {
            let sc = z.weights[j] / peak;
            w[j] = sc;
            acc = add_comp(acc, sc);
        }
    }
    let total = acc.hi + acc.lo;
    for v in &mut w { *v /= total; }
    // Phase C: distances + scores
    let tiny = f64::from_bits(2580562586483294208u64);
    let up = f64::from_bits(7309342195222315008u64);
    let down = f64::from_bits(1905022642377719808u64);
    let mut d_plus = Vec::with_capacity(rows);
    let mut d_minus = Vec::with_capacity(rows);
    let mut scores = Vec::with_capacity(rows);
    for i in 0..rows {
        let base = i * cols;
        let mut peak_p = 0.0f64;
        let mut peak_m = 0.0f64;
        let mut sp = CompSum { hi: 0.0, lo: 0.0 };
        let mut sm = CompSum { hi: 0.0, lo: 0.0 };
        for j in 0..cols {
            let x = z.values[base + j];
            let tp = w[j] * (hi[j] - x);
            let tm = w[j] * (x - lo[j]);
            if tp > peak_p { peak_p = tp; }
            if tm > peak_m { peak_m = tm; }
            sp = add_comp(sp, tp * tp);
            sm = add_comp(sm, tm * tm);
        }
        let dp = if peak_p == 0.0 { 0.0 } else if peak_p < tiny {
            let mut a = CompSum { hi: 0.0, lo: 0.0 };
            for j in 0..cols { let t = w[j] * (hi[j] - z.values[base + j]) * up; a = add_comp(a, t * t); }
            (a.hi + a.lo).sqrt() * down
        } else { (sp.hi + sp.lo).sqrt() };
        let dm = if peak_m == 0.0 { 0.0 } else if peak_m < tiny {
            let mut a = CompSum { hi: 0.0, lo: 0.0 };
            for j in 0..cols { let t = w[j] * (z.values[base + j] - lo[j]) * up; a = add_comp(a, t * t); }
            (a.hi + a.lo).sqrt() * down
        } else { (sm.hi + sm.lo).sqrt() };
        let denom = dp + dm;
        assert!(denom > 0.0 && denom.is_finite());
        d_plus.push(dp);
        d_minus.push(dm);
        scores.push(dm / denom);
    }
    // Phase D: index alloc + init
    let mut order = Vec::with_capacity(rows);
    for i in 0..rows { order.push(i as u64); }
    // Phase E: sort_by descending
    order.sort_by(|&a, &b| {
        let sa = scores[a as usize];
        let sb = scores[b as usize];
        if sa > sb { Ordering::Less } else if sa < sb { Ordering::Greater } else { Ordering::Equal }
    });
    // Phase F: ranks alloc + tie scan + fill
    let mut ranks = vec![0u64; rows];
    let mut leader = 0usize;
    for k in 0..rows {
        if scores[order[leader] as usize] - scores[order[k] as usize] > 1e-12 {
            leader = k;
        }
        ranks[order[k] as usize] = (leader + 1) as u64;
    }
    (w, d_plus, d_minus, scores, ranks)
}

fn topsis_phased(z: &Normalized) -> ([u64; 7], u64, u64) {
    let rows = z.rows;
    let cols = z.cols;
    let t_a0 = Instant::now();
    let mut lo = vec![1.0f64; cols];
    let mut hi = vec![0.0f64; cols];
    for i in 0..rows {
        let base = i * cols;
        for j in 0..cols {
            let x = z.values[base + j];
            assert!(x.is_finite() && x >= 0.0 && x <= 1.0);
            if x < lo[j] { lo[j] = x; }
            if x > hi[j] { hi[j] = x; }
        }
    }
    for j in 0..cols {
        assert_eq!(z.constant[j] != 0, lo[j] == hi[j]);
    }
    let dt_a = t_a0.elapsed().as_nanos() as u64;

    let t_b0 = Instant::now();
    let mut peak = 0.0f64;
    for j in 0..cols {
        let wt = z.weights[j];
        assert!(wt.is_finite() && wt >= 0.0);
        if z.constant[j] == 0 && wt > peak { peak = wt; }
    }
    assert!(peak > 0.0);
    let mut w = vec![0.0f64; cols];
    let mut acc = CompSum { hi: 0.0, lo: 0.0 };
    for j in 0..cols {
        if z.constant[j] == 0 {
            let sc = z.weights[j] / peak;
            w[j] = sc;
            acc = add_comp(acc, sc);
        }
    }
    let total = acc.hi + acc.lo;
    for v in &mut w { *v /= total; }
    let dt_b = t_b0.elapsed().as_nanos() as u64;

    let t_c0 = Instant::now();
    let tiny = f64::from_bits(2580562586483294208u64);
    let up = f64::from_bits(7309342195222315008u64);
    let down = f64::from_bits(1905022642377719808u64);
    let mut d_plus = Vec::with_capacity(rows);
    let mut d_minus = Vec::with_capacity(rows);
    let mut scores = Vec::with_capacity(rows);
    for i in 0..rows {
        let base = i * cols;
        let mut peak_p = 0.0f64;
        let mut peak_m = 0.0f64;
        let mut sp = CompSum { hi: 0.0, lo: 0.0 };
        let mut sm = CompSum { hi: 0.0, lo: 0.0 };
        for j in 0..cols {
            let x = z.values[base + j];
            let tp = w[j] * (hi[j] - x);
            let tm = w[j] * (x - lo[j]);
            if tp > peak_p { peak_p = tp; }
            if tm > peak_m { peak_m = tm; }
            sp = add_comp(sp, tp * tp);
            sm = add_comp(sm, tm * tm);
        }
        let dp = if peak_p == 0.0 { 0.0 } else if peak_p < tiny {
            let mut a = CompSum { hi: 0.0, lo: 0.0 };
            for j in 0..cols { let t = w[j] * (hi[j] - z.values[base + j]) * up; a = add_comp(a, t * t); }
            (a.hi + a.lo).sqrt() * down
        } else { (sp.hi + sp.lo).sqrt() };
        let dm = if peak_m == 0.0 { 0.0 } else if peak_m < tiny {
            let mut a = CompSum { hi: 0.0, lo: 0.0 };
            for j in 0..cols { let t = w[j] * (z.values[base + j] - lo[j]) * up; a = add_comp(a, t * t); }
            (a.hi + a.lo).sqrt() * down
        } else { (sm.hi + sm.lo).sqrt() };
        let denom = dp + dm;
        assert!(denom > 0.0 && denom.is_finite());
        d_plus.push(dp);
        d_minus.push(dm);
        scores.push(dm / denom);
    }
    let dt_c = t_c0.elapsed().as_nanos() as u64;

    let t_d0 = Instant::now();
    let mut order = Vec::with_capacity(rows);
    for i in 0..rows { order.push(i as u64); }
    let dt_d = t_d0.elapsed().as_nanos() as u64;

    let t_e0 = Instant::now();
    order.sort_by(|&a, &b| {
        let sa = scores[a as usize];
        let sb = scores[b as usize];
        if sa > sb { Ordering::Less } else if sa < sb { Ordering::Greater } else { Ordering::Equal }
    });
    let dt_e = t_e0.elapsed().as_nanos() as u64;

    let t_f0 = Instant::now();
    let mut ranks = vec![0u64; rows];
    let mut leader = 0usize;
    for k in 0..rows {
        if scores[order[leader] as usize] - scores[order[k] as usize] > 1e-12 {
            leader = k;
        }
        ranks[order[k] as usize] = (leader + 1) as u64;
    }
    let dt_f = t_f0.elapsed().as_nanos() as u64;

    let t_g0 = Instant::now();
    let res = black_box((w, d_plus, d_minus, scores, ranks));
    let dt_g = t_g0.elapsed().as_nanos() as u64;

    let sink = black_box(res.3[0].to_bits() ^ res.4[0]);
    let cs = topsis_checksum(rows, cols, &res.0, &res.1, &res.2, &res.3, &res.4);
    ([dt_a, dt_b, dt_c, dt_d, dt_e, dt_f, dt_g], sink, cs)
}

#[derive(Clone, Copy)]
struct ScoreIdx {
    score: f64,
    idx: u64,
}

fn check_order_and_ranks(scores: &[f64], order: &[u64], ranks: &[u64]) -> (bool, bool, u64) {
    let n = scores.len();
    let mut mono = true;
    let mut seen = vec![false; n];
    let mut perm = order.len() == n;
    for k in 0..order.len() {
        let idx = order[k] as usize;
        if idx >= n || seen[idx] { perm = false; } else { seen[idx] = true; }
        if k > 0 && scores[order[k - 1] as usize] < scores[idx] { mono = false; }
    }
    let mut h = FNV1A_OFFSET;
    for &r in ranks { h = fnv_u64(h, r); }
    (mono, perm, h)
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let mut mode = String::new();
    let mut input = PathBuf::new();
    let mut variant = String::from("index");
    let mut warmup = 1usize;
    let mut batch = 1usize;
    let mut i = 1;
    while i < args.len() {
        match args[i].as_str() {
            "--mode" if i + 1 < args.len() => { mode = args[i + 1].clone(); i += 2; }
            "--input" if i + 1 < args.len() => { input = PathBuf::from(&args[i + 1]); i += 2; }
            "--variant" if i + 1 < args.len() => { variant = args[i + 1].clone(); i += 2; }
            "--warmup" if i + 1 < args.len() => { warmup = args[i + 1].parse().unwrap_or(1); i += 2; }
            "--batch" if i + 1 < args.len() => { batch = args[i + 1].parse().unwrap_or(1); i += 2; }
            _ => { i += 1; }
        }
    }

    if mode == "topsis-phases" {
        let z = read_and_normalize_bmds(&input);
        // Uninstrumented reference + checksum
        for _ in 0..warmup {
            let r = topsis_full_uninstrumented(black_box(&z));
            black_box(r);
        }
        let t_u0 = Instant::now();
        let u = topsis_full_uninstrumented(black_box(&z));
        let dt_uninst = t_u0.elapsed().as_nanos() as u64;
        let cs_uninst = topsis_checksum(z.rows, z.cols, &u.0, &u.1, &u.2, &u.3, &u.4);
        black_box(u);

        let (phases, sink, cs_phased) = topsis_phased(black_box(&z));
        assert_eq!(cs_uninst, cs_phased, "checksum mismatch between uninstrumented and phased");
        let sum_p: u64 = phases.iter().sum();
        println!(
            "{{\"impl\":\"rust_b\",\"mode\":\"topsis-phases\",\"rows\":{},\"cols\":{},\"uninstrumented_ns\":{dt_uninst},\"phase_a_bounds_ns\":{},\"phase_b_weights_ns\":{},\"phase_c_dist_scores_ns\":{},\"phase_d_index_alloc_ns\":{},\"phase_e_sort_ns\":{},\"phase_f_rank_fill_ns\":{},\"phase_g_result_ns\":{},\"phases_sum_ns\":{sum_p},\"checksum_u64\":\"{cs_phased:016x}\",\"sink_guard\":\"{sink:016x}\",\"status\":\"ok\"}}",
            z.rows, z.cols, phases[0], phases[1], phases[2], phases[3], phases[4], phases[5], phases[6]
        );
        return;
    }

    if mode == "rank-only" {
        let scores = read_bmscr(&input);
        let n = scores.len();
        for _ in 0..warmup {
            let mut order: Vec<u64> = (0..n as u64).collect();
            order.sort_by(|&a, &b| if scores[a as usize] > scores[b as usize] { Ordering::Less } else if scores[a as usize] < scores[b as usize] { Ordering::Greater } else { Ordering::Equal });
            black_box(order);
        }
        let t_d0 = Instant::now();
        let mut order = Vec::with_capacity(n);
        for k in 0..n { order.push(k as u64); }
        let dt_d = t_d0.elapsed().as_nanos() as u64;

        let t_e0 = Instant::now();
        order.sort_by(|&a, &b| {
            let sa = scores[a as usize];
            let sb = scores[b as usize];
            if sa > sb { Ordering::Less } else if sa < sb { Ordering::Greater } else { Ordering::Equal }
        });
        let dt_e = t_e0.elapsed().as_nanos() as u64;

        let t_f0 = Instant::now();
        let mut ranks = vec![0u64; n];
        let mut leader = 0usize;
        for k in 0..n {
            if scores[order[leader] as usize] - scores[order[k] as usize] > 1e-12 {
                leader = k;
            }
            ranks[order[k] as usize] = (leader + 1) as u64;
        }
        let dt_f = t_f0.elapsed().as_nanos() as u64;
        let (mono, perm, rhash) = check_order_and_ranks(&scores, &order, &ranks);
        let sink = black_box(ranks[0] ^ order[0]);
        println!(
            "{{\"impl\":\"rust_b\",\"mode\":\"rank-only\",\"n\":{n},\"phase_d_index_alloc_ns\":{dt_d},\"phase_e_sort_ns\":{dt_e},\"phase_f_rank_fill_ns\":{dt_f},\"total_ns\":{},\"monotonic_ok\":{mono},\"perm_ok\":{perm},\"rank_checksum_u64\":\"{rhash:016x}\",\"sink_guard\":\"{sink:016x}\",\"status\":\"ok\"}}",
            dt_d + dt_e + dt_f
        );
        return;
    }

    if mode == "sort-scaling" {
        let scores = read_bmscr(&input);
        let n = scores.len();
        let run_once = || -> (u64, u64, bool) {
            match variant.as_str() {
                "direct" => {
                    let mut xs = scores.clone();
                    let t0 = Instant::now();
                    xs.sort_by(|a, b| if a > b { Ordering::Less } else if a < b { Ordering::Greater } else { Ordering::Equal });
                    let dt = t0.elapsed().as_nanos() as u64;
                    let mut s1 = 0u64; let mut x1 = 0u64; let mut h1 = 0u64;
                    let mut s2 = 0u64; let mut x2 = 0u64; let mut h2 = 0u64;
                    let mut ok = xs.len() == n;
                    for k in 0..n {
                        if k > 0 && xs[k - 1] < xs[k] { ok = false; }
                        let b1 = scores[k].to_bits(); let b2 = xs[k].to_bits();
                        s1 = s1.wrapping_add(b1); x1 ^= b1; h1 = h1.wrapping_add(b1.wrapping_mul(b1 ^ 0x9e3779b97f4a7c15));
                        s2 = s2.wrapping_add(b2); x2 ^= b2; h2 = h2.wrapping_add(b2.wrapping_mul(b2 ^ 0x9e3779b97f4a7c15));
                    }
                    ok &= s1 == s2 && x1 == x2 && h1 == h2;
                    (dt, black_box(xs[0].to_bits() ^ xs[n - 1].to_bits()), ok)
                }
                "index" => {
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
                    for k in 0..n {
                        let idx = order[k] as usize;
                        if idx >= n || seen[idx] { ok = false; } else { seen[idx] = true; }
                        if k > 0 && scores[order[k - 1] as usize] < scores[idx] { ok = false; }
                    }
                    (dt, black_box(order[0] ^ order[n - 1]), ok)
                }
                "record" => {
                    let mut recs: Vec<ScoreIdx> = scores.iter().enumerate().map(|(k, &s)| ScoreIdx { score: s, idx: k as u64 }).collect();
                    let t0 = Instant::now();
                    recs.sort_by(|a, b| if a.score > b.score { Ordering::Less } else if a.score < b.score { Ordering::Greater } else { Ordering::Equal });
                    let dt = t0.elapsed().as_nanos() as u64;
                    let mut seen = vec![false; n];
                    let mut ok = recs.len() == n;
                    for k in 0..n {
                        let idx = recs[k].idx as usize;
                        if idx >= n || seen[idx] || scores[idx] != recs[k].score { ok = false; } else { seen[idx] = true; }
                        if k > 0 && recs[k - 1].score < recs[k].score { ok = false; }
                    }
                    (dt, black_box(recs[0].idx ^ recs[n - 1].idx), ok)
                }
                "rank_scan" => {
                    let mut order: Vec<u64> = (0..n as u64).collect();
                    order.sort_by(|&a, &b| {
                        let sa = scores[a as usize];
                        let sb = scores[b as usize];
                        if sa > sb { Ordering::Less } else if sa < sb { Ordering::Greater } else { Ordering::Equal }
                    });
                    let t0 = Instant::now();
                    let mut ranks = vec![0u64; n];
                    let mut leader = 0usize;
                    for k in 0..n {
                        if scores[order[leader] as usize] - scores[order[k] as usize] > 1e-12 {
                            leader = k;
                        }
                        ranks[order[k] as usize] = (leader + 1) as u64;
                    }
                    let dt = t0.elapsed().as_nanos() as u64;
                    let ok = ranks[order[0] as usize] == 1;
                    (dt, black_box(ranks[0] ^ ranks[n - 1]), ok)
                }
                _ => panic!("unknown variant: {variant}"),
            }
        };
        for _ in 0..warmup {
            let (_, s, _) = run_once();
            black_box(s);
        }
        let mut total_ns = 0u64;
        let mut sink = 0u64;
        let mut ok_all = true;
        for _ in 0..batch {
            let (dt, s, ok) = run_once();
            total_ns += dt;
            sink ^= s;
            ok_all &= ok;
        }
        println!(
            "{{\"impl\":\"rust_b\",\"mode\":\"sort-scaling\",\"variant\":\"{variant}\",\"n\":{n},\"batch\":{batch},\"total_ns\":{total_ns},\"per_iter_ns\":{:.3},\"ok\":{ok_all},\"sink_guard\":\"{sink:016x}\",\"status\":\"ok\"}}",
            total_ns as f64 / batch as f64
        );
        return;
    }

    panic!("unknown mode: {mode}");
}
