/* BloodModel Interactive Performance Explorer
 * Strictly powered by audited public aggregate CSVs exported to JSON at build time.
 * Never divides medians to fabricate paired geometric-mean speedups; never fabricates unmeasured memory.
 */
(() => {
  'use strict';

  const STRAT_ORDER = ['s1', 's2', 's4', 's3'];
  const STRAT_COLOR = {
    s1: 'var(--bar-s1)',
    s2: 'var(--bar-s2)',
    s3: 'var(--bar-s3)',
    s4: 'var(--bar-s4)',
  };

  const I18N = {
    en: {
      stratNames: {
        s1: 'sort_by (S1)',
        s2: 'sort_unstable_by (S2)',
        s3: 'sort_by_key (S3)',
        s4: 'Current adaptive (S4)',
      },
      distLabels: {
        uniform_random: 'Uniform random (50.0% adj. violations)',
        descending: 'Fully descending (V = 0)',
        ascending: 'Fully ascending (100% adj. violations)',
        near_descending_1pct: 'Near-descending 1% swaps (~1.96% adj.)',
        near_descending_5pct: 'Near-descending 5% swaps (~9.07% adj.)',
        near_descending_10pct: 'Near-descending 10% swaps (~16.48% adj.)',
        ties_heavy: 'Ties-heavy (100 buckets, ~46.89% adj.)',
        all_equal: 'All-equal (V = 0)',
      },
      t2Labels: {
        real_1m_random: 'real_1m_random (1M, 50.02% adj.)',
        real_1m_m8c6a_xxl: 'real_1m_m8c6a_xxl (1M, 49.99% adj.)',
        real_1m_grouped_ties: 'real_1m_grouped_ties (1M, 49.54% adj.)',
        real_1m_near_desc: 'real_1m_near_desc (1M, 1.96% adj.)',
        real_1m_desc_blocks: 'real_1m_desc_blocks (1M, 0.003200% adj., V=32)',
        real_100k_random: 'real_100k_random (100K, 50.08% adj.)',
        real_100k_near_desc: 'real_100k_near_desc (100K, 1.96% adj.)',
      },
      notMeasured: 'Not measured',
      reference: '1.00× (ref)',
      scopeSynthetic: 'Synthetic indirect u64 index sorting over finite f64 scores',
      scopeTopsis: 'Real TOPSIS scores — ranking phase only (sort + rank write, not end-to-end)',
      kpis: {
        s1s3: 'sort_by / sort_by_key',
        s2s3: 'sort_unstable_by / sort_by_key',
        s4s3: 'Adaptive (v0.2.0) / sort_by_key',
        mem: 'sort_by_key Peak RSS Δ',
      },
      ciLabel: '95% paired bootstrap CI',
      memSubMeasured: (rss, bpe) => `Peak ${rss} MiB (+${bpe} B/elem vs baseline)`,
      memSubUnmeasured: 'Peak memory was only measured at 1M on uniform_random, near_descending_1pct, and ties_heavy',
      warnRegress: (dist) =>
        `Regression regime (${dist}): sort_by_key is slower than sort_by here. On V = 0 monotone/constant inputs, v0.2.0's adaptive skip-sort path finishes in ~0.36 ms at 1M.`,
      infoFast: (ratio, ciLo, ciHi) =>
        `Paired geometric-mean speedup: sort_by / sort_by_key = ${ratio}× (95% CI [${ciLo}, ${ciHi}]). Note: paired geometric mean differs slightly from dividing medians directly.`,
      infoTopsis: (s4s3, ciLo, ciHi) =>
        `TOPSIS ranking phase only (sort + 1e-12 non-chaining rank write): Adaptive / sort_by_key = ${s4s3}× (95% CI [${ciLo}, ${ciHi}]). End-to-end TOPSIS speedups are smaller.`,
      tableCols: {
        strategy: 'Strategy',
        median: 'Median (ms)',
        iqr: 'P25–P75 (ms)',
        geomean: 'Paired Geomean vs S3 [95% CI]',
        medRatio: 'Ratio of Medians',
        memory: 'Peak RSS (Δ vs baseline)',
      },
      t2Breakdown: (sortMs, rankMs) => `sort ${sortMs} + rank ${rankMs} ms`,
      chartUnit: 'Median latency (ms) — lower is faster · whiskers show P25–P75',
      loadError: 'Unable to load public benchmark data.',
      branchLabel: (b) => b === 0 ? 'V=0 skip-sort' : b === 1 ? 'sort_by (≤5%)' : 'sort_unstable_by (>5%)',
    },
    zh: {
      stratNames: {
        s1: 'sort_by (S1)',
        s2: 'sort_unstable_by (S2)',
        s3: 'sort_by_key (S3)',
        s4: '当前自适应策略 (S4)',
      },
      distLabels: {
        uniform_random: '均匀随机 uniform_random (50.0% 相邻逆序)',
        descending: '完全降序 descending (V = 0)',
        ascending: '完全升序 ascending (100% 相邻逆序)',
        near_descending_1pct: '近降序 1% 扰动 (~1.96% 相邻逆序)',
        near_descending_5pct: '近降序 5% 扰动 (~9.07% 相邻逆序)',
        near_descending_10pct: '近降序 10% 扰动 (~16.48% 相邻逆序)',
        ties_heavy: '大量重复值 ties_heavy (~46.89% 相邻逆序)',
        all_equal: '全相等 all_equal (V = 0)',
      },
      t2Labels: {
        real_1m_random: 'real_1m_random (1M, 50.02% 相邻逆序)',
        real_1m_m8c6a_xxl: 'real_1m_m8c6a_xxl (1M, 49.99% 相邻逆序)',
        real_1m_grouped_ties: 'real_1m_grouped_ties (1M, 49.54% 相邻逆序)',
        real_1m_near_desc: 'real_1m_near_desc (1M, 1.96% 相邻逆序)',
        real_1m_desc_blocks: 'real_1m_desc_blocks (1M, 0.003200%, V=32)',
        real_100k_random: 'real_100k_random (100K, 50.08% 相邻逆序)',
        real_100k_near_desc: 'real_100k_near_desc (100K, 1.96% 相邻逆序)',
      },
      notMeasured: '未实测',
      reference: '1.00×（对照）',
      scopeSynthetic: '合成有限 f64 分数的 u64 间接索引排序（纯排序计时）',
      scopeTopsis: '真实 TOPSIS 得分 — 仅排名阶段（排序 + 排名写入，非端到端）',
      kpis: {
        s1s3: 'sort_by / sort_by_key',
        s2s3: 'sort_unstable_by / sort_by_key',
        s4s3: '当前自适应 / sort_by_key',
        mem: 'sort_by_key 峰值内存增量',
      },
      ciLabel: '95% 配对自助法置信区间',
      memSubMeasured: (rss, bpe) => `峰值 ${rss} MiB（+${bpe} B/元素，相对 baseline）`,
      memSubUnmeasured: '仅在 1M 的 uniform_random、near_descending_1pct、ties_heavy 下实测了峰值内存',
      warnRegress: (dist) =>
        `回退场景（${dist}）：此处 sort_by_key 慢于 sort_by。在 V = 0 的单调/常值输入上，v0.2.0 的跳过排序快路径在 1M 规模下仅需约 0.36 ms。`,
      infoFast: (ratio, ciLo, ciHi) =>
        `配对几何平均加速比：sort_by / sort_by_key = ${ratio}×（95% CI [${ciLo}, ${ciHi}]）。注意：配对几何平均与直接拿中位数相除属于不同统计量。`,
      infoTopsis: (s4s3, ciLo, ciHi) =>
        `仅覆盖 TOPSIS 排名阶段（排序 + 1e-12 非链式排名写入）：当前自适应 / sort_by_key = ${s4s3}×（95% CI [${ciLo}, ${ciHi}]）；完整端到端 TOPSIS 加速比会更小。`,
      tableCols: {
        strategy: '排序策略',
        median: '中位数 (ms)',
        iqr: 'P25–P75 (ms)',
        geomean: '相对 S3 配对几何加速比 [95% CI]',
        medRatio: '中位数直接比',
        memory: '峰值内存（相对 baseline 增量）',
      },
      t2Breakdown: (sortMs, rankMs) => `排序 ${sortMs} + 写入 ${rankMs} ms`,
      chartUnit: '中位数耗时（ms，越低越快）· 须线表示 P25–P75 区间',
      loadError: '无法加载公开基准聚合数据。',
      branchLabel: (b) => b === 0 ? 'V=0 跳过排序' : b === 1 ? 'sort_by (≤5%)' : 'sort_unstable_by (>5%)',
    },
  };

  function fmt(num, digits = 2) {
    return Number(num).toFixed(digits);
  }

  function svgEl(tag, attrs = {}, text = null) {
    const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [k, v] of Object.entries(attrs)) {
      el.setAttribute(k, String(v));
    }
    if (text !== null) el.textContent = text;
    return el;
  }

  async function initExplorer(root) {
    const dataUrl = root.dataset.source;
    const lang = root.dataset.lang === 'zh' ? 'zh' : 'en';
    const t = I18N[lang];
    const allowT2 = root.dataset.allowT2 === 'true';

    let payload;
    try {
      const resp = await fetch(dataUrl);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      payload = await resp.json();
    } catch {
      const err = root.querySelector('[data-perf-error]');
      if (err) {
        err.textContent = t.loadError;
        err.hidden = false;
      }
      return;
    }

    const state = {
      mode: 't1',
      version: '0.0.24',
      n: '1000000',
      dist: 'uniform_random',
      t2Dataset: 'real_1m_random',
    };

    const modeBtns = root.querySelectorAll('[data-ctrl="mode"]');
    const verBtns = root.querySelectorAll('[data-ctrl="version"]');
    const sizeBtns = root.querySelectorAll('[data-ctrl="n"]');
    const distSelect = root.querySelector('[data-ctrl="dist"]');
    const t2Select = root.querySelector('[data-ctrl="t2"]');
    const sizeGroup = root.querySelector('[data-group="size"]');
    const distGroup = root.querySelector('[data-group="dist"]');
    const t2Group = root.querySelector('[data-group="t2"]');
    const presetBtns = root.querySelectorAll('[data-preset]');

    const scopeText = root.querySelector('[data-perf-scope]');
    const kpiHost = root.querySelector('[data-perf-kpis]');
    const calloutHost = root.querySelector('[data-perf-callout]');
    const chartHost = root.querySelector('[data-perf-chart]');
    const tbody = root.querySelector('[data-perf-tbody]');
    const captionEl = root.querySelector('[data-perf-caption]');

    function syncControls() {
      modeBtns.forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.value === state.mode)));
      verBtns.forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.value === state.version)));
      sizeBtns.forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.value === state.n)));
      if (distSelect) distSelect.value = state.dist;
      if (t2Select) t2Select.value = state.t2Dataset;
      if (sizeGroup) sizeGroup.hidden = state.mode !== 't1';
      if (distGroup) distGroup.hidden = state.mode !== 't1';
      if (t2Group) t2Group.hidden = state.mode !== 't2';

      presetBtns.forEach((b) => {
        const match =
          (b.dataset.preset === 'random-1m' && state.mode === 't1' && state.version === '0.0.24' && state.n === '1000000' && state.dist === 'uniform_random') ||
          (b.dataset.preset === 'descending-1m' && state.mode === 't1' && state.version === '0.0.24' && state.n === '1000000' && state.dist === 'descending') ||
          (b.dataset.preset === 'near-desc-1m' && state.mode === 't1' && state.version === '0.0.24' && state.n === '1000000' && state.dist === 'near_descending_1pct') ||
          (b.dataset.preset === 'all-equal-1m' && state.mode === 't1' && state.version === '0.0.24' && state.n === '1000000' && state.dist === 'all_equal') ||
          (b.dataset.preset === 'topsis-1m' && state.mode === 't2' && state.version === '0.0.24' && state.t2Dataset === 'real_1m_random');
        b.setAttribute('aria-pressed', String(match));
      });
    }

    function renderChart(rows) {
      chartHost.innerHTML = '';
      const width = 680;
      const labelW = 178;
      const rightPad = 112;
      const plotW = width - labelW - rightPad;
      const rowH = 44;
      const topPad = 24;
      const bottomPad = 28;
      const height = topPad + rows.length * rowH + bottomPad;

      const maxVal = Math.max(...rows.map((r) => Math.max(r.p75, r.median)), 0.001) * 1.08;

      const svg = svgEl('svg', {
        viewBox: `0 0 ${width} ${height}`,
        class: 'chart-svg',
        role: 'img',
        'aria-label': t.chartUnit,
      });

      // Header subtitle inside SVG
      svg.appendChild(
        svgEl('text', {
          x: labelW,
          y: 13,
          fill: 'var(--ink-faint)',
          'font-size': '11.5',
          'font-family': 'var(--font-sans)',
        }, t.chartUnit)
      );

      // 4 vertical grid ticks
      const ticks = 4;
      for (let i = 0; i <= ticks; i++) {
        const val = (maxVal * i) / ticks;
        const x = labelW + (plotW * i) / ticks;
        svg.appendChild(
          svgEl('line', {
            x1: x,
            y1: topPad,
            x2: x,
            y2: topPad + rows.length * rowH,
            stroke: 'var(--border)',
            'stroke-width': i === 0 ? '1.3' : '1',
            'stroke-dasharray': i === 0 ? 'none' : '3,3',
          })
        );
        const tickLabel = val >= 100 ? val.toFixed(0) : val >= 10 ? val.toFixed(1) : val.toFixed(2);
        svg.appendChild(
          svgEl('text', {
            x,
            y: height - 8,
            'text-anchor': 'middle',
            fill: 'var(--ink-faint)',
            'font-size': '11',
            'font-family': 'var(--font-mono)',
          }, `${tickLabel}`)
        );
      }

      rows.forEach((row, idx) => {
        const yCenter = topPad + idx * rowH + rowH / 2;
        const barH = 22;
        const barY = yCenter - barH / 2;
        const barW = Math.max(2, (row.median / maxVal) * plotW);
        const xP25 = labelW + (row.p25 / maxVal) * plotW;
        const xP75 = labelW + (row.p75 / maxVal) * plotW;

        // Strategy label
        svg.appendChild(
          svgEl('text', {
            x: labelW - 10,
            y: yCenter + 4,
            'text-anchor': 'end',
            fill: 'var(--ink)',
            'font-size': '12.5',
            'font-weight': row.strategy === 's3' ? '700' : '500',
            'font-family': 'var(--font-sans)',
          }, t.stratNames[row.strategy])
        );

        // Bar
        const bar = svgEl('rect', {
          x: labelW,
          y: barY,
          width: barW,
          height: barH,
          rx: 4,
          fill: STRAT_COLOR[row.strategy],
          opacity: row.strategy === 's3' ? '0.95' : '0.84',
        });
        bar.appendChild(
          svgEl('title', {}, `${t.stratNames[row.strategy]}: ${fmt(row.median)} ms (P25–P75: ${fmt(row.p25)}–${fmt(row.p75)} ms)`)
        );
        svg.appendChild(bar);

        // IQR whisker
        svg.appendChild(
          svgEl('line', {
            x1: xP25,
            y1: yCenter,
            x2: xP75,
            y2: yCenter,
            stroke: 'var(--ink)',
            'stroke-width': '1.6',
            opacity: '0.8',
          })
        );
        svg.appendChild(
          svgEl('line', {
            x1: xP25, y1: yCenter - 5, x2: xP25, y2: yCenter + 5,
            stroke: 'var(--ink)', 'stroke-width': '1.5', opacity: '0.8',
          })
        );
        svg.appendChild(
          svgEl('line', {
            x1: xP75, y1: yCenter - 5, x2: xP75, y2: yCenter + 5,
            stroke: 'var(--ink)', 'stroke-width': '1.5', opacity: '0.8',
          })
        );

        // Value label placed clear of whisker
        const labelX = Math.max(labelW + barW, xP75) + 8;
        svg.appendChild(
          svgEl('text', {
            x: labelX,
            y: yCenter + 4,
            fill: 'var(--ink)',
            'font-size': '12',
            'font-weight': '600',
            'font-family': 'var(--font-mono)',
          }, `${fmt(row.median)} ms`)
        );
      });

      chartHost.appendChild(svg);
    }

    function render() {
      syncControls();

      let summaryMap;
      let ratioMap;
      let memMap = null;
      let contextLabel = '';
      let isT2 = state.mode === 't2' && allowT2;

      if (!isT2) {
        const key = `${state.version}|${state.n}|${state.dist}`;
        summaryMap = payload.t1_summary[key];
        ratioMap = payload.t1_ratios[key];
        if (state.n === '1000000') {
          memMap = payload.memory[`${state.version}|${state.dist}`] || null;
        }
        contextLabel = `Blood ${state.version} · n = ${Number(state.n).toLocaleString('en-US')} · ${t.distLabels[state.dist] || state.dist}`;
        if (scopeText) scopeText.textContent = t.scopeSynthetic;
      } else {
        const key = `${state.version}|${state.t2Dataset}`;
        summaryMap = payload.t2_summary[key];
        ratioMap = payload.t2_ratios[key];
        memMap = null; // Memory was not measured on T2 datasets
        contextLabel = `Blood ${state.version} · ${t.t2Labels[state.t2Dataset] || state.t2Dataset}`;
        if (scopeText) scopeText.textContent = t.scopeTopsis;
      }

      if (!summaryMap || !ratioMap) return;

      const rows = STRAT_ORDER.map((s) => {
        const item = summaryMap[s];
        return {
          strategy: s,
          median: isT2 ? item.total_rank_median_ms : item.time_median_ms,
          p25: isT2 ? item.total_rank_p25_ms : item.time_p25_ms,
          p75: isT2 ? item.total_rank_p75_ms : item.time_p75_ms,
          sortMs: isT2 ? item.sort_median_ms : null,
          rankMs: isT2 ? item.rank_write_median_ms : null,
          s4Branch: item.s4_branch,
          adjViol: isT2 ? item.actual_adj_violations : item.actual_adj_violations_median,
          adjRate: isT2 ? item.actual_adj_rate : item.actual_adj_rate_median,
        };
      });

      // Render KPIs
      const r13 = ratioMap.s1_over_s3;
      const r23 = ratioMap.s2_over_s3;
      const r43 = ratioMap.s4_over_s3;
      const s3Mem = memMap ? memMap.s3 : null;

      kpiHost.innerHTML = '';
      const kpiSpecs = [
        {
          title: t.kpis.s1s3,
          val: `${fmt(r13.paired_geomean_ratio)}×`,
          cls: r13.paired_geomean_ratio >= 1 ? 'is-speedup' : 'is-regress',
          sub: `${t.ciLabel}: [${fmt(r13.ci95_low)}, ${fmt(r13.ci95_high)}]`,
        },
        {
          title: t.kpis.s2s3,
          val: `${fmt(r23.paired_geomean_ratio)}×`,
          cls: r23.paired_geomean_ratio >= 1 ? 'is-teal' : 'is-regress',
          sub: `${t.ciLabel}: [${fmt(r23.ci95_low)}, ${fmt(r23.ci95_high)}]`,
        },
        {
          title: t.kpis.s4s3,
          val: `${fmt(r43.paired_geomean_ratio)}×`,
          cls: r43.paired_geomean_ratio >= 1 ? 'is-teal' : 'is-regress',
          sub: `${t.ciLabel}: [${fmt(r43.ci95_low)}, ${fmt(r43.ci95_high)}]`,
        },
        {
          title: t.kpis.mem,
          val: s3Mem ? `+${fmt(s3Mem.delta_rss_vs_baseline_mib)} MiB` : t.notMeasured,
          cls: s3Mem ? '' : 'is-regress',
          sub: s3Mem
            ? t.memSubMeasured(fmt(s3Mem.peak_rss_median_mib), fmt(s3Mem.delta_rss_bytes_per_elem))
            : t.memSubUnmeasured,
        },
      ];

      kpiSpecs.forEach((spec) => {
        const box = document.createElement('div');
        box.className = 'kpi-box';
        box.innerHTML =
          `<div class="kpi-title"></div>` +
          `<div class="kpi-val ${spec.cls}"></div>` +
          `<div class="kpi-sub"></div>`;
        box.querySelector('.kpi-title').textContent = spec.title;
        box.querySelector('.kpi-val').textContent = spec.val;
        box.querySelector('.kpi-sub').textContent = spec.sub;
        kpiHost.appendChild(box);
      });

      // Callout message
      if (calloutHost) {
        if (isT2) {
          calloutHost.className = 'perf-callout';
          calloutHost.textContent = t.infoTopsis(
            fmt(r43.paired_geomean_ratio),
            fmt(r43.ci95_low),
            fmt(r43.ci95_high)
          );
        } else if (r13.paired_geomean_ratio < 1.0) {
          calloutHost.className = 'perf-callout is-warn';
          calloutHost.textContent = t.warnRegress(state.dist);
        } else {
          calloutHost.className = 'perf-callout';
          calloutHost.textContent = t.infoFast(
            fmt(r13.paired_geomean_ratio),
            fmt(r13.ci95_low),
            fmt(r13.ci95_high)
          );
        }
      }

      renderChart(rows);

      // Render accessible data table
      if (captionEl) {
        captionEl.textContent = `${contextLabel} · S4 branch: ${t.branchLabel(rows[0].s4Branch)}`;
      }
      tbody.innerHTML = '';
      rows.forEach((row) => {
        const tr = document.createElement('tr');
        const ratioObj =
          row.strategy === 's1' ? r13 :
          row.strategy === 's2' ? r23 :
          row.strategy === 's4' ? r43 : null;
        const memObj = memMap ? memMap[row.strategy] : null;

        const th = document.createElement('th');
        th.scope = 'row';
        th.textContent = t.stratNames[row.strategy];
        tr.appendChild(th);

        const tdMed = document.createElement('td');
        tdMed.className = 'num';
        tdMed.textContent = fmt(row.median);
        if (isT2) {
          const small = document.createElement('div');
          small.style.cssText = 'font-size:0.74rem;color:var(--ink-faint);';
          small.textContent = t.t2Breakdown(fmt(row.sortMs), fmt(row.rankMs));
          tdMed.appendChild(small);
        }
        tr.appendChild(tdMed);

        const tdIqr = document.createElement('td');
        tdIqr.className = 'num';
        tdIqr.textContent = `${fmt(row.p25)}–${fmt(row.p75)}`;
        tr.appendChild(tdIqr);

        const tdGeo = document.createElement('td');
        tdGeo.className = 'num';
        tdGeo.textContent = ratioObj
          ? `${fmt(ratioObj.paired_geomean_ratio)}× [${fmt(ratioObj.ci95_low)}, ${fmt(ratioObj.ci95_high)}]`
          : t.reference;
        tr.appendChild(tdGeo);

        const tdRatMed = document.createElement('td');
        tdRatMed.className = 'num';
        tdRatMed.textContent = ratioObj ? `${fmt(ratioObj.ratio_of_medians)}×` : t.reference;
        tr.appendChild(tdRatMed);

        const tdMem = document.createElement('td');
        tdMem.className = 'num';
        if (memObj) {
          const sign = memObj.delta_rss_vs_baseline_mib >= 0 ? '+' : '';
          tdMem.textContent = `${fmt(memObj.peak_rss_median_mib)} MiB (${sign}${fmt(memObj.delta_rss_vs_baseline_mib)} MiB)`;
        } else {
          tdMem.textContent = t.notMeasured;
        }
        tr.appendChild(tdMem);

        tbody.appendChild(tr);
      });
    }

    modeBtns.forEach((b) =>
      b.addEventListener('click', () => {
        state.mode = b.dataset.value;
        render();
      })
    );
    verBtns.forEach((b) =>
      b.addEventListener('click', () => {
        state.version = b.dataset.value;
        render();
      })
    );
    sizeBtns.forEach((b) =>
      b.addEventListener('click', () => {
        state.n = b.dataset.value;
        render();
      })
    );
    if (distSelect) {
      distSelect.addEventListener('change', () => {
        state.dist = distSelect.value;
        render();
      });
    }
    if (t2Select) {
      t2Select.addEventListener('change', () => {
        state.t2Dataset = t2Select.value;
        render();
      });
    }
    presetBtns.forEach((b) =>
      b.addEventListener('click', () => {
        const p = b.dataset.preset;
        state.version = '0.0.24';
        if (p === 'random-1m') {
          state.mode = 't1';
          state.n = '1000000';
          state.dist = 'uniform_random';
        } else if (p === 'descending-1m') {
          state.mode = 't1';
          state.n = '1000000';
          state.dist = 'descending';
        } else if (p === 'near-desc-1m') {
          state.mode = 't1';
          state.n = '1000000';
          state.dist = 'near_descending_1pct';
        } else if (p === 'all-equal-1m') {
          state.mode = 't1';
          state.n = '1000000';
          state.dist = 'all_equal';
        } else if (p === 'topsis-1m' && allowT2) {
          state.mode = 't2';
          state.t2Dataset = 'real_1m_random';
        }
        render();
      })
    );

    render();
  }

  document.querySelectorAll('[data-perf-explorer]').forEach((el) => {
    initExplorer(el);
  });
})();
