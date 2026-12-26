use std::cmp::Ordering;
use std::fs;
use std::io::Write;
use std::path::PathBuf;

const BMDS_MAGIC: &[u8; 8] = b"BMDS0001";
const BMDS_HEADER_SIZE: usize = 48;
const BMOUT_MAGIC: &[u8; 8] = b"BMOUT001";
const FORMAT_VERSION: u32 = 1;
const FLAG_LE_F64_ROW_MAJOR: u32 = 1;

const FLAG_NORMALIZED: u32 = 0x01;
const FLAG_CONSTANT_MASK: u32 = 0x02;
const FLAG_ENTROPY: u32 = 0x04;
const FLAG_WEIGHTS: u32 = 0x08;
const FLAG_D_PLUS: u32 = 0x10;
const FLAG_D_MINUS: u32 = 0x20;
const FLAG_SCORES: u32 = 0x40;
const FLAG_RANKS: u32 = 0x80;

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

#[inline]
fn divergence_term(t: f64, u: f64) -> f64 {
    if t == 0.0 {
        return 1.0;
    }
    if u.abs() < 0.05 {
        let poly = 1.0 / 2.0
            + u * (-1.0 / 6.0
                + u * (1.0 / 12.0
                    + u * (-1.0 / 20.0
                        + u * (1.0 / 30.0
                            + u * (-1.0 / 42.0
                                + u * (1.0 / 56.0
                                    + u * (-1.0 / 72.0
                                        + u * (1.0 / 90.0
                                            + u * (-1.0 / 110.0 + u / 132.0)))))))));
        return u * u * poly;
    }
    if (0.5..=1.5).contains(&t) {
        return t * u.ln_1p() - u;
    }
    t * t.ln() - u
}

#[inline]
fn column_pow2_scale(hi: f64) -> f64 {
    if hi < 1e-200 {
        f64::from_bits(8210062120696414208u64) // 2^800
    } else if hi < 1e-100 {
        f64::from_bits(6408622269748215808u64) // 2^400
    } else {
        1.0
    }
}

struct RunErr {
    category: &'static str,
    message: String,
}

impl RunErr {
    fn new(category: &'static str, message: impl Into<String>) -> Self {
        Self {
            category,
            message: message.into(),
        }
    }
}

struct BmdsData {
    rows: usize,
    cols: usize,
    values: Vec<f64>,
    weights: Vec<f64>,
    dirs: Vec<u8>,
    bytes_read: usize,
    input_fnv: u64,
}

fn read_u32_le(data: &[u8], off: usize) -> u32 {
    u32::from_le_bytes([data[off], data[off + 1], data[off + 2], data[off + 3]])
}

fn read_u64_le(data: &[u8], off: usize) -> u64 {
    u64::from_le_bytes([
        data[off],
        data[off + 1],
        data[off + 2],
        data[off + 3],
        data[off + 4],
        data[off + 5],
        data[off + 6],
        data[off + 7],
    ])
}

fn read_f64_le(data: &[u8], off: usize) -> f64 {
    f64::from_bits(read_u64_le(data, off))
}

fn read_bmds(path: &PathBuf) -> Result<BmdsData, RunErr> {
    let data = fs::read(path).map_err(|e| RunErr::new("IoError", e.to_string()))?;
    if data.len() < BMDS_HEADER_SIZE {
        return Err(RunErr::new("FormatError", "Truncated BMDS0001 header"));
    }
    if &data[0..8] != BMDS_MAGIC {
        return Err(RunErr::new("FormatError", "Invalid BMDS0001 magic"));
    }
    let version = read_u32_le(&data, 8);
    let flags = read_u32_le(&data, 12);
    if version != FORMAT_VERSION || flags != FLAG_LE_F64_ROW_MAJOR {
        return Err(RunErr::new("FormatError", "Unsupported BMDS0001 version or flags"));
    }
    let rows_u64 = read_u64_le(&data, 16);
    let cols_u64 = read_u64_le(&data, 24);
    let w_len_u64 = read_u64_le(&data, 32);
    let d_len_u64 = read_u64_le(&data, 40);
    if rows_u64 > (1u64 << 32) || cols_u64 > (1u64 << 32) {
        return Err(RunErr::new("ShapeMismatch", "Implausible dimensions"));
    }
    let rows = usize::try_from(rows_u64).map_err(|_| RunErr::new("ShapeMismatch", "rows overflow"))?;
    let cols = usize::try_from(cols_u64).map_err(|_| RunErr::new("ShapeMismatch", "cols overflow"))?;
    let w_len = usize::try_from(w_len_u64).map_err(|_| RunErr::new("ShapeMismatch", "w_len overflow"))?;
    let d_len = usize::try_from(d_len_u64).map_err(|_| RunErr::new("ShapeMismatch", "d_len overflow"))?;
    let n_elems = rows
        .checked_mul(cols)
        .ok_or_else(|| RunErr::new("ShapeMismatch", "rows * cols overflow"))?;
    let expected = BMDS_HEADER_SIZE
        .checked_add(
            n_elems
                .checked_add(w_len)
                .and_then(|x| x.checked_mul(8))
                .ok_or_else(|| RunErr::new("ShapeMismatch", "payload size overflow"))?,
        )
        .and_then(|x| x.checked_add(d_len))
        .ok_or_else(|| RunErr::new("ShapeMismatch", "file size overflow"))?;
    if data.len() != expected {
        return Err(RunErr::new(
            "ShapeMismatch",
            format!("File size {} != expected {}", data.len(), expected),
        ));
    }
    if rows < 2 {
        return Err(RunErr::new("TooFewRows", "rows < 2"));
    }
    if cols == 0 {
        return Err(RunErr::new("NoColumns", "cols == 0"));
    }
    if d_len != cols {
        return Err(RunErr::new("DirectionMismatch", "directions_len != cols"));
    }
    if w_len != cols {
        return Err(RunErr::new("InvalidWeights", "weights_len != cols"));
    }

    let mut off = BMDS_HEADER_SIZE;
    let mut values = Vec::with_capacity(n_elems);
    let mut input_fnv = FNV1A_OFFSET;
    for i in 0..n_elems {
        let v = read_f64_le(&data, off + i * 8);
        if !v.is_finite() {
            return Err(RunErr::new(
                "NonFinite",
                format!("non-finite value at row={} col={}", i / cols, i % cols),
            ));
        }
        input_fnv = fnv_f64(input_fnv, v);
        values.push(v);
    }
    off += n_elems * 8;
    let mut weights = Vec::with_capacity(w_len);
    for i in 0..w_len {
        weights.push(read_f64_le(&data, off + i * 8));
    }
    off += w_len * 8;
    let dirs = data[off..off + d_len].to_vec();
    if dirs.iter().any(|&b| b != 0 && b != 1) {
        return Err(RunErr::new("FormatError", "Invalid direction byte"));
    }
    Ok(BmdsData {
        rows,
        cols,
        values,
        weights,
        dirs,
        bytes_read: data.len(),
        input_fnv,
    })
}

struct Normalized {
    values: Vec<f64>,
    constant: Vec<u8>,
    lo: Vec<f64>,
    hi: Vec<f64>,
}

fn normalize(rows: usize, cols: usize, values: &[f64], dirs: &[u8]) -> Result<Normalized, RunErr> {
    let mut out = vec![0.0f64; rows * cols];
    let mut constant = vec![0u8; cols];
    let mut nlo = vec![0.0f64; cols];
    let mut nhi = vec![0.0f64; cols];
    let mut varying = false;

    for j in 0..cols {
        let mut lo = values[j];
        let mut hi = lo;
        for i in 1..rows {
            let x = values[i * cols + j];
            if x < lo {
                lo = x;
            }
            if x > hi {
                hi = x;
            }
        }
        if hi == lo {
            constant[j] = 1;
            continue;
        }
        varying = true;
        let span = hi - lo;
        if !span.is_finite() {
            return Err(RunErr::new("RangeOverflow", format!("range overflow col={j}")));
        }
        let is_cost = dirs[j] == 1;
        let mut col_lo = 1.0f64;
        let mut col_hi = 0.0f64;
        for i in 0..rows {
            let k = i * cols + j;
            let x = values[k];
            let v = if is_cost { (hi - x) / span } else { (x - lo) / span };
            out[k] = v;
            if v < col_lo {
                col_lo = v;
            }
            if v > col_hi {
                col_hi = v;
            }
        }
        nlo[j] = col_lo;
        nhi[j] = col_hi;
    }
    if !varying {
        return Err(RunErr::new("NoVariation", "all columns are constant"));
    }
    Ok(Normalized {
        values: out,
        constant,
        lo: nlo,
        hi: nhi,
    })
}

fn entropy_weights_track_a(rows: usize, cols: usize, z: &Normalized) -> Result<(Vec<f64>, Vec<f64>), RunErr> {
    let ln_n = (rows as f64).ln();
    let mut entropy = vec![1.0f64; cols];
    let mut weights = vec![0.0f64; cols];
    let mut peak = 0.0f64;

    for j in 0..cols {
        if z.constant[j] != 0 {
            continue;
        }
        let mut col_sum = 0.0f64;
        for i in 0..rows {
            col_sum += z.values[i * cols + j];
        }
        if col_sum <= 0.0 || !col_sum.is_finite() {
            return Err(RunErr::new("NumericFailure", format!("invalid sum col={j}")));
        }
        let mut h_sum = 0.0f64;
        for i in 0..rows {
            let x = z.values[i * cols + j];
            if x > 0.0 {
                let p = x / col_sum;
                h_sum += -p * p.ln();
            }
        }
        let h = (h_sum / ln_n).clamp(0.0, 1.0);
        let d = 1.0 - h;
        if !d.is_finite() || d < 0.0 || d > 1.0 + 1e-12 {
            return Err(RunErr::new("NumericFailure", format!("invalid divergence col={j}")));
        }
        let clamped_d = d.min(1.0);
        entropy[j] = h;
        weights[j] = clamped_d;
        if clamped_d > peak {
            peak = clamped_d;
        }
    }
    if peak <= 0.0 {
        return Err(RunErr::new("InvalidWeights", "all divergences are zero"));
    }
    let mut total = 0.0f64;
    for j in 0..cols {
        if z.constant[j] == 0 {
            let sc = weights[j] / peak;
            weights[j] = sc;
            total += sc;
        }
    }
    if total <= 0.0 || !total.is_finite() {
        return Err(RunErr::new("InvalidWeights", "invalid divergence total"));
    }
    for w in &mut weights {
        *w /= total;
    }
    Ok((entropy, weights))
}

fn entropy_weights_track_b(rows: usize, cols: usize, z: &Normalized) -> Result<(Vec<f64>, Vec<f64>), RunErr> {
    let n = rows as f64;
    let ln_n = n.ln();
    let scale = n * ln_n;
    let mut entropy = vec![1.0f64; cols];
    let mut weights = vec![0.0f64; cols];
    let mut peak = 0.0f64;

    for j in 0..cols {
        if z.constant[j] != 0 {
            continue;
        }
        let x_scale = column_pow2_scale(z.hi[j]);
        let mut sum_acc = CompSum { hi: 0.0, lo: 0.0 };
        for i in 0..rows {
            sum_acc = add_comp(sum_acc, z.values[i * cols + j] * x_scale);
        }
        let sum_hi = sum_acc.hi + sum_acc.lo;
        let sum_lo = (sum_acc.hi - sum_hi) + sum_acc.lo;
        let sum_val = sum_hi;
        if sum_val <= 0.0 || !sum_val.is_finite() {
            return Err(RunErr::new("NumericFailure", format!("invalid sum col={j}")));
        }
        let mut div_acc = CompSum { hi: 0.0, lo: 0.0 };
        for i in 0..rows {
            let s = z.values[i * cols + j] * x_scale;
            if s == 0.0 {
                div_acc = add_comp(div_acc, 1.0);
            } else {
                let p_hi = n * s;
                let p_lo = n.mul_add(s, -p_hi);
                let t = p_hi / sum_val;
                let u = ((p_hi - sum_hi) + (p_lo - sum_lo)) / sum_val;
                div_acc = add_comp(div_acc, divergence_term(t, u));
            }
        }
        let d = (div_acc.hi + div_acc.lo) / scale;
        if !d.is_finite() || d < 0.0 || d > 1.0 + 1e-12 {
            return Err(RunErr::new("NumericFailure", format!("invalid divergence col={j}")));
        }
        let clamped_d = d.min(1.0);
        weights[j] = clamped_d;
        if clamped_d > peak {
            peak = clamped_d;
        }
        if clamped_d <= 0.5 {
            entropy[j] = 1.0 - clamped_d;
        } else {
            let mut h_acc = CompSum { hi: 0.0, lo: 0.0 };
            for i in 0..rows {
                let s = z.values[i * cols + j] * x_scale;
                if s > 0.0 {
                    let p = s / sum_val;
                    let term = if p > 0.5 {
                        let q = ((s - sum_hi) - sum_lo) / sum_val;
                        -p * q.ln_1p()
                    } else {
                        -p * p.ln()
                    };
                    h_acc = add_comp(h_acc, term);
                }
            }
            entropy[j] = ((h_acc.hi + h_acc.lo) / ln_n).clamp(0.0, 1.0);
        }
    }
    if peak <= 0.0 {
        return Err(RunErr::new("InvalidWeights", "all divergences are zero"));
    }
    let mut total_acc = CompSum { hi: 0.0, lo: 0.0 };
    for j in 0..cols {
        if z.constant[j] == 0 {
            let sc = weights[j] / peak;
            weights[j] = sc;
            total_acc = add_comp(total_acc, sc);
        }
    }
    let total = total_acc.hi + total_acc.lo;
    if total <= 0.0 || !total.is_finite() {
        return Err(RunErr::new("InvalidWeights", "invalid divergence total"));
    }
    for w in &mut weights {
        *w /= total;
    }
    Ok((entropy, weights))
}

struct TopsisOut {
    weights: Vec<f64>,
    d_plus: Vec<f64>,
    d_minus: Vec<f64>,
    scores: Vec<f64>,
    ranks: Vec<u64>,
}

fn topsis(
    rows: usize,
    cols: usize,
    z: &Normalized,
    raw_weights: &[f64],
    track_b: bool,
) -> Result<TopsisOut, RunErr> {
    if raw_weights.len() != cols {
        return Err(RunErr::new("InvalidWeights", "weights length mismatch"));
    }
    let mut peak = 0.0f64;
    for j in 0..cols {
        let w = raw_weights[j];
        if !w.is_finite() || w < 0.0 {
            return Err(RunErr::new("InvalidWeights", "invalid weight"));
        }
        if z.constant[j] == 0 && w > peak {
            peak = w;
        }
    }
    if peak == 0.0 {
        return Err(RunErr::new("InvalidWeights", "all active weights are zero"));
    }
    let mut w = vec![0.0f64; cols];
    let mut sum_acc = CompSum { hi: 0.0, lo: 0.0 };
    let mut simple_sum = 0.0f64;
    for j in 0..cols {
        if z.constant[j] == 0 {
            let sc = raw_weights[j] / peak;
            w[j] = sc;
            if track_b {
                sum_acc = add_comp(sum_acc, sc);
            } else {
                simple_sum += sc;
            }
        }
    }
    let total = if track_b { sum_acc.hi + sum_acc.lo } else { simple_sum };
    for v in &mut w {
        *v /= total;
    }

    let tiny = f64::from_bits(2580562586483294208u64); // 2^-450
    let up = f64::from_bits(7309342195222315008u64); // 2^600
    let down = f64::from_bits(1905022642377719808u64); // 2^-600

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
            let tp = w[j] * (z.hi[j] - x);
            let tm = w[j] * (x - z.lo[j]);
            if tp > peak_p {
                peak_p = tp;
            }
            if tm > peak_m {
                peak_m = tm;
            }
            if track_b {
                sp = add_comp(sp, tp * tp);
                sm = add_comp(sm, tm * tm);
            } else {
                sp.hi += tp * tp;
                sm.hi += tm * tm;
            }
        }
        let dp = if peak_p == 0.0 {
            0.0
        } else if peak_p < tiny {
            let mut acc = CompSum { hi: 0.0, lo: 0.0 };
            for j in 0..cols {
                let t = w[j] * (z.hi[j] - z.values[base + j]) * up;
                acc = add_comp(acc, t * t);
            }
            (acc.hi + acc.lo).sqrt() * down
        } else {
            (sp.hi + sp.lo).sqrt()
        };
        let dm = if peak_m == 0.0 {
            0.0
        } else if peak_m < tiny {
            let mut acc = CompSum { hi: 0.0, lo: 0.0 };
            for j in 0..cols {
                let t = w[j] * (z.values[base + j] - z.lo[j]) * up;
                acc = add_comp(acc, t * t);
            }
            (acc.hi + acc.lo).sqrt() * down
        } else {
            (sm.hi + sm.lo).sqrt()
        };
        let denom = dp + dm;
        if denom <= 0.0 || !denom.is_finite() {
            return Err(RunErr::new("NumericFailure", format!("invalid denominator row={i}")));
        }
        d_plus.push(dp);
        d_minus.push(dm);
        scores.push(dm / denom);
    }

    let mut order: Vec<usize> = (0..rows).collect();
    order.sort_by(|&a, &b| {
        if scores[a] > scores[b] {
            Ordering::Less
        } else if scores[a] < scores[b] {
            Ordering::Greater
        } else {
            Ordering::Equal
        }
    });
    let mut ranks = vec![0u64; rows];
    let mut leader = 0usize;
    for k in 0..rows {
        if scores[order[leader]] - scores[order[k]] > 1e-12 {
            leader = k;
        }
        ranks[order[k]] = (leader + 1) as u64;
    }

    Ok(TopsisOut {
        weights: w,
        d_plus,
        d_minus,
        scores,
        ranks,
    })
}

fn write_bmout(
    path: &PathBuf,
    rows: usize,
    cols: usize,
    flags: u32,
    z: Option<&Normalized>,
    entropy: Option<&[f64]>,
    topsis_out: Option<&TopsisOut>,
    ew_weights: Option<&[f64]>,
) -> Result<u64, RunErr> {
    let mut h = FNV1A_OFFSET;
    h = fnv_u64(h, flags as u64);
    h = fnv_u64(h, rows as u64);
    h = fnv_u64(h, cols as u64);
    if flags & FLAG_NORMALIZED != 0 {
        for &v in &z.unwrap().values {
            h = fnv_f64(h, v);
        }
    }
    if flags & FLAG_ENTROPY != 0 {
        for &v in entropy.unwrap() {
            h = fnv_f64(h, v);
        }
    }
    if flags & FLAG_WEIGHTS != 0 {
        let ws = topsis_out.map(|t| t.weights.as_slice()).unwrap_or_else(|| ew_weights.unwrap());
        for &v in ws {
            h = fnv_f64(h, v);
        }
    }
    if flags & FLAG_D_PLUS != 0 {
        for &v in &topsis_out.unwrap().d_plus {
            h = fnv_f64(h, v);
        }
    }
    if flags & FLAG_D_MINUS != 0 {
        for &v in &topsis_out.unwrap().d_minus {
            h = fnv_f64(h, v);
        }
    }
    if flags & FLAG_SCORES != 0 {
        for &v in &topsis_out.unwrap().scores {
            h = fnv_f64(h, v);
        }
    }
    if flags & FLAG_RANKS != 0 {
        for &r in &topsis_out.unwrap().ranks {
            h = fnv_u64(h, r);
        }
    }
    if flags & FLAG_CONSTANT_MASK != 0 {
        for &c in &z.unwrap().constant {
            h = fnv_u64(h, c as u64);
        }
    }

    if let Some(parent) = path.parent() {
        if !parent.as_os_str().is_empty() {
            let _ = fs::create_dir_all(parent);
        }
    }
    let mut f = fs::File::create(path).map_err(|e| RunErr::new("IoError", e.to_string()))?;
    f.write_all(BMOUT_MAGIC).map_err(|e| RunErr::new("IoError", e.to_string()))?;
    f.write_all(&FORMAT_VERSION.to_le_bytes()).map_err(|e| RunErr::new("IoError", e.to_string()))?;
    f.write_all(&flags.to_le_bytes()).map_err(|e| RunErr::new("IoError", e.to_string()))?;
    f.write_all(&(rows as u64).to_le_bytes()).map_err(|e| RunErr::new("IoError", e.to_string()))?;
    f.write_all(&(cols as u64).to_le_bytes()).map_err(|e| RunErr::new("IoError", e.to_string()))?;
    f.write_all(&h.to_le_bytes()).map_err(|e| RunErr::new("IoError", e.to_string()))?;
    f.write_all(&0u64.to_le_bytes()).map_err(|e| RunErr::new("IoError", e.to_string()))?;
    f.write_all(&0u64.to_le_bytes()).map_err(|e| RunErr::new("IoError", e.to_string()))?;

    let write_f64s = |file: &mut fs::File, xs: &[f64]| -> Result<(), RunErr> {
        let mut buf = Vec::with_capacity(xs.len() * 8);
        for &x in xs {
            buf.extend_from_slice(&x.to_le_bytes());
        }
        file.write_all(&buf).map_err(|e| RunErr::new("IoError", e.to_string()))
    };

    if flags & FLAG_NORMALIZED != 0 {
        write_f64s(&mut f, &z.unwrap().values)?;
    }
    if flags & FLAG_ENTROPY != 0 {
        write_f64s(&mut f, entropy.unwrap())?;
    }
    if flags & FLAG_WEIGHTS != 0 {
        let ws = topsis_out.map(|t| t.weights.as_slice()).unwrap_or_else(|| ew_weights.unwrap());
        write_f64s(&mut f, ws)?;
    }
    if flags & FLAG_D_PLUS != 0 {
        write_f64s(&mut f, &topsis_out.unwrap().d_plus)?;
    }
    if flags & FLAG_D_MINUS != 0 {
        write_f64s(&mut f, &topsis_out.unwrap().d_minus)?;
    }
    if flags & FLAG_SCORES != 0 {
        write_f64s(&mut f, &topsis_out.unwrap().scores)?;
    }
    if flags & FLAG_RANKS != 0 {
        let rs = &topsis_out.unwrap().ranks;
        let mut buf = Vec::with_capacity(rs.len() * 8);
        for &r in rs {
            buf.extend_from_slice(&r.to_le_bytes());
        }
        f.write_all(&buf).map_err(|e| RunErr::new("IoError", e.to_string()))?;
    }
    if flags & FLAG_CONSTANT_MASK != 0 {
        f.write_all(&z.unwrap().constant).map_err(|e| RunErr::new("IoError", e.to_string()))?;
    }
    Ok(h)
}

fn json_escape(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c => out.push(c),
        }
    }
    out
}

fn compute_checksum(
    flags: u32,
    rows: usize,
    cols: usize,
    z: Option<&Normalized>,
    entropy: Option<&[f64]>,
    topsis_out: Option<&TopsisOut>,
    ew_weights: Option<&[f64]>,
) -> u64 {
    let mut h = FNV1A_OFFSET;
    h = fnv_u64(h, flags as u64);
    h = fnv_u64(h, rows as u64);
    h = fnv_u64(h, cols as u64);
    if flags & FLAG_NORMALIZED != 0 {
        for &v in &z.unwrap().values {
            h = fnv_f64(h, v);
        }
    }
    if flags & FLAG_ENTROPY != 0 {
        for &v in entropy.unwrap() {
            h = fnv_f64(h, v);
        }
    }
    if flags & FLAG_WEIGHTS != 0 {
        let ws = topsis_out.map(|t| t.weights.as_slice()).unwrap_or_else(|| ew_weights.unwrap());
        for &v in ws {
            h = fnv_f64(h, v);
        }
    }
    if flags & FLAG_D_PLUS != 0 {
        for &v in &topsis_out.unwrap().d_plus {
            h = fnv_f64(h, v);
        }
    }
    if flags & FLAG_D_MINUS != 0 {
        for &v in &topsis_out.unwrap().d_minus {
            h = fnv_f64(h, v);
        }
    }
    if flags & FLAG_SCORES != 0 {
        for &v in &topsis_out.unwrap().scores {
            h = fnv_f64(h, v);
        }
    }
    if flags & FLAG_RANKS != 0 {
        for &r in &topsis_out.unwrap().ranks {
            h = fnv_u64(h, r);
        }
    }
    if flags & FLAG_CONSTANT_MASK != 0 {
        for &c in &z.unwrap().constant {
            h = fnv_u64(h, c as u64);
        }
    }
    h
}

fn run_bench_mode(
    data: &BmdsData,
    workload: &str,
    track_b: bool,
    warmup: usize,
    batch_in: usize,
    samples: usize,
    target_ms: u64,
    max_batch: usize,
) -> Result<String, RunErr> {
    use std::hint::black_box;
    use std::time::Instant;

    let track_name = if track_b { "track_b_numerically_matched" } else { "track_a_math_equiv" };
    let scope = if workload == "entropy_topsis" { "end_to_end" } else { "validated_api_call" };
    let z_pre = if workload == "entropy_weights" || workload == "topsis" {
        Some(normalize(data.rows, data.cols, &data.values, &data.dirs)?)
    } else {
        None
    };

    let run_iter = || -> Result<u64, RunErr> {
        let vals = black_box(data.values.as_slice());
        match workload {
            "normalize" => {
                let z = normalize(data.rows, data.cols, vals, &data.dirs)?;
                let sink = black_box(z.values[0].to_bits());
                black_box(z);
                Ok(sink)
            }
            "entropy_weights" => {
                let zp = black_box(z_pre.as_ref().unwrap());
                let (e, w) = if track_b {
                    entropy_weights_track_b(data.rows, data.cols, zp)?
                } else {
                    entropy_weights_track_a(data.rows, data.cols, zp)?
                };
                let sink = black_box(w[0].to_bits() ^ e[0].to_bits());
                black_box((e, w));
                Ok(sink)
            }
            "topsis" => {
                let zp = black_box(z_pre.as_ref().unwrap());
                let t = topsis(data.rows, data.cols, zp, black_box(&data.weights), track_b)?;
                let sink = black_box(t.scores[0].to_bits() ^ t.ranks[0]);
                black_box(t);
                Ok(sink)
            }
            "entropy_topsis" => {
                let z = normalize(data.rows, data.cols, vals, &data.dirs)?;
                let (e, ew) = if track_b {
                    entropy_weights_track_b(data.rows, data.cols, &z)?
                } else {
                    entropy_weights_track_a(data.rows, data.cols, &z)?
                };
                let t = topsis(data.rows, data.cols, &z, &ew, track_b)?;
                let sink = black_box(t.scores[0].to_bits() ^ t.ranks[0]);
                black_box((z, e, t));
                Ok(sink)
            }
            _ => Err(RunErr::new("FormatError", format!("unknown workload: {workload}"))),
        }
    };

    // Post-computation verification hash ONCE outside timed loops
    let checksum = match workload {
        "normalize" => {
            let z = normalize(data.rows, data.cols, &data.values, &data.dirs)?;
            compute_checksum(FLAG_NORMALIZED | FLAG_CONSTANT_MASK, data.rows, data.cols, Some(&z), None, None, None)
        }
        "entropy_weights" => {
            let zp = z_pre.as_ref().unwrap();
            let (e, ew) = if track_b { entropy_weights_track_b(data.rows, data.cols, zp)? } else { entropy_weights_track_a(data.rows, data.cols, zp)? };
            compute_checksum(FLAG_ENTROPY | FLAG_WEIGHTS, data.rows, data.cols, None, Some(&e), None, Some(&ew))
        }
        "topsis" => {
            let zp = z_pre.as_ref().unwrap();
            let t = topsis(data.rows, data.cols, zp, &data.weights, track_b)?;
            compute_checksum(FLAG_WEIGHTS | FLAG_D_PLUS | FLAG_D_MINUS | FLAG_SCORES | FLAG_RANKS, data.rows, data.cols, None, None, Some(&t), None)
        }
        "entropy_topsis" => {
            let z = normalize(data.rows, data.cols, &data.values, &data.dirs)?;
            let (e, ew) = if track_b { entropy_weights_track_b(data.rows, data.cols, &z)? } else { entropy_weights_track_a(data.rows, data.cols, &z)? };
            let t = topsis(data.rows, data.cols, &z, &ew, track_b)?;
            compute_checksum(0xFF, data.rows, data.cols, Some(&z), Some(&e), Some(&t), None)
        }
        _ => return Err(RunErr::new("FormatError", format!("unknown workload: {workload}"))),
    };

    let mut sink_acc = 0u64;
    for _ in 0..warmup {
        sink_acc ^= run_iter()?;
    }

    let e_t0 = Instant::now();
    let mut e_sink = 0u64;
    for k in 0..10_000u64 {
        e_sink ^= black_box(k);
    }
    let e_ns = e_t0.elapsed().as_nanos() as f64 / 10_000.0;
    black_box(e_sink);

    let mut batch = batch_in;
    let mut calib_iters = 0usize;
    if batch == 0 {
        let target_ns = target_ms.saturating_mul(1_000_000);
        let mut probe = 1usize;
        loop {
            let t0 = Instant::now();
            for _ in 0..probe {
                sink_acc ^= run_iter()?;
            }
            let dt = t0.elapsed().as_nanos() as u64;
            calib_iters += probe;
            if dt >= target_ns || probe >= max_batch {
                batch = probe;
                break;
            } else if dt < 1_000_000 {
                probe = probe.saturating_mul(10).min(max_batch);
            } else {
                let est = ((target_ns as f64 / dt as f64) * probe as f64).ceil() as usize;
                batch = est.max(probe + 1).min(max_batch);
                break;
            }
        }
    }
    if batch == 0 {
        batch = 1;
    }

    let mut batch_ns = Vec::with_capacity(samples);
    let mut iter_ns = Vec::with_capacity(samples);
    for _ in 0..samples {
        let t0 = Instant::now();
        for _ in 0..batch {
            sink_acc ^= run_iter()?;
        }
        let dt = t0.elapsed().as_nanos() as u64;
        batch_ns.push(dt);
        iter_ns.push(dt as f64 / batch as f64);
    }
    black_box(sink_acc);

    let b_str = batch_ns.iter().map(|v| v.to_string()).collect::<Vec<_>>().join(",");
    let i_str = iter_ns.iter().map(|v| format!("{v:.3}")).collect::<Vec<_>>().join(",");
    Ok(format!(
        "{{\"mode\":\"bench\",\"implementation\":\"rust\",\"track\":\"{track_name}\",\"implementation_version\":\"bm_rust-0.1.0\",\"workload\":\"{workload}\",\"measurement_scope\":\"{scope}\",\"rows\":{},\"cols\":{},\"input_bytes_read\":{},\"input_values_fnv1a64\":\"{:016x}\",\"timer_source\":\"std::time::Instant\",\"warmup_iterations\":{warmup},\"calibration_iterations\":{calib_iters},\"batch_iterations_per_sample\":{batch},\"sample_count\":{samples},\"empty_loop_ns_per_iter\":{e_ns:.3},\"batch_elapsed_ns\":[{b_str}],\"time_per_iteration_ns\":[{i_str}],\"checksum_u64\":\"{checksum:016x}\",\"sink_guard\":\"{sink_acc:016x}\",\"status\":\"ok\",\"error_category\":null,\"error_message\":null}}",
        data.rows, data.cols, data.bytes_read, data.input_fnv
    ))
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let mut mode = String::from("verify");
    let mut input: Option<PathBuf> = None;
    let mut output: Option<PathBuf> = None;
    let mut workload = String::new();
    let mut track = String::from("a");
    let mut dataset_id: Option<String> = None;
    let mut warmup: usize = 3;
    let mut batch: usize = 0;
    let mut samples: usize = 7;
    let mut target_ms: u64 = 150;
    let mut max_batch: usize = 1_000_000;

    let mut i = 1;
    while i < args.len() {
        match args[i].as_str() {
            "--mode" if i + 1 < args.len() => { mode = args[i + 1].clone(); i += 2; }
            "--input" if i + 1 < args.len() => { input = Some(PathBuf::from(&args[i + 1])); i += 2; }
            "--output" if i + 1 < args.len() => { output = Some(PathBuf::from(&args[i + 1])); i += 2; }
            "--workload" if i + 1 < args.len() => { workload = args[i + 1].clone(); i += 2; }
            "--track" if i + 1 < args.len() => { track = args[i + 1].clone(); i += 2; }
            "--dataset-id" if i + 1 < args.len() => { dataset_id = Some(args[i + 1].clone()); i += 2; }
            "--warmup" if i + 1 < args.len() => { warmup = args[i + 1].parse().unwrap_or(3); i += 2; }
            "--batch" if i + 1 < args.len() => { batch = args[i + 1].parse().unwrap_or(0); i += 2; }
            "--samples" if i + 1 < args.len() => { samples = args[i + 1].parse().unwrap_or(7); i += 2; }
            "--target-ms" if i + 1 < args.len() => { target_ms = args[i + 1].parse().unwrap_or(150); i += 2; }
            "--max-batch" if i + 1 < args.len() => { max_batch = args[i + 1].parse().unwrap_or(1_000_000); i += 2; }
            _ => { i += 1; }
        }
    }

    let track_b = track == "b";
    let track_name_init = if track_b {
        "track_b_numerically_matched"
    } else {
        "track_a_math_equiv"
    };
    if mode == "init-only" {
        println!(
            "{{\"mode\":\"init-only\",\"implementation\":\"rust\",\"track\":\"{track_name_init}\",\"implementation_version\":\"bm_rust-0.1.0\",\"status\":\"ok\"}}"
        );
        return;
    }

    let input_path = input.expect("--input required");
    if mode == "load-only" {
        let t0 = std::time::Instant::now();
        match read_bmds(&input_path) {
            Ok(d) => {
                let dt = t0.elapsed().as_nanos() as u64;
                let _ = std::hint::black_box(d.values[0]);
                println!(
                    "{{\"mode\":\"load-only\",\"implementation\":\"rust\",\"track\":\"{track_name_init}\",\"implementation_version\":\"bm_rust-0.1.0\",\"rows\":{},\"cols\":{},\"input_bytes_read\":{},\"input_values_fnv1a64\":\"{:016x}\",\"load_elapsed_ns\":{dt},\"status\":\"ok\"}}",
                    d.rows, d.cols, d.bytes_read, d.input_fnv
                );
                return;
            }
            Err(err) => {
                println!(
                    "{{\"mode\":\"load-only\",\"implementation\":\"rust\",\"status\":\"error\",\"error_category\":\"{}\",\"error_message\":\"{}\"}}",
                    err.category,
                    json_escape(&err.message)
                );
                std::process::exit(1);
            }
        }
    }
    if mode == "bench" {
        match read_bmds(&input_path).and_then(|d| run_bench_mode(&d, &workload, track_b, warmup, batch, samples, target_ms, max_batch)) {
            Ok(line) => { println!("{line}"); return; }
            Err(err) => {
                println!("{{\"mode\":\"bench\",\"implementation\":\"rust\",\"status\":\"error\",\"error_category\":\"{}\",\"error_message\":\"{}\"}}", err.category, json_escape(&err.message));
                std::process::exit(1);
            }
        }
    }

    let output_path = output.expect("--output required");
    let ds_id = dataset_id.unwrap_or_else(|| {
        input_path
            .file_stem()
            .and_then(|s| s.to_str())
            .unwrap_or("unknown")
            .to_string()
    });
    let track_b = track == "b";
    let track_name = if track_b {
        "track_b_numerically_matched"
    } else {
        "track_a_math_equiv"
    };

    let mut rows_opt: Option<usize> = None;
    let mut cols_opt: Option<usize> = None;
    let mut bytes_read: usize = 0;
    let mut in_hash: Option<String> = None;

    let result: Result<u64, RunErr> = (|| {
        let data = read_bmds(&input_path)?;
        rows_opt = Some(data.rows);
        cols_opt = Some(data.cols);
        bytes_read = data.bytes_read;
        in_hash = Some(format!("{:016x}", data.input_fnv));

        let z = normalize(data.rows, data.cols, &data.values, &data.dirs)?;
        match workload.as_str() {
            "normalize" => write_bmout(
                &output_path,
                data.rows,
                data.cols,
                FLAG_NORMALIZED | FLAG_CONSTANT_MASK,
                Some(&z),
                None,
                None,
                None,
            ),
            "entropy_weights" => {
                let (ent, ew) = if track_b {
                    entropy_weights_track_b(data.rows, data.cols, &z)?
                } else {
                    entropy_weights_track_a(data.rows, data.cols, &z)?
                };
                write_bmout(
                    &output_path,
                    data.rows,
                    data.cols,
                    FLAG_ENTROPY | FLAG_WEIGHTS,
                    None,
                    Some(&ent),
                    None,
                    Some(&ew),
                )
            }
            "topsis" => {
                let t = topsis(data.rows, data.cols, &z, &data.weights, track_b)?;
                write_bmout(
                    &output_path,
                    data.rows,
                    data.cols,
                    FLAG_WEIGHTS | FLAG_D_PLUS | FLAG_D_MINUS | FLAG_SCORES | FLAG_RANKS,
                    None,
                    None,
                    Some(&t),
                    None,
                )
            }
            "entropy_topsis" => {
                let (ent, ew) = if track_b {
                    entropy_weights_track_b(data.rows, data.cols, &z)?
                } else {
                    entropy_weights_track_a(data.rows, data.cols, &z)?
                };
                let t = topsis(data.rows, data.cols, &z, &ew, track_b)?;
                write_bmout(
                    &output_path,
                    data.rows,
                    data.cols,
                    0xFF,
                    Some(&z),
                    Some(&ent),
                    Some(&t),
                    None,
                )
            }
            _ => Err(RunErr::new("FormatError", format!("unknown workload: {workload}"))),
        }
    })();

    let rows_j = rows_opt.map(|v| v.to_string()).unwrap_or_else(|| "null".into());
    let cols_j = cols_opt.map(|v| v.to_string()).unwrap_or_else(|| "null".into());
    let inh_j = in_hash
        .map(|s| format!("\"{s}\""))
        .unwrap_or_else(|| "null".into());

    match result {
        Ok(checksum) => {
            let out_s = json_escape(&output_path.to_string_lossy());
            println!(
                "{{\"format\":\"BMOUT001\",\"implementation\":\"rust\",\"track\":\"{track_name}\",\"implementation_version\":\"bm_rust-0.1.0\",\"workload\":\"{}\",\"dataset_id\":\"{}\",\"rows\":{rows_j},\"cols\":{cols_j},\"input_bytes_read\":{bytes_read},\"input_values_fnv1a64\":{inh_j},\"status\":\"ok\",\"error_category\":null,\"error_message\":null,\"checksum_u64\":\"{:016x}\",\"output_file\":\"{out_s}\"}}",
                json_escape(&workload),
                json_escape(&ds_id),
                checksum
            );
        }
        Err(err) => {
            println!(
                "{{\"format\":\"BMOUT001\",\"implementation\":\"rust\",\"track\":\"{track_name}\",\"implementation_version\":\"bm_rust-0.1.0\",\"workload\":\"{}\",\"dataset_id\":\"{}\",\"rows\":{rows_j},\"cols\":{cols_j},\"input_bytes_read\":{bytes_read},\"input_values_fnv1a64\":{inh_j},\"status\":\"error\",\"error_category\":\"{}\",\"error_message\":\"{}\",\"checksum_u64\":null,\"output_file\":null}}",
                json_escape(&workload),
                json_escape(&ds_id),
                err.category,
                json_escape(&err.message)
            );
            std::process::exit(1);
        }
    }
}
