/* Dedicated Web Worker: 4-Axis Dirichlet Monte Carlo Sensitivity (bit-consistent with spatial_math.py) */
function mulberry32(seed) {
  let a = seed >>> 0;
  return function () {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function sampleGamma(alpha, rng) {
  if (alpha <= 0) return 0;
  if (alpha < 1) {
    const u = Math.max(1e-12, rng());
    return sampleGamma(alpha + 1, rng) * Math.pow(u, 1 / alpha);
  }
  const d = alpha - 1 / 3;
  const c = 1 / Math.sqrt(9 * d);
  for (;;) {
    let x, v;
    do {
      const u1 = Math.max(1e-12, rng());
      const u2 = rng();
      x = Math.sqrt(-2 * Math.log(u1)) * Math.cos(2 * Math.PI * u2);
      v = 1 + c * x;
    } while (v <= 0);
    v = v * v * v;
    const u = rng();
    if (u < 1 - 0.0331 * x * x * x * x) return d * v;
    if (Math.log(Math.max(1e-12, u)) < 0.5 * x * x + d * (1 - v + Math.log(v))) return d * v;
  }
}

function normPos(vals) {
  const lo = Math.min(...vals);
  const hi = Math.max(...vals);
  return vals.map((v) => (hi === lo ? 1 : (v - lo) / (hi - lo)));
}

function normNeg(vals) {
  const lo = Math.min(...vals);
  const hi = Math.max(...vals);
  return vals.map((v) => (hi === lo ? 1 : (hi - v) / (hi - lo)));
}

self.onmessage = function (ev) {
  const { version, evals, weights, concentration = 40, nTrials = 2000, seed = 20261227 } = ev.data;
  const t0 = performance.now();
  const feas = (evals || []).filter((e) => e.feasible);
  if (!feas.length) {
    self.postMessage({ version, elapsedMs: 0, nTrials, winRate: {}, meanRegret: {}, p95Regret: {} });
    return;
  }

  const nc = normPos(feas.map((e) => Number(e.target_metric) || 0));
  const nr = normPos(feas.map((e) => Number(e.reach_ratio) || 0));
  const nw = normNeg(feas.map((e) => (e.worst_walk_sec != null ? Number(e.worst_walk_sec) : 999999)));
  const nroi = normPos(feas.map((e) => Number(e.reach_per_cost ?? e.target_metric) || 0));

  const rawW = [
    Math.max(0, Number(weights?.coverage ?? 0)),
    Math.max(0, Number(weights?.reachability ?? 0)),
    Math.max(0, Number(weights?.walkSpeed ?? 0)),
    Math.max(0, Number(weights?.costRoi ?? 0)),
  ];
  const sw = rawW[0] + rawW[1] + rawW[2] + rawW[3];
  const wb = sw <= 0 ? [0.25, 0.25, 0.25, 0.25] : rawW.map((x) => x / sw);

  const rng = mulberry32(seed);
  const wins = {};
  const regrets = {};
  for (const e of feas) {
    wins[e.key] = 0;
    regrets[e.key] = [];
  }

  for (let tr = 0; tr < nTrials; tr++) {
    const g0 = wb[0] > 0 ? sampleGamma(concentration * wb[0], rng) : 0;
    const g1 = wb[1] > 0 ? sampleGamma(concentration * wb[1], rng) : 0;
    const g2 = wb[2] > 0 ? sampleGamma(concentration * wb[2], rng) : 0;
    const g3 = wb[3] > 0 ? sampleGamma(concentration * wb[3], rng) : 0;
    const sg = g0 + g1 + g2 + g3 || 1;
    const w0 = g0 / sg;
    const w1 = g1 / sg;
    const w2 = g2 / sg;
    const w3 = g3 / sg;

    let mx = -1e9;
    const scores = new Array(feas.length);
    for (let i = 0; i < feas.length; i++) {
      const sc = w0 * nc[i] + w1 * nr[i] + w2 * nw[i] + w3 * nroi[i];
      scores[i] = sc;
      if (sc > mx) mx = sc;
    }
    const winners = [];
    for (let i = 0; i < feas.length; i++) {
      if (Math.abs(scores[i] - mx) < 1e-12) winners.push(i);
    }
    for (const wi of winners) {
      wins[feas[wi].key] += 1 / winners.length;
    }
    for (let i = 0; i < feas.length; i++) {
      regrets[feas[i].key].push(mx - scores[i]);
    }
  }

  const winRate = {};
  const meanRegret = {};
  const p95Regret = {};
  for (const e of feas) {
    const k = e.key;
    winRate[k] = Number((wins[k] / nTrials).toFixed(4));
    const arr = regrets[k].sort((a, b) => a - b);
    meanRegret[k] = Number((arr.reduce((a, b) => a + b, 0) / arr.length).toFixed(4));
    p95Regret[k] = Number(arr[Math.floor(0.95 * (arr.length - 1))].toFixed(4));
  }

  self.postMessage({
    version,
    elapsedMs: Number((performance.now() - t0).toFixed(2)),
    nTrials,
    winRate,
    meanRegret,
    p95Regret,
  });
};
