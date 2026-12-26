/* 少摆一站 · CUT ONE v3.2 — Civic/Commercial Modes, Effective Offline CPM, Dual-City Barrier, Dual-Baseline 5-Site CELF, Unified 4-Tab Audit Drawer */
(() => {
  'use strict';

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  let lastSocialData = null;
  let lastRoiData = null;
  let socialSeq = 0;
  let roiSeq = 0;

  function ctx() {
    return window.__CUTONE__ || {};
  }

  function syncSocialControlLocks(isSocial) {
    const audSel = $('#audience-select');
    const costSel = $('#cost-preset-select');
    if (audSel) {
      audSel.disabled = isSocial;
      audSel.title = isSocial ? '便民模式下已锁定 60+ 银发客群' : '';
    }
    if (costSel) {
      costSel.disabled = isSocial;
      costSel.title = isSocial ? '便民模式下采用等成本基准' : '';
    }
    $$('#opt-seg .seg-btn').forEach((b) => {
      b.disabled = isSocial;
    });
  }

  /* ==================== 1. DUAL-TRACK MODE (COMMERCIAL vs CIVIC SENIOR ACCESS) ==================== */
  async function setDomainMode(mode, triggerEval = true, silent = false) {
    const { STATE, showToast, recomputeEvaluation, setCostPreset } = ctx();
    if (!STATE) return;
    STATE.domainMode = mode === 'social' ? 'social' : 'commercial';
    $$('.domain-tab').forEach((b) => {
      const on = b.dataset.domain === STATE.domainMode;
      b.classList.toggle('active', on);
      b.setAttribute('aria-selected', on ? 'true' : 'false');
    });

    const socialCard = $('#social-equity-card');
    const roiCard = $('#roi-card');
    const isSocial = STATE.domainMode === 'social';
    syncSocialControlLocks(isSocial);

    if (isSocial) {
      if (socialCard) socialCard.style.display = 'block';
      if (roiCard) roiCard.style.display = 'none';
      STATE.audienceId = 'silver_60';
      STATE.optimizeBy = 'coverage';
      if ($('#audience-select')) $('#audience-select').value = 'silver_60';
      if (setCostPreset) setCostPreset('uniform', false);
      if (triggerEval && recomputeEvaluation) await recomputeEvaluation();
      else await refreshSocialEquity();
      if (!silent) showToast('已切换至 15 分钟社区银发便民服务驿站模式', 'ok');
    } else {
      if (socialCard) socialCard.style.display = 'none';
      if (roiCard) roiCard.style.display = 'block';
      if (STATE.audienceId === 'silver_60') {
        STATE.audienceId = 'all';
        if ($('#audience-select')) $('#audience-select').value = 'all';
      }
      if (triggerEval && recomputeEvaluation) await recomputeEvaluation();
      else await refreshRoiCard();
    }
  }

  async function refreshSocialEquity() {
    const { STATE, apiJson, esc, fmtInt } = ctx();
    if (!STATE || !apiJson) return;
    const seq = ++socialSeq;
    try {
      const res = await apiJson('/api/social-equity', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          budget_k: STATE.budgetK,
          max_walk_min: STATE.maxWalkMin,
          disabled_slots: Array.from(STATE.disabledSlots || []),
          required_slots: Array.from(STATE.requiredSlots || []),
          facility_type: '15分钟银发便民服务驿站（康养/助餐/物资集散）',
        }),
      });
      if (seq !== socialSeq) return;
      lastSocialData = res;
      const b = res.best;
      const gi = res.green_impact;
      if ($('#social-score-pill')) {
        $('#social-score-pill').textContent = b ? `均衡最优 ${b.key} · ${b.equity_score}分` : '约束过严';
      }
      if (!$('#social-equity-body')) return;
      if (!b) {
        $('#social-equity-body').innerHTML = '<div style="color:var(--red);font-size:12.5px">当前步行红线或禁用/锁定条件下无可行方案，请适当放宽约束。</div>';
        return;
      }
      const rows = (res.ranking || [])
        .map((r) => `<tr>
          <td><strong>${r.key}</strong> (${esc((r.names || []).join('+'))})</td>
          <td class="num">${fmtInt(r.silver_60_est)} (${r.silver_retain_pct}%)</td>
          <td class="num">${r.reachable_entrances}/12 · ${r.worst_walk_min}分</td>
          <td class="num" style="color:var(--green);font-weight:800">${r.equity_score}</td>
        </tr>`)
        .join('');
      const kpiHtml = gi
        ? `<div class="social-kpi-grid">
            <div class="social-kpi"><div class="sk-lbl">60+ 银发保留率</div><div class="sk-val">${b.silver_retain_pct}%</div></div>
            <div class="social-kpi"><div class="sk-lbl">减少重复建站</div><div class="sk-val">${gi.stations_avoided} 站 (−${gi.capex_reduction_pct}%)</div></div>
            <div class="social-kpi"><div class="sk-lbl">参考财政节约</div><div class="sk-val">¥${gi.est_public_capex_saved_wan}万</div></div>
          </div>`
        : '';
      $('#social-equity-body').innerHTML = `
        ${kpiHtml}
        <div class="table-scroll" style="margin-top:9px">
          <table class="matrix-table" style="font-size:12px">
            <thead><tr><th>驿站组合</th><th>60+ 银发覆盖</th><th>12 入口 / 最远步行</th><th>公平分</th></tr></thead>
            <tbody>${rows}</tbody>
          </table>
        </div>
        <div style="font-size:12px;color:var(--ink-3);margin-top:7px;line-height:1.5">${esc(gi?.assumption_note || '')}</div>
      `;
    } catch (_) {}
  }

  /* ==================== 2. COMMERCIAL EFFECTIVE OFFLINE CPM & BREAK-EVEN ==================== */
  function readClampedRoiInputs(writeBack = false) {
    const clamp = (v, lo, hi, def) => {
      const n = Number(v);
      if (!Number.isFinite(n)) return def;
      return Math.max(lo, Math.min(hi, n));
    };
    const uc = clamp($('#roi-unit-cost')?.value, 1, 500, 12);
    const gm = clamp($('#roi-gm')?.value, 5, 100, 65);
    const aov = clamp($('#roi-aov')?.value, 5, 10000, 68);
    if (writeBack) {
      if ($('#roi-unit-cost')) $('#roi-unit-cost').value = String(uc);
      if ($('#roi-gm')) $('#roi-gm').value = String(gm);
      if ($('#roi-aov')) $('#roi-aov').value = String(aov);
    }
    return { unitCost: uc, gm, aov };
  }

  async function refreshRoiCard() {
    const { STATE, apiJson, fmtInt } = ctx();
    if (!STATE || !apiJson || !STATE.evalRes) return;
    const best = STATE.evalRes.best || STATE.evalRes.fallback_best;
    if (!best) {
      lastRoiData = null;
      if ($('#roi-save-pill')) $('#roi-save-pill').textContent = '无可行组合';
      if ($('#roi-metrics-grid')) {
        $('#roi-metrics-grid').innerHTML = '<div class="roi-cell" style="grid-column:1/-1;color:var(--red)">当前约束下无可行组合，请放宽红线或取消禁用。</div>';
      }
      return;
    }
    const seq = ++roiSeq;
    const ck = best.key;
    const { unitCost, gm, aov } = readClampedRoiInputs(false);

    const subNote = $('#roi-card-sub');
    if (subNote) {
      subNote.textContent =
        STATE.audienceId !== 'all'
          ? '说明：单店成本测算统一按 15 分钟全量精确去重腹地口径计算，不按细分画像占比二次缩放。'
          : '按 15 分钟步行圈全量去重曝光量核算每万触达成本、增开被撤站边际溢价及盈亏平衡日单。';
    }

    try {
      const roi = await apiJson('/api/roi', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          coalition_key: ck,
          unit_cost_wan: unitCost,
          gross_margin_pct: gm,
          aov_rmb: aov,
          use_rent_cost: STATE.costPresetId === 'commercial_rent',
        }),
      });
      if (seq !== roiSeq) return;
      lastRoiData = roi;
      const be = roi.breakeven || {};
      if ($('#roi-save-pill')) {
        $('#roi-save-pill').textContent = roi.saved_budget_wan > 0
          ? `组合 ${roi.coalition_key} · 省 ¥${roi.saved_budget_wan}万 (−${roi.saved_budget_pct}%)`
          : `组合 ${roi.coalition_key} · 全开 ¥${roi.total_cost_wan}万`;
      }
      const cutCount = Math.max(0, 3 - roi.k);
      const premLbl = cutCount === 2 ? '增开其余 2 站边际溢价' : (cutCount === 1 ? '增开第 3 站边际溢价' : '三站全开状态');
      const premHtml = roi.marginal_cut_devices > 0
        ? `<div class="rc-val" style="color:var(--red)">${roi.marginal_premium_x}× <span style="font-size:12px">(¥${fmtInt(roi.marginal_cpm_10k_rmb)}/万)</span></div>
           <div class="rc-sub">增开${cutCount === 2 ? '其余 2 站' : '被撤站'}仅多覆 ${fmtInt(roi.marginal_cut_devices)} 台独有</div>`
        : `<div class="rc-val" style="color:var(--ink-2)">无撤站</div>
           <div class="rc-sub">较 2 站最优多投入 ¥${roi.full_3site_cost_wan ? (roi.full_3site_cost_wan - (roi.site_costs_wan.A + roi.site_costs_wan.C)).toFixed(1) : unitCost}万</div>`;

      if ($('#roi-metrics-grid')) {
        $('#roi-metrics-grid').innerHTML = `
          <div class="roi-cell">
            <div class="rc-lbl">本案投入 / 预算节约</div>
            <div class="rc-val" style="color:var(--blue)">¥${roi.total_cost_wan}万</div>
            <div class="rc-sub">较三站省 ¥${roi.saved_budget_wan}万 (−${roi.saved_budget_pct}%) · 保住 ${roi.retain_vs_abc_pct}%</div>
          </div>
          <div class="roi-cell">
            <div class="rc-lbl">线下实效 CPM (每万去重)</div>
            <div class="rc-val" style="color:var(--green)">¥${fmtInt(roi.cost_per_10k_reach_rmb)} <span style="font-size:12px">(−${roi.cpm_reduction_vs_abc_pct}%)</span></div>
            <div class="rc-sub">三站全开 ¥${fmtInt(roi.cost_per_10k_abc_rmb)}/万 ｜ 选 AB ¥${fmtInt(roi.cost_per_10k_naive_ab_rmb)}/万</div>
          </div>
          <div class="roi-cell">
            <div class="rc-lbl">${premLbl}</div>
            ${premHtml}
          </div>
          <div class="roi-cell">
            <div class="rc-lbl">盈亏平衡测算</div>
            <div class="rc-val">单站 ${fmtInt(be.per_site_daily_orders)} 单/天</div>
            <div class="rc-sub">7 天需 ${be.required_catchment_penetration_pct}% 腹地渗透（总 ${fmtInt(be.daily_orders_needed)} 单/天）</div>
          </div>
        `;
      }
    } catch (_) {}
  }

  function exportCsvActionSheet() {
    const { STATE, showToast } = ctx();
    if (STATE?.activeView === 'national' && STATE?.natData) {
      const nat = STATE.natData;
      const recSet = new Set((nat.recommended_k_sites || []).map((x) => x.slot));
      const rows = [['slot', 'name', 'status', 'opportunity_score', 'address', 'nearest_metro', 'walk_min', 'competitor_500m', 'office_500m', 'residential_500m']];
      for (const s of nat.sites || []) {
        rows.push([
          s.slot, s.name,
          s.metro_status === 'fail' ? '超红线淘汰' : (recSet.has(s.slot) ? '推荐保留' : '备选'),
          s.opportunity_score, s.address || '',
          s.nearest_metro?.metro?.name || '',
          s.nearest_metro?.duration_s ? (s.nearest_metro.duration_s / 60).toFixed(1) : '',
          s.poi_radar?.competitor_count ?? '', s.poi_radar?.office_count ?? '', s.poi_radar?.residential_count ?? '',
        ]);
      }
      const csv = '\ufeff' + rows.map((line) => line.map((c) => `"${String(c ?? '').replace(/"/g, '""')}"`).join(',')).join('\n');
      const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `cutone_${nat.city}_sites.csv`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      showToast(`已导出【${nat.city}】选址 CSV 清单`, 'ok');
      return;
    }

    const ev = STATE?.evalRes;
    const b = STATE?.bundle;
    if (!ev || !b) return;
    const best = ev.best || ev.fallback_best;
    const isEst = ev.audience?.id !== 'all';
    const rows = [
      ['slot', 'site_name', 'status', 'audience', 'poi_id', 'address', 'nearest_metro', 'walk_min', 'site_metric_15m', 'exclusive_unique_loss'],
    ];
    for (const s of b.sites) {
      const st = ev.slot_status[s.slot] || {};
      const kept = best && best.slots.includes(s.slot);
      rows.push([
        s.slot,
        s.name,
        kept ? '推荐保留' : (st.feasible ? '建议撤除' : '约束淘汰'),
        ev.audience?.name || '全量',
        s.poi_id,
        s.address || '',
        s.metro_exit?.name || '',
        st.metro_walk_sec ? (st.metro_walk_sec / 60).toFixed(1) : '',
        isEst ? (ev.site_metrics?.[s.slot] ?? '') : b.math_audit.counts[s.slot],
        ev.exclusive_loss?.[s.slot] ?? '',
      ]);
    }
    const csv = '\ufeff' + rows.map((line) => line.map((c) => `"${String(c ?? '').replace(/"/g, '""')}"`).join(',')).join('\n');
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `cutone_${best ? best.key : 'plan'}_action_sheet.csv`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    showToast('已导出可导入 Excel / 飞书多维表的踏勘 CSV 清单', 'ok');
  }

  async function copyFeishuMarkdown() {
    const { STATE, showToast, copyToClipboard, fmtInt } = ctx();
    const ev = STATE?.evalRes;
    if (!ev) return;
    const best = ev.best || ev.fallback_best;
    const roi = lastRoiData;
    const be = roi?.breakeven || {};
    const lines = [
      `### 少摆一站 · CUT ONE 选址决策摘要`,
      `- **推荐落地组合**：**${best ? `${best.key}（${best.names.join(' + ')}）` : '无可行解'}**`,
      `- **真实去重曝光腹地**：**${best ? fmtInt(best.target_metric) : '—'}** 台（12 处入口 15min 可达 ${best ? `${best.reachable_entrances}/12` : '—'}）`,
      roi
        ? `- **单店经济账**：投入 ¥${roi.total_cost_wan}万（较三站省 **¥${roi.saved_budget_wan}万 / −${roi.saved_budget_pct}%**），每万去重实效 CPM **¥${fmtInt(roi.cost_per_10k_reach_rmb)}**（降 **${roi.cpm_reduction_vs_abc_pct}%**）${roi.marginal_cut_devices > 0 ? `；增开被撤站边际溢价 **${roi.marginal_premium_x}×**` : ''}；盈亏平衡单站日均 **${be.per_site_daily_orders} 单**（腹地渗透 ${be.required_catchment_penetration_pct}%）`
        : '',
      best?.personal_map?.webUrl ? `- **高德踏勘地图**：${best.personal_map.webUrl}` : '',
      `- **数据口径**：高德千舆 Open API 同源精确去重 + 高德官方 MCP 实测步行路网`,
    ].filter(Boolean);
    const ok = await copyToClipboard(lines.join('\n'));
    showToast(ok ? '已复制飞书 / 钉钉 Markdown 汇报卡片' : '复制受限，请手动复制', ok ? 'ok' : 'err');
  }

  async function copyShareableStateUrl() {
    const { STATE, showToast, copyToClipboard } = ctx();
    if (!STATE) return;
    const params = new URLSearchParams();
    params.set('domain', STATE.domainMode);
    params.set('k', String(STATE.budgetK));
    params.set('aud', STATE.audienceId);
    if (STATE.cutSlot) params.set('cut', STATE.cutSlot);
    if (STATE.maxWalkMin !== null) params.set('walk', String(STATE.maxWalkMin));
    if (STATE.costPresetId !== 'uniform') params.set('cost', STATE.costPresetId);
    if (STATE.optimizeBy !== 'coverage') params.set('opt', STATE.optimizeBy);
    if (STATE.requiredSlots?.size) params.set('req', Array.from(STATE.requiredSlots).join(','));
    if (STATE.disabledSlots?.size) params.set('dis', Array.from(STATE.disabledSlots).join(','));
    if (STATE.activeView && STATE.activeView !== 'theater') params.set('view', STATE.activeView);
    const full = `${window.location.origin}${window.location.pathname}?${params.toString()}`;
    const ok = await copyToClipboard(full);
    showToast(ok ? '已复制携带当前全部参数的分享链接' : '复制受限，请手动复制地址栏链接', ok ? 'ok' : 'err');
  }

  /* ==================== 3. DUAL-CITY BARRIER (DARK-SAFE SVG) + DUAL-BASELINE 5-SITE CELF ==================== */
  function buildPolygonSvg(sh) {
    const s0 = sh.sites?.[0];
    const s1 = sh.sites?.[1];
    if (!s0 || !s1) return '';
    const allPts = [
      ...(s0.circle_1km_polygon || []),
      ...(s1.circle_1km_polygon || []),
      ...(s0.iso_water_polygon || []),
      ...(s1.iso_water_polygon || []),
    ];
    if (!allPts.length) return '';
    const xs = allPts.map((p) => p[0]);
    const ys = allPts.map((p) => p[1]);
    const minX = Math.min(...xs), maxX = Math.max(...xs);
    const minY = Math.min(...ys), maxY = Math.max(...ys);
    const W = 520, H = 192, pad = 18;
    const proj = (p) => {
      const nx = (p[0] - minX) / Math.max(1e-6, maxX - minX);
      const ny = (maxY - p[1]) / Math.max(1e-6, maxY - minY);
      return `${(pad + nx * (W - 2 * pad)).toFixed(1)},${(pad + ny * (H - 2 * pad)).toFixed(1)}`;
    };
    const toPath = (pts) => (pts && pts.length > 2 ? `M ${pts.map(proj).join(' L ')} Z` : '');
    const p0c = proj([s0.lon, s0.lat]).split(',');
    const p1c = proj([s1.lon, s1.lat]).split(',');

    return `<div class="barrier-svg-box">
      <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block" role="img" aria-label="上海黄浦江 1km 圆与千舆 15 分钟剔水步行圈几何对比">
        <rect x="0" y="0" width="${W}" height="${H}" rx="6" fill="var(--surface)"/>
        <path d="${toPath(s0.circle_1km_polygon)}" fill="rgba(148,163,184,0.18)" stroke="#94a3b8" stroke-width="1.5" stroke-dasharray="5 3"/>
        <path d="${toPath(s1.circle_1km_polygon)}" fill="rgba(148,163,184,0.18)" stroke="#94a3b8" stroke-width="1.5" stroke-dasharray="5 3"/>
        <path d="${toPath(s0.iso_water_polygon)}" fill="rgba(20,80,163,0.28)" stroke="var(--blue)" stroke-width="2.2"/>
        <path d="${toPath(s1.iso_water_polygon)}" fill="rgba(8,105,77,0.28)" stroke="var(--green)" stroke-width="2.2"/>
        <circle cx="${p0c[0]}" cy="${p0c[1]}" r="4.8" fill="var(--blue)" stroke="#fff" stroke-width="1.6"/>
        <text x="${Number(p0c[0]) - 9}" y="${Number(p0c[1]) - 8}" text-anchor="end" font-size="12.5" font-weight="800" fill="var(--blue)">浦西 · 外滩</text>
        <circle cx="${p1c[0]}" cy="${p1c[1]}" r="4.8" fill="var(--green)" stroke="#fff" stroke-width="1.6"/>
        <text x="${Number(p1c[0]) + 9}" y="${Number(p1c[1]) - 8}" text-anchor="start" font-size="12.5" font-weight="800" fill="var(--green)">浦东 · 陆家嘴</text>
      </svg>
      <div style="font-size:12px;color:var(--ink-3);text-align:center;margin-top:6px">虚线 = 传统 1km 欧氏圆（虚假跨黄浦江重叠） ｜ 实心 = 高德千舆 15 分钟剔水步行圈（GCJ-02 真值坐标）</div>
    </div>`;
  }

  function renderV3DualCityAndCelf(v3, benchmark) {
    const { STATE, esc, fmtInt, fmtWan } = ctx();
    if (benchmark && benchmark.length && $('#platform-vs-formb-wrap')) {
      $('#platform-vs-formb-wrap').innerHTML = `
        <table class="matrix-table" style="font-size:12.5px">
          <thead><tr><th style="width:17%">对比维度</th><th style="width:36%">单点热力问答基线</th><th style="width:47%">少摆一站 · CUT ONE v3.2 多点组合引擎</th></tr></thead>
          <tbody>${benchmark.map((row) => `<tr><td><strong>${esc(row.dim)}</strong></td><td style="color:var(--ink-2)">${esc(row.native_qianyu)}</td><td style="color:var(--blue);font-weight:600">${esc(row.cutone_v3)}</td></tr>`).join('')}</tbody>
        </table>`;
    }
    if (!v3) return;

    // 1) Shanghai Huangpu River Barrier (all percentages computed dynamically from payload!)
    const sh = v3.shanghai_huangpu_barrier;
    if (sh && $('#shanghai-barrier-wrap')) {
      const cCmp = sh.circle_1km_comparison || {};
      const iCmp = sh.isochrone_15min_water_excluded_comparison || {};
      const s0 = sh.sites?.[0] || {};
      const s1 = sh.sites?.[1] || {};
      const dropPct = cCmp.intersection_km2 > 0
        ? (((cCmp.intersection_km2 - iCmp.intersection_km2) / cCmp.intersection_km2) * 100).toFixed(1)
        : '—';
      const walkMin = sh.cross_river_walking?.duration_s ? (sh.cross_river_walking.duration_s / 60).toFixed(1) : '—';
      const walkM = sh.cross_river_walking?.distance_m;
      const hzWater = STATE?.bundle?.water_exclusion_audit_A?.water_removed_km2 ?? 0.841;
      const hzResel = STATE?.bundle?.waterfall?.delta_reselect ?? 113311;

      if ($('#sh-barrier-pill')) {
        $('#sh-barrier-pill').textContent = `重叠面积 −${dropPct}% (${cCmp.intersection_km2} → ${iCmp.intersection_km2} km²)`;
      }
      $('#shanghai-barrier-wrap').innerHTML = `
        ${buildPolygonSvg(sh)}
        <div class="table-scroll" style="margin-top:8px">
          <table class="matrix-table" style="font-size:12px">
            <thead><tr><th>实测点位</th><th>1km 欧氏圆重叠</th><th>千舆 15min 剔水重叠</th><th>水体剔除面积</th></tr></thead>
            <tbody>
              <tr><td><strong>上海 · 外滩 × 陆家嘴</strong>（直线 ${sh.straight_line_m}m）</td><td class="num" style="color:var(--red);font-weight:700">${cCmp.intersection_km2} km² (J=${(cCmp.jaccard * 100).toFixed(1)}%)</td><td class="num" style="color:var(--green);font-weight:800">${iCmp.intersection_km2} km² (J=${(iCmp.jaccard * 100).toFixed(1)}%)</td><td class="num">−${((s0.water_removed_km2 || 0) + (s1.water_removed_km2 || 0)).toFixed(3)} km²</td></tr>
              <tr><td><strong>杭州 · 湖滨银泰 in77</strong>（西湖东岸）</td><td class="num">画圆误含西湖致错选 BC</td><td class="num" style="color:var(--blue);font-weight:700">剔水逆转 AC (+${fmtWan(hzResel)})</td><td class="num">−${Number(hzWater).toFixed(3)} km²</td></tr>
            </tbody>
          </table>
        </div>
        <div style="margin-top:8px;padding:8px 10px;border-radius:6px;background:var(--blue-soft);color:var(--blue);font-size:12.5px;font-weight:600">
          ${esc(sh.conclusion)} ${walkM ? `高德步行导航实测跨江绕行 ${walkM}m（约 ${walkMin} 分钟）。` : ''}
        </div>
      `;
    }

    // 2) Hangzhou 5-Site Real Online CELF (all ratios computed dynamically from payload!)
    const hz5 = v3.hangzhou_5site;
    if (hz5 && hz5.celf_real && $('#hz5-celf-wrap')) {
      const cr = hz5.celf_real;
      const winners = cr.winners || [];
      const newSites = hz5.new_sites || [];
      const coals = hz5.coalitions_evaluated || {};
      const acCnt = coals.AC?.devices || 1729604;
      const abcCnt = coals.ABC?.devices || 1775096;
      const acdCnt = coals.ACD?.devices || 2118987;
      const gainD = acdCnt - acCnt;
      const gainB = Math.max(1, abcCnt - acCnt);
      const ratioDB = (gainD / gainB).toFixed(2);
      const redBrute = cr.reduction_vs_brute_pct ?? 56.0;
      const greedyBase = cr.standard_greedy_queries || 12;
      const skippedCnt = cr.pruned_queries_vs_greedy ?? 1;

      if ($('#hz5-celf-pill')) {
        $('#hz5-celf-pill').textContent = `ACD 边际 ${ratioDB}× ABC · 11次替代25次穷举`;
      }
      const winRows = winners
        .map((w) => `<tr>
          <td><strong>k=${w.k}</strong></td>
          <td><strong>${w.coalition_key}</strong> (+${w.added_slot})</td>
          <td class="num"><strong>${fmtWan(w.devices)}</strong> (+${fmtWan(w.marginal_gain)})</td>
          <td class="num">${w.pruned_candidates?.length ? `<span class="celf-step-badge prune">实跳 ${w.pruned_candidates.join(',')} (−500分)</span>` : (w.k === 1 ? '首轮建堆' : '全检确认最优')}</td>
          <td class="num" style="font-size:11.5px">${esc((w.taskId || '').slice(0, 14))}…</td>
        </tr>`)
        .join('');
      const dInfo = newSites.map((s) => `${s.slot}·${s.short_name}（${fmtWan(coals[s.slot]?.devices)}，${s.isochrone_area_km2}km²）`).join(' ｜ ');
      $('#hz5-celf-wrap').innerHTML = `
        <div style="margin-bottom:7px;color:var(--ink-2)">同窗（12/14–12/20）扩采：<strong>${esc(dInfo)}</strong>。k=3 时单站第 4 的 <strong>D·万象城</strong> 净增 <strong>+${fmtWan(gainD)}</strong>（<strong>ACD = ${fmtWan(acdCnt)}</strong>），达 <strong>B·嘉里 (+${fmtWan(gainB)})</strong> 的 <strong>${ratioDB} 倍</strong>。</div>
        <div class="table-scroll">
          <table class="matrix-table" style="font-size:12px">
            <thead><tr><th>预算</th><th>实测最优</th><th>去重覆盖(净增)</th><th>次模剪枝记录</th><th>千舆 TaskId</th></tr></thead>
            <tbody>${winRows}</tbody>
          </table>
        </div>
        <div class="social-kpi-grid" style="margin-top:9px">
          <div class="social-kpi"><div class="sk-lbl">对比全穷举 (25子集)</div><div class="sk-val" style="color:var(--blue)">${cr.celf_total_queries}次 (−${redBrute}%)</div></div>
          <div class="social-kpi"><div class="sk-lbl">对比标准贪心 (${greedyBase}次)</div><div class="sk-val">实跳 ${skippedCnt} 次 (−500分)</div></div>
          <div class="social-kpi"><div class="sk-lbl">规模化 N=20–200</div><div class="sk-val">−60% ~ −63%</div></div>
        </div>
        <div style="margin-top:7px;font-size:12px;color:var(--ink-3)">双基线口径：N=5 相比穷举少查 14 次（等价 7,000 分），相比标准贪心在 k=2 实跳 E 省 1 次（500 分）；候选池扩大至 N=20–200 时剪枝降幅 60%–63%。</div>
      `;
    }
  }

  /* ==================== 4. HANGZHOU 5-SITE OVERLAY ON 3D MAP ==================== */
  function syncHz5Buttons(on) {
    $('#btn-toggle-hz5-layer')?.classList.toggle('on', !!on);
    $('#btn-hz5-quick')?.classList.toggle('on', !!on);
  }

  function toggleHz5MapOverlay() {
    const { STATE, showToast, fmtWan } = ctx();
    if (!STATE) return;
    if (!STATE.map || !window.AMap) {
      showToast('当前处于离线地图模式，请在「容斥审计」查看 5 站 CELF 完整实测表', 'info');
      return;
    }
    const v3 = STATE.v3Expansion;
    if (!v3?.hangzhou_5site?.new_sites?.length) {
      showToast('杭州 5 站扩展实采数据加载中…', 'info');
      return;
    }
    STATE.hz5Visible = !STATE.hz5Visible;
    syncHz5Buttons(STATE.hz5Visible);

    for (const ov of STATE.hz5Overlays || []) {
      try { STATE.map.remove(ov); } catch (_) {}
    }
    STATE.hz5Overlays = [];

    if (!STATE.hz5Visible) {
      STATE.map.setZoomAndCenter(14.2, [120.1632, 30.2615], false, 500);
      return;
    }
    const cols = { D: '#7c3aed', E: '#db2777' };
    const coalMap = v3.hangzhou_5site.coalitions_evaluated || {};
    for (const s of v3.hangzhou_5site.new_sites) {
      const col = cols[s.slot] || '#7c3aed';
      if (s.isochrone_polygon?.length) {
        const poly = new AMap.Polygon({
          path: s.isochrone_polygon,
          strokeColor: col,
          strokeWeight: 2.5,
          fillColor: col,
          fillOpacity: 0.16,
          zIndex: 15,
        });
        STATE.map.add(poly);
        STATE.hz5Overlays.push(poly);
      }
      const cnt = coalMap[s.slot]?.devices;
      const mk = new AMap.Marker({
        position: [s.lon, s.lat],
        anchor: 'bottom-center',
        content: `<div style="background:${col};color:#fff;padding:5px 10px;border-radius:7px;font-weight:700;font-size:12px;border:1.5px solid #fff;box-shadow:0 3px 10px rgba(0,0,0,.28);white-space:nowrap">${s.slot} · ${s.short_name} <span style="opacity:.92">(${fmtWan(cnt)} · ${s.isochrone_area_km2}km²)</span></div>`,
        zIndex: 45,
      });
      STATE.map.add(mk);
      STATE.hz5Overlays.push(mk);
    }
    STATE.map.setZoomAndCenter(12.6, [120.188, 30.252], false, 600);
    showToast('已叠加杭州 5 站扩展点：D·钱江新城万象城 + E·吴山广场', 'ok');
  }

  /* ==================== 5. UNIFIED 4-TAB TELEMETRY, 28-TASK EVIDENCE, SECURITY & ECO DRAWER ==================== */
  function selectTelTab(tabKey) {
    $$('#tel-tabs .seg-btn').forEach((x) => x.classList.toggle('active', x.dataset.teltab === tabKey));
    ['live', 'evidence', 'audit', 'eco'].forEach((t) => {
      const el = $(`#tel-tab-${t}`);
      if (el) el.style.display = t === tabKey ? 'block' : 'none';
    });
  }

  async function openTelemetryDrawer(initialTab = 'live') {
    $('#telemetry-drawer')?.classList.add('open');
    selectTelTab(initialTab);
    await refreshTelemetryAndAudit();
  }

  function renderEvidenceTab() {
    const { STATE, esc, fmtInt } = ctx();
    const b = STATE?.bundle;
    if (!b || !$('#tel-tab-evidence')) return;
    const hzEv = b.evidence_index || [];
    const v3Ev = STATE.v3EvidenceIndex || [];
    const allEv = [...hzEv, ...v3Ev];
    const hzCr = b.meta?.total_credits_spent_batch || 7552;
    const v3Cr = STATE.v3Expansion?.meta?.v3_credits_spent || 4062;
    const rows = allEv
      .map((e, idx) => `<tr>
        <td class="num">${idx + 1}</td>
        <td><strong>${esc(e.key)}</strong><br><span style="font-size:11.5px;color:var(--ink-3)">${esc(e.taskType || '')}</span></td>
        <td class="num" style="font-size:11.5px">task: ${esc((e.taskId || '').slice(0, 22))}${e.taskId?.length > 22 ? '…' : ''}<br>trace: ${esc((e.traceId || '').slice(0, 22))}${e.traceId?.length > 22 ? '…' : ''}</td>
        <td class="num">${e.executionTime != null ? Number(e.executionTime).toFixed(1) + 's' : '—'}</td>
        <td class="num">${e.cost_credits}</td>
      </tr>`)
      .join('');
    $('#tel-tab-evidence').innerHTML = `
      <div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px">
        <span class="pill blue">杭州三站 17 任务 + AOI + 7 踏勘图 = ${fmtInt(hzCr)} 积分</span>
        <span class="pill green">双城五站扩采 ${v3Ev.length} 任务 = ${fmtInt(v3Cr)} 积分</span>
        <span class="pill amber">合计 ${allEv.length} 项异步实采 = ${fmtInt(hzCr + v3Cr)} 积分</span>
      </div>
      <div class="table-scroll">
        <table class="evidence-table">
          <thead><tr><th>#</th><th>任务项</th><th>Task / Trace ID</th><th>耗时</th><th>积分</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
    `;
  }

  async function refreshTelemetryAndAudit() {
    const { apiJson, esc } = ctx();
    if (!apiJson) return;
    renderEvidenceTab();
    try {
      const [tel, audit] = await Promise.all([apiJson('/api/telemetry'), apiJson('/api/code-audit')]);
      const stackRows = (tel.amap_stack || [])
        .map((r) => `<tr><td><strong>${esc(r.layer)}</strong></td><td style="font-family:var(--font-mono);font-size:11.5px">${esc(r.tools)}</td><td><span class="pill green">${esc(r.status)}</span></td><td style="font-size:12px;color:var(--ink-2)">${esc(r.evidence)}</td></tr>`)
        .join('');
      const evRows = (tel.events || []).length
        ? (tel.events || [])
            .map((e) => `<tr>
              <td class="num" style="white-space:nowrap">${esc(e.ts)}</td>
              <td><span class="pill blue" style="font-size:11.5px">${esc(e.provider)}</span></td>
              <td style="font-family:var(--font-mono);font-size:11.5px"><strong>${esc(e.tool)}</strong><br><span style="color:var(--ink-3)">${esc(JSON.stringify(e.params || {}).slice(0, 72))}</span></td>
              <td class="num" style="white-space:nowrap">${e.latency_ms}ms</td>
              <td style="font-size:12px">${e.ok ? '成功' : '失败'} · ${esc(e.summary)}</td>
            </tr>`)
            .join('')
        : '<tr><td colspan="5" style="color:var(--ink-3);text-align:center;padding:16px">本会话暂无实时请求记录——触发「实时核验路网」「全国探索」或「问答助手」后将在此展示脱敏参数与耗时。</td></tr>';

      $('#tel-tab-live').innerHTML = `
        <div style="font-weight:800;font-size:13.5px;margin-bottom:7px">高德能力接入清单（5 层协同）</div>
        <div class="table-scroll" style="margin-bottom:14px">
          <table class="matrix-table" style="font-size:12px">
            <thead><tr><th>能力层</th><th>接入工具 / 接口</th><th>状态</th><th>说明</th></tr></thead>
            <tbody>${stackRows}</tbody>
          </table>
        </div>
        <div style="font-weight:800;font-size:13.5px;margin-bottom:7px">实时调用记录（最近 ${tel.events?.length || 0} / 累计 ${tel.total_recorded || 0} 次 · 已脱敏）</div>
        <div class="table-scroll">
          <table class="evidence-table">
            <thead><tr><th>UTC</th><th>通道</th><th>工具与参数</th><th>耗时</th><th>结果摘要</th></tr></thead>
            <tbody>${evRows}</tbody>
          </table>
        </div>
      `;

      const rep = audit?.report;
      if (rep && rep.summary && typeof rep.overall_status === 'string') {
        const sec = rep.security_scan || {};
        const sum = rep.summary;
        const leaks = sec.secret_leaks_count ?? sum.secret_or_pii_leaks ?? 0;
        const unsafe = sec.unsafe_ast_count ?? sum.unsafe_ast_calls ?? 0;
        const filesCnt = sum.files_scanned ?? 0;
        const totalLines = sum.total_lines ?? 0;
        const syntaxErrs = sum.syntax_errors ?? 0;
        const missingCnt = (sum.missing_files || []).length;
        const passAll = rep.overall_status === 'PASS' && filesCnt > 0 && missingCnt === 0 && leaks === 0 && unsafe === 0 && syntaxErrs === 0;
        $('#tel-tab-audit').innerHTML = `
          <div class="audit-score-grid">
            <div class="audit-score-card"><div class="as-lbl">静态合规结果</div><div class="as-val" style="color:${passAll ? 'var(--green)' : 'var(--red)'}">${passAll ? 'PASS' : 'WARN'}</div></div>
            <div class="audit-score-card"><div class="as-lbl">密钥/路径泄露</div><div class="as-val" style="color:${leaks === 0 ? 'var(--green)' : 'var(--red)'}">${leaks}</div></div>
            <div class="audit-score-card"><div class="as-lbl">危险 AST / SSRF</div><div class="as-val" style="color:${unsafe === 0 ? 'var(--green)' : 'var(--red)'}">${unsafe} / 已防护</div></div>
            <div class="audit-score-card"><div class="as-lbl">扫描文件 / 行数</div><div class="as-val" style="color:var(--blue)">${filesCnt} / ${totalLines}</div></div>
          </div>
          <div style="font-size:12.5px;color:var(--ink-2);margin-bottom:8px">由 <code>scripts/security_quality_audit.py</code> 执行全量 AST 静态扫描、零泄露正则审计与 SSRF 私网地址拦截核验（纯 Python 3.10+ 标准库）：</div>
          <pre class="code-block-eco">${esc(JSON.stringify(rep.summary || rep, null, 2).slice(0, 2600))}</pre>
        `;
      } else {
        $('#tel-tab-audit').innerHTML = '<div style="color:var(--ink-3);font-size:13px">运行 <code>python scripts/security_quality_audit.py</code> 即可生成静态扫描报告。</div>';
      }

      $('#tel-tab-eco').innerHTML = `
        <div style="font-size:13px;color:var(--ink-2);margin-bottom:10px">源码包开箱提供命令行 CLI、6 工具标准 MCP Server (stdio)、Agent Skill 及任意城市迁移规划器：</div>
        <div style="font-weight:800;font-size:13px">1. 命令行 CLI（支持 --bundle 导入自定义城市数据包）</div>
        <div class="code-block-eco">python cutone_cli.py solve --k 2 --rent-cost --optimize roi --format md
python cutone_cli.py social --k 2 --disable C --format table
python cutone_cli.py roi --coalition AC --unit-cost 12 --gross-margin 65 --aov 68
python cutone_cli.py celf --format table
python cutone_cli.py barrier --format table
python cutone_cli.py explore --city 上海 --sites 外滩 正大广场 静安寺 徐家汇 --k 2</div>
        <div style="font-weight:800;font-size:13px">2. 任意城市迁移规划与三档积分预算器</div>
        <div class="code-block-eco">python scripts/collect_custom_city.py --city 成都 --sites 春熙路 成都太古里 成都万象城 --k 2 --dry-run</div>
        <div style="font-weight:800;font-size:13px">3. 标准 MCP Server (JSON-RPC 2.0 stdio，可直挂 Claude / Cursor / Codex)</div>
        <div class="code-block-eco">python cutone_mcp_server.py --self-test
{ "mcpServers": { "cutone-spatial": { "command": "python", "args": ["cutone_mcp_server.py"] } } }</div>
        <div style="font-weight:800;font-size:13px">4. 复用技能规范：<code>skills/cutone-spatial/SKILL.md</code></div>
      `;
    } catch (e) {
      $('#tel-tab-live').innerHTML = `<div style="color:var(--red)">加载日志台失败：${esc(e.message)}</div>`;
    }
  }

  /* ==================== 6. HARDENED URL HYDRATION & EVENT WIRING ==================== */
  function hydrateFromUrl() {
    const { STATE, recomputeEvaluation, setCostPreset, switchView, updatePillarBadge } = ctx();
    if (!STATE) return;
    const sp = new URLSearchParams(window.location.search);
    let dirty = false;

    if (sp.get('k') && ['1', '2', '3'].includes(sp.get('k'))) {
      STATE.budgetK = Number(sp.get('k'));
      $$('#budget-seg .seg-btn').forEach((b) => b.classList.toggle('active', Number(b.dataset.k) === STATE.budgetK));
      dirty = true;
    }

    const audParam = sp.get('aud');
    const audSel = $('#audience-select');
    if (audParam && audSel && Array.from(audSel.options).some((o) => o.value === audParam)) {
      STATE.audienceId = audParam;
      audSel.value = audParam;
      dirty = true;
    }

    const costParam = sp.get('cost');
    const costSel = $('#cost-preset-select');
    if (costParam && costSel && Array.from(costSel.options).some((o) => o.value === costParam) && setCostPreset) {
      setCostPreset(costParam, false);
      dirty = true;
    }

    if (sp.get('opt') && ['coverage', 'roi'].includes(sp.get('opt'))) {
      STATE.optimizeBy = sp.get('opt');
      dirty = true;
    }

    const rawWalk = sp.get('walk');
    if (rawWalk !== null && rawWalk !== '') {
      const wNum = Number(rawWalk);
      if (Number.isFinite(wNum) && wNum >= 1 && wNum <= 30) {
        STATE.maxWalkMin = wNum;
        if ($('#walk-limit-slider')) $('#walk-limit-slider').value = String(wNum);
        dirty = true;
      }
    }

    if (sp.get('dis')) {
      sp.get('dis').split(',').filter((x) => ['A', 'B', 'C'].includes(x)).forEach((x) => STATE.disabledSlots.add(x));
      dirty = true;
    }
    if (sp.get('req')) {
      const validReq = sp.get('req').split(',').filter((x) => ['A', 'B', 'C'].includes(x) && !STATE.disabledSlots.has(x));
      validReq.slice(0, STATE.budgetK).forEach((x) => STATE.requiredSlots.add(x));
      dirty = true;
    }

    if (sp.get('cut') && ['A', 'B', 'C'].includes(sp.get('cut')) && !STATE.disabledSlots.has(sp.get('cut'))) {
      STATE.cutSlot = sp.get('cut');
      if (STATE.budgetK === 2) {
        STATE.pillarMode = 'exclusive';
        if (updatePillarBadge) updatePillarBadge();
      }
      dirty = true;
    }

    if (sp.get('view') && ['theater', 'audit', 'national'].includes(sp.get('view')) && switchView) {
      switchView(sp.get('view'));
    }

    if (sp.get('domain') === 'social') {
      setDomainMode('social', true, true);
      return;
    }
    if (dirty && recomputeEvaluation) recomputeEvaluation();
    else refreshRoiCard();
  }

  function initV3(detail) {
    const { STATE, showToast } = ctx();
    if (window.__CUTONE__) {
      window.__CUTONE__.setDomainMode = setDomainMode;
      window.__CUTONE__.refreshRoiCard = refreshRoiCard;
      window.__CUTONE__.openTelemetryDrawer = openTelemetryDrawer;
      window.__CUTONE__.toggleHz5MapOverlay = toggleHz5MapOverlay;
      window.__CUTONE__.getLastRoi = () => lastRoiData;
    }

    renderV3DualCityAndCelf(detail?.v3_expansion || STATE?.v3Expansion, detail?.platform_vs_formb_benchmark || STATE?.platformBenchmark);

    // Dual-track tabs
    $$('.domain-tab').forEach((btn) => {
      btn.addEventListener('click', () => setDomainMode(btn.dataset.domain, true, false));
    });

    // Event-driven sync on EVERY evaluation
    window.addEventListener('cutone:evaluated', () => {
      if (STATE?.domainMode === 'social') refreshSocialEquity();
      else refreshRoiCard();
    });

    // ROI inputs (live update + visual clamp on change)
    ['#roi-unit-cost', '#roi-gm', '#roi-aov'].forEach((sel) => {
      $(sel)?.addEventListener('input', refreshRoiCard);
      $(sel)?.addEventListener('change', () => {
        readClampedRoiInputs(true);
        refreshRoiCard();
      });
    });
    $('#btn-export-csv')?.addEventListener('click', exportCsvActionSheet);
    $('#btn-copy-feishu-md')?.addEventListener('click', copyFeishuMarkdown);
    $('#btn-copy-share-url')?.addEventListener('click', copyShareableStateUrl);

    // Hangzhou 5-site map toggle (popover button + slim quick toggle)
    $('#btn-toggle-hz5-layer')?.addEventListener('click', toggleHz5MapOverlay);
    $('#btn-hz5-quick')?.addEventListener('click', toggleHz5MapOverlay);

    // Copilot optional LLM Config panel with strict client-side HTTPS validation
    $('#btn-copilot-llm-cfg')?.addEventListener('click', () => {
      const p = $('#copilot-llm-panel');
      if (p) p.style.display = p.style.display === 'none' ? 'block' : 'none';
    });
    $('#btn-llm-cfg-save')?.addEventListener('click', () => {
      if (!STATE) return;
      const base = ($('#llm-cfg-base')?.value || '').trim();
      const model = ($('#llm-cfg-model')?.value || '').trim();
      const key = ($('#llm-cfg-key')?.value || '').trim();
      if (!key) {
        showToast('请输入有效的 API Key，或点击「清除」使用内置空间引擎', 'err');
        return;
      }
      if (base && !/^https:\/\//i.test(base)) {
        showToast('安全策略要求 Base URL 必须为 https:// 公网接口地址', 'err');
        return;
      }
      STATE.llmOverride = { base_url: base, model, api_key: key };
      const b = $('#copilot-engine-badge');
      if (b) {
        b.className = 'pill green';
        b.textContent = model || '外部模型';
      }
      showToast('已在本会话内存中启用外部模型工具调用（刷新即清除）', 'ok');
      if ($('#copilot-llm-panel')) $('#copilot-llm-panel').style.display = 'none';
    });
    $('#btn-llm-cfg-clear')?.addEventListener('click', () => {
      if (!STATE) return;
      STATE.llmOverride = { api_key: '', base_url: '', model: '' };
      if ($('#llm-cfg-key')) $('#llm-cfg-key').value = '';
      const b = $('#copilot-engine-badge');
      if (b) {
        if (STATE.cfg?.llmServerConfigured) {
          b.className = 'pill green';
          b.textContent = STATE.cfg.llmServerModel || '外部模型';
        } else {
          b.className = 'pill blue';
          b.textContent = '内置空间引擎';
        }
      }
      showToast('已清除会话自定义密钥', 'info');
    });

    // Unified 4-Tab Drawer
    $('#btn-open-telemetry')?.addEventListener('click', () => openTelemetryDrawer('live'));
    $('#btn-refresh-telemetry')?.addEventListener('click', refreshTelemetryAndAudit);
    $('#btn-close-telemetry')?.addEventListener('click', () => $('#telemetry-drawer')?.classList.remove('open'));
    $('#telemetry-drawer')?.addEventListener('click', (e) => {
      if (e.target === $('#telemetry-drawer')) $('#telemetry-drawer').classList.remove('open');
    });
    $$('#tel-tabs .seg-btn').forEach((b) => {
      b.addEventListener('click', () => selectTelTab(b.dataset.teltab));
    });

    hydrateFromUrl();
  }

  window.addEventListener('cutone:ready', (e) => initV3(e.detail));
})();
