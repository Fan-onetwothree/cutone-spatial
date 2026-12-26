/* 少摆一站 · CUT ONE v3.2 — Frontend Core Engine */
(() => {
  'use strict';

  const CORRIDOR_REACH_MIN = 15.0; // Strictly decoupled from site-to-metro redline!

  const STATE = {
    cfg: null,
    bundle: null,
    demographics: null,
    costPresets: [],
    costPresetId: 'uniform',
    siteCosts: { A: 1.0, B: 1.0, C: 1.0 },
    optimizeBy: 'coverage', // 'coverage' | 'roi'
    celf: null,
    evalRes: null,
    evalSeq: 0,
    walkDebounceTimer: null,
    cutSlot: null,
    budgetK: 2,
    disabledSlots: new Set(),
    requiredSlots: new Set(),
    maxWalkMin: null,
    audienceId: 'all',
    liveMetroWalkSec: null,
    livePolylines: {},
    pillarMode: 'total', // 'total' | 'exclusive'
    prevPrismHeights: {},
    prismAnimRaf: null,
    prismThemeDark: false,
    showNaivePairwise: false,
    layers: {
      isoWater: true,
      aoi: true,
      isoRaw: false,
      circle1km: false,
      probes: true,
      pillars: true,
    },
    map: null,
    loca: null,
    prismLayer: null,
    probeInfoWin: null,
    mapOverlays: {
      isoWater: [],
      aoi: [],
      isoRaw: [],
      circle1km: [],
      probes: [],
      markers: [],
      routes: [],
    },
    natMap: null,
    natOverlays: [],
    natIsoPolygons: {},
    natData: null,
    natRunGen: 0,
    agentContext: null,
    agentHistory: [],
    agentBusy: false,
    llmOverride: { api_key: '', base_url: '', model: '' },
    domainMode: 'commercial',
    v3Expansion: null,
    v3EvidenceIndex: [],
    platformBenchmark: [],
    hz5Overlays: [],
    hz5Visible: false,
    mcWorker: null,
    mcVersion: 0,
    tourActive: false,
    tourIdx: 0,
    tourRunToken: 0,
    tourTimer: null,
    activeView: 'theater',
    dark: false,
  };

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  const TINY_NAME = { A: '湖滨', B: '嘉里', C: '武林' };
  const SLOT_CSS_VAR = { A: 'var(--blue)', B: 'var(--amber)', C: 'var(--green)' };
  const SLOT_HEX = { A: '#1557b0', B: '#b8730b', C: '#0e7c5c', D: '#7c3aed', E: '#db2777', F: '#0284c7' };

  function comboTiny(slots) {
    return (slots || []).map((sl) => TINY_NAME[sl] || sl).join('+');
  }

  function fmtInt(n) {
    if (n === null || n === undefined || Number.isNaN(Number(n))) return '—';
    return Math.round(Number(n)).toLocaleString('zh-CN');
  }

  function fmtWan(n) {
    if (n === null || n === undefined || Number.isNaN(Number(n))) return '—';
    const v = Number(n);
    if (Math.abs(v) >= 10000) return `${(v / 10000).toFixed(2)}万`;
    return fmtInt(v);
  }

  function fmtPct(r) {
    if (r === null || r === undefined || Number.isNaN(Number(r))) return '—';
    return `${(Number(r) * 100).toFixed(1)}%`;
  }

  function fmtSigned(n) {
    const v = Math.round(Number(n || 0));
    return (v >= 0 ? '+' : '−') + Math.abs(v).toLocaleString('zh-CN');
  }

  function esc(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function renderMdBold(str) {
    return esc(str)
      .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
      .replace(/`([^`]+)`/g, '<code>$1</code>');
  }

  function showToast(msg, kind = 'info', duration = 3400) {
    const root = $('#toast-root');
    if (!root) return;
    const el = document.createElement('div');
    el.className = `toast ${kind}`;
    el.textContent = msg;
    root.appendChild(el);
    setTimeout(() => {
      el.style.opacity = '0';
      el.style.transition = 'opacity 0.25s';
      setTimeout(() => el.remove(), 260);
    }, duration);
  }

  async function copyToClipboard(text) {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(text);
        return true;
      }
    } catch (_) {}
    try {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand('copy');
      ta.remove();
      return ok;
    } catch (_) {
      return false;
    }
  }

  async function apiJson(url, opts) {
    const res = await fetch(url, opts);
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  function loadScript(src) {
    return new Promise((resolve, reject) => {
      const s = document.createElement('script');
      s.src = src;
      s.async = true;
      s.onload = () => resolve();
      s.onerror = () => reject(new Error(`Failed to load ${src}`));
      document.head.appendChild(s);
    });
  }

  async function initAmapSdk() {
    if (!STATE.cfg || !STATE.cfg.amapJsKey) {
      $('#amap-container').innerHTML = `<div style="display:grid;place-items:center;height:100%;padding:28px;text-align:center;color:var(--ink-2)"><div style="max-width:420px;background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:18px 20px"><strong>离线数据模式（未配置高德 JS Key）</strong><p style="font-size:13px;margin:8px 0 0;color:var(--ink-3)">杭州 7 联盟精确容斥计算、5 站 CELF 审计、上海黄浦江几何对比、离线踏勘二维码与问答助手均正常可用。</p></div></div>`;
      return;
    }
    window._AMapSecurityConfig = { serviceHost: window.location.origin + '/_AMapService' };
    try {
      await loadScript(
        `https://webapi.amap.com/maps?v=2.0&key=${encodeURIComponent(STATE.cfg.amapJsKey)}&plugin=AMap.Scale,AMap.ToolBar`
      );
      await loadScript(`https://webapi.amap.com/loca?v=2.0.0&key=${encodeURIComponent(STATE.cfg.amapJsKey)}`);
      initMainMap();
    } catch (e) {
      console.warn('AMap SDK fallback:', e);
      $('#amap-container').innerHTML = `<div style="display:grid;place-items:center;height:100%;padding:24px;text-align:center;color:var(--ink-2)"><div><strong>地图底图加载受限</strong><p style="font-size:12px">全部真实空间数据计算、高德官方 MCP 查路、AI 副驾驶与离线矢量二维码仍可正常运行。</p></div></div>`;
    }
  }

  function mapStyleName() {
    return STATE.dark ? 'amap://styles/darkblue' : 'amap://styles/whitesmoke';
  }

  function initMainMap() {
    if (!window.AMap || !STATE.bundle) return;
    STATE.map = new AMap.Map('amap-container', {
      viewMode: '3D',
      zoom: 14.2,
      pitch: 46,
      rotation: -12,
      center: [120.1632, 30.2615],
      mapStyle: mapStyleName(),
      showBuildingBlock: true,
    });
    STATE.map.addControl(new AMap.Scale());
    STATE.map.addControl(new AMap.ToolBar({ position: 'RB' }));
    STATE.probeInfoWin = new AMap.InfoWindow({ offset: new AMap.Pixel(0, -10) });

    if (window.Loca) {
      try {
        STATE.loca = new Loca.Container({ map: STATE.map });
      } catch (e) {
        console.warn('Loca init fallback:', e);
      }
    }
    renderMapLayers();
  }

  function clearGroup(arr) {
    if (!STATE.map) return;
    for (const item of arr) {
      try { STATE.map.remove(item); } catch (_) {}
    }
    arr.length = 0;
  }

  function classifySiteVisual(slot, ev) {
    const st = ev.slot_status[slot];
    const activeCombo = ev.best || ev.fallback_best;
    const bestSlots = new Set(activeCombo ? activeCombo.slots : []);
    if (!st.feasible) {
      return { color: '#b42318', tag: '已淘汰', kind: 'eliminated' };
    }
    if (STATE.budgetK === 2 && STATE.cutSlot === slot) {
      return { color: '#b42318', tag: '选中撤除', kind: 'user_cut' };
    }
    if (STATE.budgetK === 1 && STATE.cutSlot === slot) {
      if (bestSlots.has(slot)) return { color: '#1450a3', tag: '单站最优', kind: 'kept' };
      return { color: '#8a5200', tag: '已选单站(次优)', kind: 'user_subopt' };
    }
    if (bestSlots.has(slot)) {
      return { color: '#1450a3', tag: ev.best ? '推荐保留' : '降级保留', kind: 'kept' };
    }
    return { color: '#8a5200', tag: '建议撤除', kind: 'redundant' };
  }

  function animatePrisms(targetFeatures) {
    if (!STATE.loca || !window.Loca) return;
    if (STATE.prismAnimRaf) {
      cancelAnimationFrame(STATE.prismAnimRaf);
      STATE.prismAnimRaf = null;
    }
    if (!STATE.layers.pillars) {
      if (STATE.prismLayer) {
        try { STATE.loca.remove(STATE.prismLayer); } catch (_) {}
        STATE.prismLayer = null;
      }
      return;
    }
    // Rebuild PrismLayer on theme toggle so sideBottomColor adapts cleanly!
    if (STATE.prismLayer && STATE.prismThemeDark !== STATE.dark) {
      try { STATE.loca.remove(STATE.prismLayer); } catch (_) {}
      STATE.prismLayer = null;
    }
    STATE.prismThemeDark = STATE.dark;

    const startHeights = {};
    const endHeights = {};
    let hasDelta = false;
    for (const f of targetFeatures) {
      const sl = f.properties.slot;
      const eh = f.properties.height;
      const sh = STATE.prevPrismHeights[sl] ?? eh;
      startHeights[sl] = sh;
      endHeights[sl] = eh;
      if (Math.abs(eh - sh) > 2) hasDelta = true;
    }

    const applyFrame = (t) => {
      const ease = 1 - Math.pow(1 - t, 3);
      const frameFeatures = targetFeatures.map((f) => {
        const sl = f.properties.slot;
        const h = Math.round(startHeights[sl] + (endHeights[sl] - startHeights[sl]) * ease);
        STATE.prevPrismHeights[sl] = h;
        return { ...f, properties: { ...f.properties, height: h } };
      });
      try {
        const geo = new Loca.GeoJSONSource({ data: { type: 'FeatureCollection', features: frameFeatures } });
        if (!STATE.prismLayer) {
          const pl = new Loca.PrismLayer({ zIndex: 30, opacity: 0.92, visible: true, hasSide: true });
          pl.setSource(geo);
          pl.setStyle({
            unit: 'meter',
            sideNumber: 6,
            topColor: (idx, f) => f.properties.color,
            sideTopColor: (idx, f) => f.properties.color,
            sideBottomColor: () => (STATE.dark ? '#111827' : '#e2dfd7'),
            radius: 170,
            height: (idx, f) => f.properties.height,
            altitude: 0,
          });
          STATE.loca.add(pl);
          STATE.prismLayer = pl;
        } else {
          STATE.prismLayer.setSource(geo);
        }
      } catch (e) {
        console.warn('PrismLayer frame skipped:', e);
      }
    };

    if (!hasDelta) {
      applyFrame(1);
      return;
    }
    const frames = 16;
    let step = 0;
    const tick = () => {
      step += 1;
      applyFrame(Math.min(1, step / frames));
      if (step < frames) STATE.prismAnimRaf = requestAnimationFrame(tick);
      else STATE.prismAnimRaf = null;
    };
    STATE.prismAnimRaf = requestAnimationFrame(tick);
  }

  function renderMapLayers() {
    if (!STATE.map || !STATE.bundle || !STATE.evalRes) return;
    const mc = $('#amap-container');
    if (!mc || mc.clientWidth === 0 || mc.clientHeight === 0) return;
    const bundle = STATE.bundle;
    const ev = STATE.evalRes;
    const activeCombo = ev.best || ev.fallback_best;
    const bestSlots = new Set(activeCombo ? activeCombo.slots : []);

    clearGroup(STATE.mapOverlays.isoWater);
    clearGroup(STATE.mapOverlays.aoi);
    clearGroup(STATE.mapOverlays.isoRaw);
    clearGroup(STATE.mapOverlays.circle1km);
    clearGroup(STATE.mapOverlays.probes);
    clearGroup(STATE.mapOverlays.markers);
    clearGroup(STATE.mapOverlays.routes);

    // 1. 1km Circle baseline
    if (STATE.layers.circle1km) {
      for (const s of bundle.sites) {
        const circle = new AMap.Circle({
          center: [s.lon, s.lat],
          radius: 1000,
          strokeColor: '#7b8596',
          strokeWeight: 1.6,
          strokeStyle: 'dashed',
          fillColor: '#7b8596',
          fillOpacity: 0.06,
          zIndex: 8,
        });
        STATE.map.add(circle);
        STATE.mapOverlays.circle1km.push(circle);
      }
    }

    // 2. Raw non-water-excluded isochrone at A (West Lake highlight)
    if (STATE.layers.isoRaw && bundle.water_exclusion_audit_A) {
      const wa = bundle.water_exclusion_audit_A;
      const rawPoly = new AMap.Polygon({
        path: wa.polygon_raw_with_water,
        strokeColor: '#0e7c5c',
        strokeWeight: 2.5,
        strokeStyle: 'dashed',
        fillColor: '#0ea5e9',
        fillOpacity: 0.16,
        zIndex: 10,
      });
      STATE.map.add(rawPoly);
      STATE.mapOverlays.isoRaw.push(rawPoly);

      const wlLabel = new AMap.Marker({
        position: [120.1538, 30.2528],
        anchor: 'center',
        zIndex: 42,
        content: `<div style="background:rgba(8,105,77,0.95);color:#fff;padding:4px 10px;border-radius:99px;font-size:12px;font-weight:700;border:1.5px solid #fff;box-shadow:0 3px 10px rgba(0,0,0,0.22);white-space:nowrap">已剔除西湖水面 −${wa.water_removed_km2.toFixed(2)} km²</div>`,
      });
      STATE.map.add(wlLabel);
      STATE.mapOverlays.isoRaw.push(wlLabel);
    }

    // 3. 15-min excludeWater Isochrones
    if (STATE.layers.isoWater) {
      for (const s of bundle.sites) {
        const vis = classifySiteVisual(s.slot, ev);
        const isKept = bestSlots.has(s.slot);
        const poly = new AMap.Polygon({
          path: s.isochrone_polygon,
          strokeColor: vis.color,
          strokeWeight: isKept ? 2.6 : 1.6,
          fillColor: vis.color,
          fillOpacity: isKept ? 0.16 : 0.08,
          zIndex: isKept ? 16 : 12,
        });
        STATE.map.add(poly);
        STATE.mapOverlays.isoWater.push(poly);
      }
    }

    // 4. High-precision Qianyu AOI footprints
    if (STATE.layers.aoi) {
      for (const s of bundle.sites) {
        const aois = s.aoi_info?.address?.aois || [];
        const mainAoi = aois.find((a) => a.id === s.poi_id && a.polygonPath) || aois.find((a) => a.polygonPath);
        if (!mainAoi || !mainAoi.polygonPath) continue;
        const aoiPoly = new AMap.Polygon({
          path: mainAoi.polygonPath,
          strokeColor: '#0f766e',
          strokeWeight: 2.2,
          fillColor: '#14b8a6',
          fillOpacity: 0.24,
          zIndex: 20,
        });
        STATE.map.add(aoiPoly);
        STATE.mapOverlays.aoi.push(aoiPoly);
      }
    }

    // 5. 12 Corridor Transit Probes
    if (!STATE.layers.probes && STATE.probeInfoWin) {
      try { STATE.probeInfoWin.close(); } catch (_) {}
    }
    if (STATE.layers.probes && bundle.corridor_probes) {
      const threshSec = Math.round(CORRIDOR_REACH_MIN * 60);
      for (const p of bundle.corridor_probes) {
        const keptWalks = Array.from(bestSlots).map((sl) => p.walk_sec[sl]).filter((x) => typeof x === 'number');
        const hasKept = keptWalks.length > 0;
        const minW = hasKept ? Math.min(...keptWalks) : null;
        const reachable = minW !== null && minW <= threshSec;
        const cm = new AMap.CircleMarker({
          center: [p.lon, p.lat],
          radius: reachable ? 6.5 : 5.2,
          strokeColor: '#ffffff',
          strokeWeight: 1.8,
          fillColor: !hasKept ? '#94a3b8' : reachable ? '#08694d' : '#8a5200',
          fillOpacity: 0.95,
          zIndex: 28,
          cursor: 'pointer',
          title: `${p.name}（点击查看至A/B/C实测步行分钟数）`,
        });
        cm.on('click', () => {
          const rows = ['A', 'B', 'C']
            .map((sl) => {
              const sec = p.walk_sec?.[sl];
              const dm = p.walk_dist_m?.[sl];
              const isInBest = bestSlots.has(sl);
              const mins = typeof sec === 'number' ? `${(sec / 60).toFixed(1)} min${dm != null ? ` (${dm}m)` : ''}` : '—';
              return `<div style="display:flex;justify-content:space-between;gap:14px;font-size:12.5px;padding:2px 0;${isInBest ? 'font-weight:700;color:#1450a3' : 'color:#334155'}"><span>${sl}·${TINY_NAME[sl]}${isInBest ? ' (保留)' : ''}</span><span style="font-family:Consolas,monospace">${mins}</span></div>`;
            })
            .join('');
          const status = !hasKept
            ? `<span style="color:#64748b;font-weight:700">当前无可行保留站</span>`
            : reachable
            ? `<span style="color:#08694d;font-weight:700">15 分钟可达（最近 ${(minW / 60).toFixed(1)} 分钟）</span>`
            : `<span style="color:#8a5200;font-weight:700">超出 15 分钟（最近 ${(minW / 60).toFixed(1)} 分钟）</span>`;
          STATE.probeInfoWin.setContent(
            `<div style="min-width:225px;font-family:PingFang SC,sans-serif;padding:3px 5px">
              <div style="font-weight:800;font-size:13.5px;color:#111827">${esc(p.name)}</div>
              <div style="font-size:12px;margin:3px 0 6px">${status}</div>
              ${rows}
            </div>`
          );
          STATE.probeInfoWin.open(STATE.map, [p.lon, p.lat]);
        });
        STATE.map.add(cm);
        STATE.mapOverlays.probes.push(cm);
      }
    }

    // 6. Live MCP walking polylines
    for (const [slot, coords] of Object.entries(STATE.livePolylines || {})) {
      if (!coords || coords.length < 2) continue;
      const ok = ev.slot_status[slot]?.feasible;
      const line = new AMap.Polyline({
        path: coords,
        strokeColor: ok ? '#0e7c5c' : '#d9381e',
        strokeWeight: 4.5,
        strokeOpacity: 0.95,
        showDir: true,
        zIndex: 35,
      });
      STATE.map.add(line);
      STATE.mapOverlays.routes.push(line);
    }

    // 7. Staggered Site Labels (A right, B left, C right -> zero collision!) & Audience-Synced 3D Prisms
    const siteMetrics = ev.site_metrics || {};
    const maxSingle = Math.max(...bundle.sites.map((s) => Number(siteMetrics[s.slot] || s.isochrone_15m_devices || 1)), 1);
    const features = [];

    for (const s of bundle.sites) {
      const totalVal = Number(siteMetrics[s.slot] ?? s.isochrone_15m_devices);
      const exclVal = Number(ev.exclusive_loss[s.slot] || 0);
      const shownVal = STATE.pillarMode === 'exclusive' ? exclVal : totalVal;
      const vis = classifySiteVisual(s.slot, ev);
      const prismColor = STATE.pillarMode === 'exclusive' && vis.kind === 'kept' ? '#b8730b' : vis.color;
      const ratio = shownVal / maxSingle;

      features.push({
        type: 'Feature',
        geometry: { type: 'Point', coordinates: [s.lon, s.lat] },
        properties: {
          slot: s.slot,
          name: s.short_name,
          height: Math.max(85, Math.round(ratio * 1900)),
          color: prismColor,
        },
      });

      const audTag = ev.audience?.id !== 'all' ? `${ev.audience.short}·` : '';
      const badgeText =
        STATE.pillarMode === 'exclusive'
          ? `${audTag}独有 ${fmtWan(exclVal)}`
          : `${audTag}全站 ${fmtWan(totalVal)}`;

      // Stagger B to the left of the Yan'an Rd axis so A, B, C labels never crowd each other
      const isLeft = s.slot === 'B';
      const marker = new AMap.Marker({
        position: [s.lon, s.lat],
        anchor: isLeft ? 'middle-right' : 'middle-left',
        offset: new AMap.Pixel(isLeft ? -22 : 22, -16),
        zIndex: 50,
        content: `<div style="background:${vis.color};color:#fff;padding:5px 9px;border-radius:7px;font-family:PingFang SC,sans-serif;box-shadow:0 4px 14px rgba(0,0,0,0.28);border:1.5px solid #fff;white-space:nowrap;cursor:pointer">
          <div style="font-size:10px;opacity:.92;display:flex;justify-content:space-between;gap:8px"><span>${s.slot} · ${vis.tag}</span><span style="font-family:Consolas,monospace">${badgeText}</span></div>
          <div style="font-size:12.5px;font-weight:800;margin-top:1px">${esc(s.short_name)}</div>
        </div>`,
      });
      marker.on('click', () => {
        if (ev.slot_status[s.slot]?.feasible) handleSiteCardClick(s.slot);
      });
      STATE.map.add(marker);
      STATE.mapOverlays.markers.push(marker);
    }

    animatePrisms(features);
  }

  async function recomputeEvaluation() {
    const seq = ++STATE.evalSeq;
    const payload = {
      cut_slot: STATE.cutSlot,
      budget_k: STATE.budgetK,
      disabled_slots: Array.from(STATE.disabledSlots),
      required_slots: Array.from(STATE.requiredSlots),
      max_walk_min: STATE.maxWalkMin,
      corridor_reach_min: CORRIDOR_REACH_MIN,
      audience_id: STATE.audienceId,
      site_costs: STATE.siteCosts,
      optimize_by: STATE.optimizeBy,
      live_metro_walk_sec: STATE.liveMetroWalkSec,
    };
    const res = await apiJson('/api/evaluate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (seq !== STATE.evalSeq) return; // Discard stale out-of-order response!
    STATE.evalRes = res;
    if (STATE.cutSlot && !res.slot_status?.[STATE.cutSlot]?.feasible) {
      STATE.cutSlot = null;
    }
    $('#compute-ms-pill').textContent = `${res.compute_ms} ms`;
    renderDecisionRail();
    renderMapLayers();
    renderParetoTable();
    triggerMonteCarlo();
    window.dispatchEvent(new CustomEvent('cutone:evaluated', { detail: STATE.evalRes }));
  }

  function handleSiteCardClick(slot) {
    const st = STATE.evalRes?.slot_status?.[slot];
    if (st && !st.feasible) {
      showToast(`${slot}·${st.name} 当前处于淘汰或禁用状态，请先调整红线或重置禁用`, 'err');
      return;
    }
    if (STATE.budgetK === 2) {
      STATE.cutSlot = slot;
      STATE.pillarMode = 'exclusive';
    } else if (STATE.budgetK === 1) {
      STATE.cutSlot = slot;
      STATE.pillarMode = 'total';
    } else {
      STATE.cutSlot = null;
      STATE.pillarMode = 'exclusive';
    }
    updatePillarBadge();
    recomputeEvaluation();
  }

  function updatePillarBadge() {
    const audShort =
      STATE.evalRes?.audience?.id && STATE.evalRes.audience.id !== 'all'
        ? `（${STATE.evalRes.audience.short}估算）`
        : '';
    $('#btn-pillar-total')?.classList.toggle('active', STATE.pillarMode === 'total');
    $('#btn-pillar-excl')?.classList.toggle('active', STATE.pillarMode === 'exclusive');
    const hint = $('#pillar-mode-hint');
    if (hint) {
      hint.textContent =
        STATE.pillarMode === 'exclusive'
          ? `独有模式${audShort}：柱高同比例尺收缩至不可替代独有客群`
          : `当前柱高${audShort}：单站 15 分钟剔水步行圈去重设备数`;
    }
  }

  function syncWalkRedlineUI() {
    const pill = $('#mcp-status-pill');
    const title = $('#walk-redline-title');
    if (STATE.maxWalkMin === null) {
      title.innerHTML = '散场运营红线：<span style="color:var(--ink-3)">未启用（拖动滑块即时预演）</span>';
      if (!Object.keys(STATE.livePolylines || {}).length) {
        pill.className = 'pill';
        pill.textContent = '红线：未启用';
      }
    } else {
      title.innerHTML = `散场运营红线：步行到地铁口 ≤ <span class="num" style="color:var(--blue)">${STATE.maxWalkMin.toFixed(1)}</span> 分钟`;
      if (!Object.keys(STATE.livePolylines || {}).length) {
        pill.className = 'pill amber';
        pill.textContent = `预演中 ≤ ${STATE.maxWalkMin.toFixed(1)}min`;
      }
    }
  }

  function renderDecisionRail() {
    const bundle = STATE.bundle;
    const ev = STATE.evalRes;
    if (!bundle || !ev) return;

    const isEst = ev.audience.id !== 'all';
    updatePillarBadge();
    syncWalkRedlineUI();

    // Update collapsible summary pills & sync opt/require/disable buttons
    const costShort = ev.has_cost_diff ? (STATE.optimizeBy === 'roi' ? '差异租金·性价比' : '差异租金·覆盖') : '等成本';
    const reqShort = STATE.requiredSlots.size ? ` · 锁定${Array.from(STATE.requiredSlots).join('/')}` : '';
    const disShort = STATE.disabledSlots.size ? ` · 禁用${Array.from(STATE.disabledSlots).join('/')}` : '';
    $('#adv-summary-pills').textContent = `留${STATE.budgetK}站 · ${ev.audience.short} · ${costShort}${reqShort}${disShort}`;
    $$('#opt-seg .seg-btn[data-opt]').forEach((b) => b.classList.toggle('active', b.dataset.opt === STATE.optimizeBy));
    $$('#require-seg .seg-btn[data-require]').forEach((b) => b.classList.toggle('required-site', STATE.requiredSlots.has(b.dataset.require)));
    $$('#disable-seg .seg-btn[data-disable]').forEach((b) => b.classList.toggle('disabled-site', STATE.disabledSlots.has(b.dataset.disable)));

    // Dynamic Step 1 copy (calm, non-AI phrasing; preserves civic heading in social mode)
    if (STATE.domainMode === 'social') {
      $('#step1-title').textContent = `15 分钟银发便民服务驿站：预算留 ${STATE.budgetK} 站如何布点`;
      $('#step1-sub').innerHTML = '已锁定 <strong>60+ 银发人群</strong> 与 12 处入口步行公平；禁用或锁定站点将与上方公平卡片同步更新。';
    } else if (STATE.budgetK === 1) {
      $('#step1-title').textContent = '单站主攻模式：对比各候选点独立去重覆盖';
      $('#step1-sub').innerHTML = '点击下方任一候选站，查看当前客群下的单点独立去重覆盖量。';
    } else if (STATE.budgetK === 3) {
      $('#step1-title').textContent = '三站全开模式：查看各站不可替代独有贡献';
      $('#step1-sub').innerHTML = '左侧 3D 棱柱已切换至<strong>独有客群视图</strong>，直观对比增开第 3 站的边际覆盖效率。';
    } else {
      $('#step1-title').textContent = '三选二方案推演：撤掉哪一站损失最小？';
      $('#step1-sub').innerHTML = '点击任一候选站模拟撤除，左侧 3D 棱柱将按<strong>同一比例尺收缩</strong>至该站不可替代的独有客群。';
    }

    // Ribbon KPIs
    $('#ribbon-window').textContent = `${bundle.meta.window.start.slice(4,6)}/${bundle.meta.window.start.slice(6)}–${bundle.meta.window.end.slice(4,6)}/${bundle.meta.window.end.slice(6)}`;
    $('#ribbon-abc-lbl').textContent = isEst ? `三站并集(${ev.audience.short})` : '三站并集去重';
    $('#ribbon-abc').textContent = fmtWan(ev.abc_target_metric ?? ev.abc_total);
    $('#ribbon-water').textContent = `−${bundle.water_exclusion_audit_A.water_removed_km2.toFixed(2)} km²`;

    // Site action cards (exact 1-decimal walk minutes + disabled infeasible cards!)
    const cutGrid = $('#cut-grid');
    cutGrid.innerHTML = bundle.sites
      .map((s) => {
        const st = ev.slot_status[s.slot];
        const isSel = STATE.cutSlot === s.slot && st.feasible;
        const siteVal = ev.site_metrics?.[s.slot] ?? s.isochrone_15m_devices;
        const excl = ev.exclusive_loss[s.slot];
        const walkTxt = st.metro_walk_sec != null ? `地铁 ${(st.metro_walk_sec / 60).toFixed(1)}分` : '';
        let ctaTxt = '模拟撤除';
        let selCls = '';
        if (!st.feasible) ctaTxt = '已淘汰';
        else if (STATE.budgetK === 1) {
          ctaTxt = isSel ? '已选主站' : '选为主站';
          if (isSel) selCls = 'selected-keep';
        } else if (STATE.budgetK === 3) {
          ctaTxt = '查看独有量';
        } else if (isSel) {
          ctaTxt = '已选撤除';
          selCls = 'selected-cut';
        }
        const costTag = ev.has_cost_diff ? `<div class="site-stat" style="color:var(--blue)">租金 ${st.cost}万</div>` : '';
        const reqBadge = STATE.requiredSlots.has(s.slot) ? ' [锁定]' : '';
        return `<button class="cut-btn ${selCls}" data-cut="${s.slot}" ${!st.feasible ? 'disabled' : ''}>
          <div class="slot-tag"><span>${s.slot}站${reqBadge}</span><span>${walkTxt}</span></div>
          <div class="site-nm">${esc(s.short_name)}</div>
          <div class="site-stat">${isEst ? '目标' : '全站'} ${fmtWan(siteVal)}</div>
          <div class="site-stat" style="color:var(--amber)">独有 ${fmtWan(excl)}</div>
          ${costTag}
          <div class="cut-cta" style="${!st.feasible ? 'color:var(--ink-3)' : STATE.budgetK === 1 && isSel ? 'color:var(--blue)' : ''}">${ctaTxt}</div>
        </button>`;
      })
      .join('');
    $$('#cut-grid .cut-btn:not(:disabled)').forEach((btn) => {
      btn.addEventListener('click', () => handleSiteCardClick(btn.dataset.cut));
    });

    // Verdict box
    const vb = $('#verdict-box');
    const best = ev.best;
    const metricUnit = isEst ? `台(${ev.audience.short}估算)` : '台精确去重设备';

    if (!best) {
      const fb = ev.fallback_best;
      vb.innerHTML = `<div class="verdict-headline" style="color:var(--red)">当前约束下无满足 ${ev.budget_k} 站的可行组合</div>
        <div class="verdict-delta">${
          fb
            ? `已自动降级为 ${fb.slots.length} 站最优可行解：保留 <strong>${esc(fb.names.join(' + '))}</strong>（覆盖 <strong>${fmtInt(fb.target_metric)}</strong> ${metricUnit}）。`
            : '所有站点均受限，请放宽步行红线或点击「全部可用」。'
        }</div>`;
    } else {
      const cutNames = best.cut_slots.map((sl) => ev.slot_status[sl].name).join('、') || '无';
      let headline =
        ev.budget_k === 3
          ? `三站全开合计覆盖 ${fmtWan(best.target_metric)} ${isEst ? `(${ev.audience.short})` : ''}`
          : ev.budget_k === 1
          ? `单站最优主攻：${best.names[0]}（覆盖 ${fmtWan(best.target_metric)}）`
          : `推荐保留 ${best.names.join(' + ')}（建议撤除 ${cutNames}）`;
      let deltaHtml = '';

      if (ev.user_choice) {
        if (!ev.user_choice.feasible) {
          deltaHtml = `你选择的方案（${ev.user_choice.names.join(' + ')}）<strong class="loss">违反当前约束</strong>：${esc(ev.user_choice.infeasible_reasons.join('；'))}。系统已切换至可行最优解。`;
        } else if (ev.regret_vs_best === 0) {
          headline = `已选方案与去重最优解一致：保留 ${best.names.join(' + ')}`;
          const second = ev.feasible_ranking[1];
          deltaHtml = second
            ? `较次优方案（${second.names.join(' + ')}）多保留 <strong>${fmtInt(best.target_metric - second.target_metric)}</strong> ${metricUnit}。`
            : `当前约束下唯一可行方案。`;
        } else {
          deltaHtml =
            ev.budget_k === 1
              ? `若单选 <strong>${ev.user_choice.names[0]}</strong>，较单站最优解少覆盖 <strong class="loss">${fmtInt(ev.regret_vs_best)}</strong> ${metricUnit}。`
              : `若撤除 <strong>${ev.slot_status[STATE.cutSlot].name}</strong>，较最优解多损失 <strong class="loss">${fmtInt(ev.regret_vs_best)}</strong> ${metricUnit}。`;
        }
      } else if (ev.budget_k === 3) {
        const minSlot = ['A', 'B', 'C'].reduce((a, b) => (ev.exclusive_loss[a] <= ev.exclusive_loss[b] ? a : b));
        deltaHtml = `三站全开时，<strong>${ev.slot_status[minSlot].name}</strong> 不可替代独有量最小（仅 <strong>${fmtInt(ev.exclusive_loss[minSlot])}</strong> ${metricUnit}），优先考虑减站。`;
      } else {
        const diffNaive = best.target_metric - ev.naive_baseline.target_metric;
        deltaHtml =
          diffNaive > 0
            ? `相比按单站热度直选前 ${ev.budget_k} 名（${ev.naive_baseline.names.join(' + ')}），精确去重重选多覆盖 <strong>+${fmtInt(diffNaive)}</strong> ${metricUnit}。`
            : `当前客群下单站前 ${ev.budget_k} 与去重最优一致；展开下方参数启用差异租金或步行红线可查看约束重排。`;
      }

      if (ev.has_cost_diff && ev.best_roi && ev.best_roi.key !== best.key) {
        deltaHtml += `<br/><strong>成本效率提示</strong>：若按每万元触达排序，<strong>${ev.best_roi.key}（${ev.best_roi.names.join('+')}）</strong> 达 <strong>${(ev.best_roi.reach_per_cost / 10000).toFixed(1)}万/万</strong>（高于 ${best.key} 的 ${(best.reach_per_cost / 10000).toFixed(1)}万/万），可在「场景约束」切至性价比优先。`;
      }

      const abcTarget = ev.abc_target_metric ?? ev.abc_total;
      const maxBar = Math.max(abcTarget, ...ev.evaluations.map((e) => e.target_metric), 1);
      const rows = [];
      for (const e of ev.evaluations) {
        const isBest = e.key === best.key;
        const isUser = ev.user_choice && e.key === ev.user_choice.key;
        const color = !e.feasible ? '#94a3b8' : isBest ? 'var(--blue)' : isUser ? 'var(--red)' : 'var(--amber)';
        const tag = isBest ? '最优 · ' : isUser ? '已选 · ' : !e.feasible ? '淘汰 · ' : '';
        const valText = ev.has_cost_diff ? `${fmtWan(e.target_metric)} · ${(e.reach_per_cost / 10000).toFixed(0)}w/w` : fmtWan(e.target_metric);
        rows.push(`<div class="cbar-row">
          <div style="font-weight:${isBest || isUser ? 800 : 600};color:${!e.feasible ? 'var(--ink-3)' : 'var(--ink)'}" title="${tag}${e.key} (${comboTiny(e.slots)})">${tag}${e.key} (${comboTiny(e.slots)})</div>
          <div class="cbar-track"><div class="cbar-fill" style="width:${Math.round((e.target_metric / maxBar) * 100)}%;background:${color}"></div></div>
          <div class="cbar-val">${valText}</div>
        </div>`);
      }

      const errNote = isEst && best.cut_slots.length === 1 ? ` (±${fmtInt(ev.exclusive_loss_err?.[best.cut_slots[0]] || 0)})` : '';
      const modeNote = isEst ? `[${ev.audience.short}估算]` : '[精确计数]';
      const formulaHtml =
        ev.user_choice && ev.user_choice.feasible && ev.user_choice.key !== best.key
          ? `${modeNote} ${best.key} ${fmtInt(best.target_metric)} − ${ev.user_choice.key} ${fmtInt(ev.user_choice.target_metric)} = ${fmtSigned(best.target_metric - ev.user_choice.target_metric)}`
          : `${modeNote} ABC ${fmtInt(abcTarget)} − ${best.key} ${fmtInt(best.target_metric)} = 撤站损失 ${fmtInt(Math.max(0, abcTarget - best.target_metric))}${errNote}`;

      vb.innerHTML = `
        <div class="verdict-headline">${headline}</div>
        <div class="verdict-delta">${deltaHtml}</div>
        <div class="compare-bars">${rows.join('')}</div>
        <div class="formula-pill" id="btn-open-formula-evidence" title="查看高德千舆原始任务编号">
          <span>算式核验：${formulaHtml}</span>
          <span style="color:var(--blue);font-weight:700">查看溯源</span>
        </div>
      `;
      $('#btn-open-formula-evidence')?.addEventListener('click', openEvidenceDrawer);
    }

    renderPersonalMapCard(best || ev.fallback_best);
  }

  function derivePointsForSlots(slots) {
    const sitesBySlot = Object.fromEntries((STATE.bundle?.sites || []).map((s) => [s.slot, s]));
    const pts = [];
    for (const sl of slots || []) {
      const s = sitesBySlot[sl];
      if (!s) continue;
      pts.push({ name: s.name, poiId: s.poi_id, lon: s.lon, lat: s.lat });
      if (s.metro_exit?.location?.includes(',')) {
        const [mlon, mlat] = s.metro_exit.location.split(',').map(Number);
        pts.push({ name: s.metro_exit.name, poiId: s.metro_exit.poi_id || '', lon: mlon, lat: mlat });
      }
    }
    return pts;
  }

  function renderPersonalMapCard(targetCombo) {
    if (!targetCombo) {
      $('#pm-combo-pill').textContent = '无可行组合';
      $('#pm-title').textContent = '暂无可交付组合';
      $('#pm-points').innerHTML = '<span style="color:var(--ink-3)">请放宽约束后自动生成踏勘单。</span>';
      $('#qr-box').innerHTML = '<div style="font-size:11px;color:var(--ink-3);text-align:center">等待可行解</div>';
      $('#pm-schema-link').setAttribute('href', '#');
      $('#pm-web-link').setAttribute('href', 'https://ditu.amap.com/');
      return;
    }
    const pm = targetCombo.personal_map;
    $('#pm-combo-pill').textContent = `组合 ${targetCombo.key} · ${targetCombo.slots.length}站`;
    $('#pm-title').textContent = `踏勘名单：${targetCombo.names.join(' + ')}`;
    const pts = pm?.lineList?.[0]?.pointInfoList?.length ? pm.lineList[0].pointInfoList : derivePointsForSlots(targetCombo.slots);
    $('#pm-points').innerHTML = pts
      .map((p) => `<div>• <strong>${esc(p.name)}</strong> <span class="num" style="color:var(--ink-3);font-size:11px">${esc(p.poiId)}</span></div>`)
      .join('');

    const schemaUrl = pm?.schemaUrl || '';
    const webUrl = pm?.webUrl || `https://uri.amap.com/marker?markers=${pts.map((p) => `${p.lon},${p.lat},${encodeURIComponent(p.name)}`).join('|')}&src=cutone&coordinate=gaode&callnative=1`;
    $('#pm-schema-link').href = schemaUrl || webUrl;
    $('#pm-web-link').href = webUrl;

    const qrSrc = pm?.localQrUrl || `/api/qr.svg?data=${encodeURIComponent(schemaUrl || webUrl)}`;
    $('#qr-box').innerHTML = `<img src="${esc(qrSrc)}" alt="高德App专属个人地图离线矢量二维码" />`;

    $('#btn-copy-plan').onclick = async () => {
      const text =
        `【少摆一站·高德踏勘单 ${targetCombo.key}】\n` +
        pts.map((p, i) => `${i + 1}. ${p.name} (POI:${p.poiId}, ${p.lon},${p.lat})`).join('\n') +
        `\n高德 App 唤端：${schemaUrl || '见网页版'}\n高德网页版：${webUrl}`;
      const ok = await copyToClipboard(text);
      showToast(ok ? `已复制 ${targetCombo.key} 踏勘地址清单` : '复制受限，请手动选中复制', ok ? 'ok' : 'err');
    };
  }

  async function runLiveMcpWalkVerify() {
    const limitMin = Number($('#walk-limit-slider').value);
    STATE.maxWalkMin = limitMin;
    const btn = $('#btn-run-mcp');
    const term = $('#mcp-terminal');
    if ($('#mcp-details')) $('#mcp-details').open = true;
    btn.disabled = true;
    btn.textContent = '核验中…';
    $('#mcp-status-pill').className = 'pill amber';
    $('#mcp-status-pill').textContent = '实时查路中…';
    term.innerHTML = `<div class="mcp-line"><span class="mcp-dim">→ POST https://mcp.amap.com/mcp [maps_direction_walking × 3 + maps_weather]</span></div>`;

    try {
      const res = await apiJson('/api/mcp/verify-walk', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          max_walk_min: limitMin,
          corridor_reach_min: CORRIDOR_REACH_MIN,
          cut_slot: STATE.cutSlot,
          budget_k: STATE.budgetK,
          disabled_slots: Array.from(STATE.disabledSlots),
          required_slots: Array.from(STATE.requiredSlots),
          audience_id: STATE.audienceId,
          site_costs: STATE.siteCosts,
          optimize_by: STATE.optimizeBy,
        }),
      });
      STATE.liveMetroWalkSec = Object.keys(res.live_metro_walk_sec || {}).length ? res.live_metro_walk_sec : null;
      STATE.livePolylines = res.polylines || {};
      STATE.evalRes = res.evaluation;
      if (STATE.cutSlot && !res.evaluation.slot_status[STATE.cutSlot]?.feasible) {
        STATE.cutSlot = null;
      }

      const lines = res.mcp_traces.map((tr) => {
        if (tr.tool === 'maps_weather') {
          return `<div class="mcp-line"><span>[MCP] maps_weather(杭州) → ${esc(tr.weather_summary)}</span><span class="${tr.status_kind === 'failed' ? 'mcp-fail' : 'mcp-ok'}">${tr.latency_ms}ms</span></div>`;
        }
        if (tr.duration_s == null) {
          return `<div class="mcp-line"><span>[MCP] ${tr.slot}站→地铁口：实测超时（沿用历史基线）</span><span class="mcp-fail">✕ 缺失 · ${tr.latency_ms}ms</span></div>`;
        }
        const okCls = tr.passed ? 'mcp-ok' : 'mcp-fail';
        const srcTag = tr.status_kind === 'fallback' ? 'Web回退' : 'MCP';
        const statusTxt = tr.passed ? '✓ 合格' : '✕ 超限淘汰';
        return `<div class="mcp-line"><span>[${srcTag}] ${tr.slot}站→地铁口：${tr.distance_m}m / ${tr.duration_s}s (${(tr.duration_s / 60).toFixed(1)}min)</span><span class="${okCls}">${statusTxt} · ${tr.latency_ms}ms</span></div>`;
      });
      const chMode = res.channel_mode || res.live_status;
      const modeDesc = {
        mcp_live: '官方 MCP 3/3 实时直连通过',
        mcp_plus_web: 'MCP + 高德 Web API 混合实时通过',
        web_fallback: 'MCP 瞬时超时，已由高德 Web API 实时接管',
        partial: '部分站点实测成功，其余沿用历史基线',
        failed: '实时查路全部超时，已安全回退历史基线',
      }[chMode] || '实时核验完成';
      lines.push(`<div class="mcp-line"><span class="mcp-dim">通道状态：${modeDesc}（${res.total_ms}ms）</span></div>`);
      term.innerHTML = lines.join('');

      if (chMode === 'mcp_live') {
        $('#mcp-status-pill').className = 'pill green';
        $('#mcp-status-pill').textContent = `官方 MCP 实时通过 · ${res.total_ms}ms`;
      } else if (chMode === 'mcp_plus_web') {
        $('#mcp-status-pill').className = 'pill blue';
        $('#mcp-status-pill').textContent = `MCP+Web 实时通过 · ${res.total_ms}ms`;
      } else if (chMode === 'web_fallback') {
        $('#mcp-status-pill').className = 'pill amber';
        $('#mcp-status-pill').textContent = `Web API 容错接管 · ${res.total_ms}ms`;
      } else if (chMode === 'partial') {
        $('#mcp-status-pill').className = 'pill amber';
        $('#mcp-status-pill').textContent = `部分实时 · ${res.total_ms}ms`;
      } else {
        $('#mcp-status-pill').className = 'pill red';
        $('#mcp-status-pill').textContent = '实时超时(历史基线)';
      }

      if (STATE.map) STATE.map.setPitch(44, false, 350);
      renderDecisionRail();
      renderMapLayers();
      renderParetoTable();
      triggerMonteCarlo();
      window.dispatchEvent(new CustomEvent('cutone:evaluated', { detail: STATE.evalRes }));
      return res;
    } catch (e) {
      term.innerHTML = `<div class="mcp-line"><span class="mcp-fail">✕ MCP 调用失败：${esc(e.message)}</span></div>`;
      $('#mcp-status-pill').className = 'pill red';
      $('#mcp-status-pill').textContent = '调用异常';
      showToast(`高德 MCP 调用异常：${e.message}`, 'err');
      return null;
    } finally {
      btn.disabled = false;
      btn.textContent = '实时核验路网';
    }
  }

  /* ==================== DOCKABLE MULTI-TURN SPATIAL AI COPILOT ==================== */
  function openCopilot() {
    $('#copilot-drawer').classList.add('open');
  }
  function closeCopilot() {
    $('#copilot-drawer').classList.remove('open');
  }

  function setAgentBusy(busy) {
    STATE.agentBusy = busy;
    if ($('#btn-agent-send')) {
      $('#btn-agent-send').disabled = busy;
      $('#btn-agent-send').textContent = busy ? '分析中…' : '发送';
    }
    if ($('#agent-input')) $('#agent-input').disabled = busy;
    $$('#agent-presets button, #agent-feed .fu-btn').forEach((b) => { b.disabled = busy; });
  }

  async function runSpatialAgent(queryText) {
    const q = (queryText || '').trim().slice(0, 400);
    if (!q || STATE.agentBusy) return;
    openCopilot();
    $('#agent-input').value = '';
    setAgentBusy(true);

    const feed = $('#agent-feed');
    const welcome = feed.querySelector('.copilot-welcome');
    if (welcome) welcome.remove();

    const turnEl = document.createElement('div');
    turnEl.className = 'agent-turn';
    turnEl.innerHTML = `
      <div class="agent-user-q"><span>${esc(q)}</span><span class="pill amber">分析中…</span></div>
      <div class="agent-trace-list"><div class="agent-step"><div class="agent-step-head">解析问题并调用空间工具</div><div class="agent-step-body">正在执行实时计算与地图状态准备…</div></div></div>
    `;
    feed.appendChild(turnEl);
    feed.scrollTop = feed.scrollHeight;

    try {
      const payload = {
        query: q,
        context: STATE.agentContext,
        history: STATE.agentHistory.slice(-6),
      };
      if (STATE.llmOverride?.api_key) {
        payload.llm_override = STATE.llmOverride;
      }
      const res = await apiJson('/api/agent/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });

      STATE.agentHistory.push({ role: 'user', content: q });
      STATE.agentHistory.push({ role: 'assistant', content: (res.answer_lines || []).join('\n') });
      if (STATE.agentHistory.length > 12) STATE.agentHistory = STATE.agentHistory.slice(-12);
      const engBadge = $('#copilot-engine-badge');
      if (engBadge) {
        if (res.agent_engine === 'llm_tool_calling') {
          engBadge.className = 'pill green';
          engBadge.textContent = res.llm_model || '外部模型';
        } else {
          engBadge.className = 'pill blue';
          engBadge.textContent = '内置空间引擎';
        }
      }

      if (res.intent) {
        STATE.agentContext = {
          city: res.intent.city,
          budget_k: res.intent.budget_k,
          audience_id: res.intent.audience_id,
          max_walk_min: res.intent.max_walk_min,
          disabled_slots: res.intent.disabled_slots,
          required_slots: res.intent.required_slots,
          category: res.intent.category,
          places: res.intent.places,
        };
      }

      const stepsHtml = (res.steps || [])
        .map((st) => {
          const isObs = (st.stage || '').includes('Observation') || (st.stage || '').includes('同步');
          return `<div class="agent-step ${isObs ? 'obs' : ''}">
            <div class="agent-step-head">${esc(st.stage)}${st.tool ? ` · <code>${esc(st.tool)}</code>` : ''}</div>
            <div class="agent-step-body">${esc(st.detail)}</div>
          </div>`;
        })
        .join('');

      const ansHtml = (res.answer_lines || []).map((ln) => `<p>${renderMdBold(ln)}</p>`).join('');
      const miniCard = res.card?.localQrUrl
        ? `<div style="display:flex;align-items:center;gap:10px;margin-top:8px;padding:8px 10px;border-radius:7px;background:var(--surface-2);border:1px solid var(--line)">
            <img src="${esc(res.card.localQrUrl)}" alt="踏勘二维码" style="width:54px;height:54px;border-radius:5px;background:#fff;padding:3px" />
            <div style="font-size:12px;flex:1">
              <div style="font-weight:800">组合 ${esc(res.card.combo)} · ${esc((res.card.names || []).join('+'))}</div>
              <div style="margin-top:5px;display:flex;gap:6px">
                <a class="btn btn-sm btn-primary" style="padding:2px 8px;font-size:12px" href="${esc(res.card.schemaUrl || res.card.webUrl)}" target="_blank" rel="noopener">高德 App</a>
                <a class="btn btn-sm" style="padding:2px 8px;font-size:12px" href="${esc(res.card.webUrl)}" target="_blank" rel="noopener">网页版</a>
              </div>
            </div>
          </div>`
        : '';

      const fuHtml = (res.followups || [])
        .map((fq) => `<button class="chip-prompt fu-btn" data-q="${esc(fq)}">${esc(fq)}</button>`)
        .join('');

      const modeLabel = res.agent_engine === 'llm_tool_calling'
        ? esc(res.llm_model || '模型工具调用')
        : res.mode === 'hangzhou_exact'
          ? '杭州精确解'
          : res.mode === 'social_equity'
            ? '银发便民'
            : res.mode === 'v3_expansion'
              ? '双城实证'
              : res.mode === 'commercial_roi'
                ? '成本测算'
                : res.mode === 'audit_proof'
                  ? '数据溯源'
                  : res.mode === 'reuse_guide'
                    ? '复用指南'
                    : '全国实时分析';

      turnEl.innerHTML = `
        <div class="agent-user-q">
          <span>${esc(q)}</span>
          <span class="pill green num">${modeLabel} · ${res.latency_ms}ms</span>
        </div>
        <div class="agent-trace-list">${stepsHtml}</div>
        <div class="agent-answer">${ansHtml}</div>
        ${miniCard}
        ${fuHtml ? `<div class="agent-followups">${fuHtml}</div>` : ''}
      `;
      turnEl.querySelectorAll('.fu-btn').forEach((b) => {
        b.addEventListener('click', () => runSpatialAgent(b.dataset.q));
      });
      feed.scrollTop = feed.scrollHeight;

      await applyAgentUiSync(res);
    } catch (e) {
      turnEl.innerHTML = `
        <div class="agent-user-q"><span>${esc(q)}</span><span class="pill red">请求异常</span></div>
        <div style="margin-top:6px;color:var(--red);font-size:13px">${esc(e.message)}</div>
      `;
    } finally {
      setAgentBusy(false);
    }
  }

  async function applyAgentUiSync(res) {
    const sync = res.ui_sync || {};
    if (sync.domain_mode && window.__CUTONE__?.setDomainMode) {
      await window.__CUTONE__.setDomainMode(sync.domain_mode, false, true);
    }
    if (sync.view === 'audit') {
      switchView('audit');
      return;
    }
    if (sync.view === 'theater') {
      STATE.budgetK = sync.budget_k ?? 2;
      STATE.audienceId = sync.audience_id || 'all';
      STATE.maxWalkMin = sync.max_walk_min ?? null;
      STATE.disabledSlots = new Set(sync.disabled_slots || []);
      STATE.requiredSlots = new Set(sync.required_slots || []);
      STATE.cutSlot = sync.cut_slot ?? null;
      STATE.pillarMode = STATE.budgetK === 2 || STATE.budgetK === 3 ? 'exclusive' : 'total';
      STATE.livePolylines = sync.live_polylines || {};
      STATE.optimizeBy = sync.optimize_by || 'coverage';
      setCostPreset(sync.use_rent_cost ? 'commercial_rent' : 'uniform', false);
      $$('#budget-seg .seg-btn').forEach((b) => b.classList.toggle('active', Number(b.dataset.k) === STATE.budgetK));
      $('#audience-select').value = STATE.audienceId;
      $$('#disable-seg .seg-btn[data-disable]').forEach((b) => b.classList.toggle('disabled-site', STATE.disabledSlots.has(b.dataset.disable)));
      $$('#require-seg .seg-btn[data-require]').forEach((b) => b.classList.toggle('required-site', STATE.requiredSlots.has(b.dataset.require)));
      if (STATE.maxWalkMin !== null) {
        $('#walk-limit-slider').value = String(STATE.maxWalkMin);
        if (Object.keys(STATE.livePolylines).length) {
          $('#mcp-status-pill').className = 'pill green';
          $('#mcp-status-pill').textContent = `已同步红线 ≤ ${STATE.maxWalkMin}m`;
          $('#mcp-terminal').innerHTML = `<div class="mcp-line"><span class="mcp-ok">已核验 ≤${STATE.maxWalkMin}min 步行轨迹并同步至沙盘（${esc(sync.weather_summary || '')}）</span></div>`;
        }
      }
      switchView('theater');
      await recomputeEvaluation();
    } else if (sync.view === 'national' && res.national_data) {
      STATE.natRunGen += 1;
      STATE.natIsoPolygons = {};
      if ($('#nat-city')) $('#nat-city').value = sync.city || '';
      const catSel = $('#nat-category');
      if (catSel && sync.category) {
        if (!Array.from(catSel.options).some((o) => o.value === sync.category)) {
          const opt = document.createElement('option');
          opt.value = sync.category;
          opt.textContent = sync.category;
          catSel.appendChild(opt);
        }
        catSel.value = sync.category;
      }
      if ($('#nat-sites-input') && (sync.places || []).length) {
        $('#nat-sites-input').value = sync.places.join('\n');
      }
      if ($('#nat-budget-k') && res.national_data.budget_k) {
        $('#nat-budget-k').value = String(res.national_data.budget_k);
      }
      STATE.natData = res.national_data;
      switchView('national');
      renderNationalResults(res.national_data);
      setTimeout(() => renderNationalMap(res.national_data), 160);
    }
  }

  /* ==================== VIEW 2: MATH AUDIT CHAMBER ==================== */
  function renderMathAuditChamber() {
    const b = STATE.bundle;
    const ma = b.math_audit;
    const cert = ma.certificate;
    const cb = b.meta.credit_breakdown || {};

    const certPill = $('#cert-top-pill');
    if (certPill) {
      certPill.textContent = cert.certified_feasible ? '集合公理 6/6' : '口径需复核';
      certPill.className = cert.certified_feasible ? 'pill green' : 'pill red';
    }
    const v3Cr = STATE.v3Expansion?.meta?.v3_credits_spent || 0;
    const totalAllCr = STATE.v3Expansion?.meta?.total_project_credits_spent || ((b.meta.total_credits_spent_batch || 7552) + v3Cr);
    const totalTasks = (b.evidence_index?.length || 17) + (STATE.v3EvidenceIndex?.length || 0);
    const winLbl = String(b.meta.window.label || '').replace(/（([^）]+)）/g, ' · $1');
    $('#cert-sub').textContent = v3Cr
      ? `同批同窗（${winLbl}）· 核心三站 7 联盟 ${fmtInt(b.meta.total_credits_spent_batch)} 分 + 双城五站扩采 ${fmtInt(v3Cr)} 分 = 累计 ${fmtInt(totalAllCr)} 千舆积分（${totalTasks} 项异步任务全留痕）`
      : `同批同窗（${winLbl}）· 7 联盟同源 crowd_aggregate_profile · 共耗 ${fmtInt(b.meta.total_credits_spent_batch)} 积分（17异步 ${cb.async_tasks_17 || 7500} + AOI ${cb.regeocode_aoi_3 || 45} + 个人地图 ${cb.personal_maps_7 || 7}）`;

    const checkItems = [
      ['两两上下界', cert.pairwise_bounds_ok],
      ['集合单调性', cert.monotonicity_ok],
      ['次模边际递减', cert.submodularity_ok],
      ['7格全非负', cert.all_non_negative],
      ['加总=ABC', cert.sum_matches_abc],
      ['7联盟0误差反算', cert.reconstruction_exact],
    ];
    $('#cert-checks').innerHTML = checkItems
      .map(([lbl, ok]) => `<span class="pill ${ok ? 'green' : 'red'}">${ok ? '✓' : '✕'} ${lbl}</span>`)
      .join('');

    renderTrueWaterfallSvg(b.waterfall, b.hybrid_fence_audit_A, b.water_exclusion_audit_A);
    renderVennAndShapley();
    renderDualMatrix(b);
    renderParetoTable();
    triggerMonteCarlo();
    renderDemographicsAudit();
    renderCelfTrace();
    renderParityAudit(b.cross_api_parity_audit);
  }

  function renderTrueWaterfallSvg(wf, hy, wa) {
    // True floating-bridge waterfall: N0 anchored at 0, deltas float from running total, N3 anchored at 0!
    const N0 = wf.N0_circle_naive_sum;
    const N1 = wf.N1_circle_dedup;
    const N2 = wf.N2_isochrone_p0;
    const N3 = wf.N3_isochrone_best;
    const maxV = Math.max(N0, N3) * 1.08;
    const W = 580, H = 232, padT = 26, padB = 56;
    const chartH = H - padT - padB;
    const yOf = (v) => padT + chartH - (v / maxV) * chartH;

    const steps = [
      { lbl: 'N₀ 旧算法直加', sub: `1km圆 ${wf.p0_circle_top2} 直加`, yTop: N0, yBot: 0, valTxt: fmtWan(N0), col: '#94a3b8', connTo: N0 },
      { lbl: '− 重复水分', sub: '扣除两站共访', yTop: N0, yBot: N1, valTxt: fmtSigned(wf.delta_dedup), col: '#d9381e', connTo: N1 },
      { lbl: '− 边界修正', sub: '换15min剔水圈', yTop: Math.max(N1, N2), yBot: Math.min(N1, N2), valTxt: fmtSigned(wf.delta_boundary), col: '#b8730b', connTo: N2 },
      { lbl: '+ 逆转重选', sub: `重选 ${wf.p_star_isochrone_best}`, yTop: Math.max(N2, N3), yBot: Math.min(N2, N3), valTxt: fmtSigned(wf.delta_reselect), col: '#0e7c5c', connTo: N3 },
      { lbl: 'N₃ 真值最优解', sub: `保留 ${wf.p_star_isochrone_best}`, yTop: N3, yBot: 0, valTxt: fmtWan(N3), col: '#1557b0', connTo: null },
    ];
    const barW = 86, gap = 26, startX = 24;
    const parts = [];
    // Baseline axis
    parts.push(`<line x1="14" y1="${yOf(0).toFixed(1)}" x2="${W - 14}" y2="${yOf(0).toFixed(1)}" stroke="var(--line-strong)" stroke-width="1"/>`);
    steps.forEach((st, i) => {
      const x = startX + i * (barW + gap);
      const y1 = yOf(st.yTop);
      const y2 = yOf(st.yBot);
      const h = Math.max(8, y2 - y1);
      parts.push(`<rect x="${x}" y="${y1.toFixed(1)}" width="${barW}" height="${h.toFixed(1)}" rx="5" fill="${st.col}" opacity="0.92"/>`);
      parts.push(`<text x="${x + barW / 2}" y="${(y1 - 6).toFixed(1)}" text-anchor="middle" font-size="11.5" font-weight="800" font-family="Consolas,monospace" fill="currentColor">${st.valTxt}</text>`);
      parts.push(`<text x="${x + barW / 2}" y="${H - padB + 17}" text-anchor="middle" font-size="11" font-weight="700" fill="currentColor">${st.lbl}</text>`);
      parts.push(`<text x="${x + barW / 2}" y="${H - padB + 33}" text-anchor="middle" font-size="9.5" fill="var(--ink-3)">${st.sub}</text>`);
      if (st.connTo !== null && i < steps.length - 1) {
        const cy = yOf(st.connTo).toFixed(1);
        parts.push(`<line x1="${x + barW}" y1="${cy}" x2="${x + barW + gap}" y2="${cy}" stroke="var(--ink-3)" stroke-width="1.2" stroke-dasharray="3,3"/>`);
      }
    });

    $('#waterfall-svg-wrap').innerHTML = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block">${parts.join('')}</svg>
      <div style="font-size:11.5px;color:var(--ink-2);font-family:var(--font-mono);margin-top:4px">
        核算恒等式：${fmtInt(N0)} ${fmtSigned(wf.delta_dedup)} ${fmtSigned(wf.delta_boundary)} ${fmtSigned(wf.delta_reselect)} = <strong>${fmtInt(N3)}</strong> (${wf.identity_ok ? '0 误差闭合' : '待查'})
      </div>`;

    $('#hybrid-audit-box').innerHTML = `
      <div style="font-weight:800;margin-bottom:4px">同入口混合围栏对照（湖滨银泰 in77 · 1km 圆 vs 15 分钟剔水步行圈）</div>
      <div>• 面积对比：1km 圆 <strong>${wa.area_circle_1km_km2} km²</strong> vs 剔水前步行圈 <strong>${wa.area_raw_with_water_km2} km²</strong> vs 剔除西湖后 <strong>${wa.area_exclude_water_km2} km²</strong>（净剔除水面 <strong>${wa.water_removed_km2} km²</strong>）。</div>
      <div style="margin-top:3px">• 真实人群更替（单次混合合并去重 <code class="num">${hy.taskId.slice(0, 14)}…</code>）：两口径共有 <strong class="num">${fmtInt(hy.shared_both)}</strong> 台，仅在 1km 圆内 <strong class="num" style="color:var(--red)">${fmtInt(hy.only_in_circle)}</strong> 台，仅在剔水步行圈内 <strong class="num" style="color:var(--blue)">${fmtInt(hy.only_in_isochrone)}</strong> 台——总更替量达 <strong class="num">${fmtInt(hy.total_churn)}</strong> 台。</div>
    `;
  }

  function renderDemographicsAudit() {
    const demo = STATE.demographics;
    const bundle = STATE.bundle;
    if (!demo || !bundle) return;

    const js = demo.js_divergence || {};
    $('#js-pills').innerHTML = [
      `<span class="pill blue num">AC 职业JS = ${(js.AC.occ_js * 1000).toFixed(2)}‰ (${demo.occ_js_ratio_ac_vs_ab}× AB)</span>`,
      `<span class="pill amber num">AB 职业JS = ${(js.AB.occ_js * 1000).toFixed(2)}‰</span>`,
      `<span class="pill num">年龄JS ≈ ${(js.AC.age_js * 1000).toFixed(2)}‰ (高度同源)</span>`,
    ].join('');

    // Honest Diverging Horizontal Delta Bar Chart (dark-mode safe CSS vars + widened bounds!)
    const deltas = demo.structural_deltas_c_minus_a || [];
    const maxAbs = Math.max(...deltas.map((d) => Math.abs(d.delta_pp)), 1.0);
    const W = 630, rowH = 28, padT = 26, centerX = 365, halfW = 105;
    const H = padT + deltas.length * rowH + 16;
    const svgParts = [
      `<text x="${centerX - 8}" y="14" text-anchor="end" font-size="11.5" font-weight="700" fill="var(--blue)">← A·湖滨占比高</text>`,
      `<text x="${centerX + 8}" y="14" text-anchor="start" font-size="11.5" font-weight="700" fill="var(--green)">C·武林占比高 →</text>`,
      `<line x1="${centerX}" y1="${padT - 4}" x2="${centerX}" y2="${H - 8}" stroke="var(--line-strong)" stroke-width="1.2"/>`,
    ];
    deltas.forEach((d, idx) => {
      const y = padT + idx * rowH;
      const bw = Math.max(4, Math.round((Math.abs(d.delta_pp) / maxAbs) * halfW));
      const isPos = d.delta_pp >= 0;
      const x = isPos ? centerX : centerX - bw;
      const col = isPos ? 'var(--green)' : 'var(--blue)';
      const txtX = isPos ? centerX + bw + 6 : centerX - bw - 6;
      const anchor = isPos ? 'start' : 'end';
      const sign = isPos ? '+' : '−';
      svgParts.push(`<text x="4" y="${y + 15}" font-size="11.5" font-weight="700" fill="currentColor">${esc(d.label)}</text>`);
      svgParts.push(`<rect x="${x}" y="${y + 4}" width="${bw}" height="15" rx="3" fill="${col}" opacity="0.9"/>`);
      svgParts.push(`<text x="${txtX}" y="${y + 15}" text-anchor="${anchor}" font-size="11" font-weight="700" font-family="Consolas,monospace" fill="${col}">${sign}${Math.abs(d.delta_pp).toFixed(2)}pp (${sign}${fmtWan(Math.abs(d.est_headcount_shift))})</text>`);
    });
    $('#demo-delta-chart').innerHTML = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block">${svgParts.join('')}</svg>`;

    // Gender strip (uses theme-safe CSS vars!)
    const sites = demo.sites || [];
    $('#demo-gender-strip').innerHTML = `<div class="shapley-grid">${sites
      .map((s) => `<div class="shapley-card">
        <div style="font-weight:800;font-size:12px;color:${SLOT_CSS_VAR[s.slot]}">${s.slot} · ${esc(s.name)}</div>
        <div class="num" style="font-size:11.5px;margin-top:4px">女 <strong>${(s.female * 100).toFixed(1)}%</strong> ｜ 男 <strong>${(s.male * 100).toFixed(1)}%</strong></div>
        <div style="display:flex;height:6px;border-radius:99px;overflow:hidden;margin-top:4px;background:var(--line)">
          <div style="width:${(s.female * 100).toFixed(1)}%;background:#d946ef"></div>
          <div style="width:${(s.male * 100).toFixed(1)}%;background:#2563eb"></div>
        </div>
      </div>`)
      .join('')}</div>`;

    // Cleaned Top-8 occupation table with C-A delta column + AOI footprints
    const occLabels = demo.occupation_labels || [];
    const occRows = occLabels
      .map((lbl, idx) => {
        const vals = sites.map((s) => s.top_occupations[idx]?.value || 0);
        const diffPp = (vals[2] - vals[0]) * 100;
        const diffColor = diffPp > 0.2 ? 'var(--green)' : diffPp < -0.2 ? 'var(--blue)' : 'var(--ink-3)';
        return `<tr>
          <td style="text-align:left;font-weight:700">${esc(lbl)}</td>
          ${vals.map((v) => `<td class="num">${(v * 100).toFixed(1)}%</td>`).join('')}
          <td class="num" style="font-weight:700;color:${diffColor}">${diffPp >= 0 ? '+' : '−'}${Math.abs(diffPp).toFixed(2)}pp</td>
        </tr>`;
      })
      .join('');
    const aoiSummary = bundle.sites
      .map((s) => {
        const addr = s.aoi_info?.address || {};
        const mainAoi = (addr.aois || []).find((a) => a.id === s.poi_id) || (addr.aois || [])[0];
        const areaStr = mainAoi?.area ? `${Math.round(Number(mainAoi.area)).toLocaleString('zh-CN')} m²` : '—';
        return `<span class="pill" style="font-size:11px"><strong>${s.slot}</strong> ${esc(addr.district || '')}${esc(addr.township || '')} · AOI ${areaStr}</span>`;
      })
      .join(' ');
    $('#demo-occ-table').innerHTML = `
      <table class="matrix-table" style="font-size:12px">
        <thead><tr><th style="text-align:left">高德千舆实测职业</th><th>A·湖滨</th><th>B·嘉里</th><th>C·武林</th><th>C−A 净差</th></tr></thead>
        <tbody>${occRows}</tbody>
      </table>
      <div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:10px">${aoiSummary}</div>
    `;
  }

  function renderVennAndShapley() {
    const ma = STATE.bundle.math_audit;
    const r = ma.regions;
    const demo = ma.naive_pairwise_demo;

    const banner = $('#naive-demo-banner');
    if (STATE.showNaivePairwise) {
      banner.style.background = 'var(--red-soft)';
      banner.style.color = 'var(--red)';
      banner.innerHTML = `⚠ 错误两两扣重演示：若只用两两重合矩阵算 C 对 AB 的增量（c − I_AC − I_BC）会算出 <span class="num">${fmtInt(demo.naive_pairwise_subtraction)}</span> 台，比真实增量 <span class="num">${fmtInt(demo.true_marginal_C_given_AB)}</span> 台<strong>整整漏算了三重交集 t = ${fmtInt(demo.missing_triple_intersection_t)} 台</strong>！`;
    } else {
      banner.style.background = 'var(--green-soft)';
      banner.style.color = 'var(--green)';
      banner.innerHTML = `✓ 精确三阶容斥纠偏：C 对 AB 的真实边际增量 = c − I_AC − I_BC + t = <span class="num">${fmtInt(demo.true_marginal_C_given_AB)}</span> 台（已补回三重交集 t = <span class="num">${fmtInt(demo.missing_triple_intersection_t)}</span> 台）。`;
    }

    const items = [
      ['仅 A (湖滨独有)', r.only_A, '#1557b0'],
      ['仅 B (嘉里独有)', r.only_B, '#b8730b'],
      ['仅 C (武林独有)', r.only_C, '#0e7c5c'],
      ['仅 A∩B 共享', r.only_AB, '#64748b'],
      ['仅 A∩C 共享', r.only_AC, '#64748b'],
      ['仅 B∩C 共享', r.only_BC, '#64748b'],
      ['三站共有 A∩B∩C (t)', r.all_ABC, '#d9381e'],
    ];
    const mx = Math.max(...items.map((x) => x[1]), 1);
    const abc = ma.counts.ABC;
    $('#venn-bars').innerHTML = items
      .map(([lbl, val, col]) => `<div class="vbar">
        <div style="font-weight:700">${lbl}</div>
        <div class="vbar-bg"><div class="vbar-fg" style="width:${Math.max(2, Math.round((val / mx) * 100))}%;background:${col}"></div></div>
        <div class="num" style="text-align:right;font-weight:700">${fmtWan(val)} <span style="color:var(--ink-3);font-weight:400">(${fmtPct(val / abc)})</span></div>
      </div>`)
      .join('');

    const sh = ma.shapley;
    $('#shapley-box').innerHTML = `
      <div style="font-weight:800;margin-bottom:4px">Shapley 公平贡献分摊 vs 删点独占损失（全量精确基准）</div>
      <div class="shapley-grid">
        <div class="shapley-card"><div style="font-weight:800;font-size:12px">A · 湖滨银泰</div><div class="num" style="font-size:12px;margin-top:3px">Shapley <strong>${fmtWan(sh.A)}</strong></div><div class="num" style="font-size:11.5px;color:var(--blue)">独有 ${fmtWan(r.only_A)}</div></div>
        <div class="shapley-card"><div style="font-weight:800;font-size:12px">B · 嘉里中心</div><div class="num" style="font-size:12px;margin-top:3px">Shapley <strong>${fmtWan(sh.B)}</strong></div><div class="num" style="font-size:11.5px;color:var(--red)">独有 ${fmtWan(r.only_B)}</div></div>
        <div class="shapley-card"><div style="font-weight:800;font-size:12px">C · 武林广场</div><div class="num" style="font-size:12px;margin-top:3px">Shapley <strong>${fmtWan(sh.C)}</strong></div><div class="num" style="font-size:11.5px;color:var(--green)">独有 ${fmtWan(r.only_C)}</div></div>
      </div>
    `;
  }

  function renderDualMatrix(b) {
    const ma = b.math_audit;
    const gp = b.geo_pairs;
    const c = ma.counts;
    const ov = ma.pairwise_overlap;
    const dj = ma.device_jaccard;

    $('#matrix-wrap').innerHTML = `
      <table class="matrix-table">
        <thead>
          <tr><th>站点（15min剔水步行圈）</th><th>A · 湖滨银泰in77</th><th>B · 杭州嘉里中心</th><th>C · 武林广场</th></tr>
        </thead>
        <tbody>
          <tr>
            <th>A · 湖滨银泰in77</th>
            <td class="cell-diag">${fmtWan(c.A)}</td>
            <td class="cell-upper">${fmtWan(ov.AB)}<br><span style="font-size:11px">设备J=${fmtPct(dj.AB)}</span></td>
            <td class="cell-upper">${fmtWan(ov.AC)}<br><span style="font-size:11px">设备J=${fmtPct(dj.AC)}</span></td>
          </tr>
          <tr>
            <th>B · 杭州嘉里中心</th>
            <td class="cell-lower">面积J=${fmtPct(gp.AB.geo_jaccard)}<br><span style="font-size:11px">交集 ${gp.AB.inter_km2} km²</span></td>
            <td class="cell-diag">${fmtWan(c.B)}</td>
            <td class="cell-upper">${fmtWan(ov.BC)}<br><span style="font-size:11px">设备J=${fmtPct(dj.BC)}</span></td>
          </tr>
          <tr>
            <th>C · 武林广场</th>
            <td class="cell-lower">面积J=${fmtPct(gp.AC.geo_jaccard)}<br><span style="font-size:11px">交集 ${gp.AC.inter_km2} km²</span></td>
            <td class="cell-lower">面积J=${fmtPct(gp.BC.geo_jaccard)}<br><span style="font-size:11px">交集 ${gp.BC.inter_km2} km²</span></td>
            <td class="cell-diag">${fmtWan(c.C)}</td>
          </tr>
        </tbody>
      </table>
    `;

    const loo = ma.leave_one_out_abc_bound;
    $('#loo-bound-box').innerHTML = `<strong>留一可证伪界（Leave-One-Out Bound）</strong>：仅由 6 个低阶读数推导出的理论可行区间为 <span class="num">[${fmtInt(loo.low)}, ${fmtInt(loo.high)}]</span>；高德千舆实测 ABC = <strong class="num" style="color:var(--green)">${fmtInt(loo.actual)}</strong>（${loo.inside ? '✓ 严格落入理论界内' : '⚠ 超出区间'}）。`;
  }

  function renderParetoTable() {
    const ev = STATE.evalRes;
    if (!ev) return;
    const costTxt = ev.has_cost_diff ? '差异租金ROI' : '等成本';
    const walkTxt = STATE.maxWalkMin !== null ? ` · 红线≤${STATE.maxWalkMin}m` : '';
    $('#audit4-context-pill').textContent = `当前联动：k=${ev.budget_k} · ${ev.audience.short} · ${costTxt}${walkTxt}`;
    $('#btn-toggle-rent-audit').textContent = ev.has_cost_diff ? '恢复等成本基准' : '切换差异租金模型';

    const pset = new Set(ev.pareto_keys || []);
    const rows = ev.evaluations
      .map((e) => `<tr>
        <td><strong>${e.key}</strong> (${comboTiny(e.slots)})</td>
        <td class="num">${fmtInt(e.target_metric)}</td>
        <td class="num">${(e.reach_per_cost / 10000).toFixed(1)}万/万</td>
        <td class="num">${e.reachable_entrances}/${e.total_entrances} (${fmtPct(e.reach_ratio)})</td>
        <td class="num">${e.worst_walk_sec ? (e.worst_walk_sec / 60).toFixed(1) + 'm' : '—'}</td>
        <td>${!e.feasible ? '<span class="pill red">淘汰</span>' : pset.has(e.key) ? '<span class="pill green">Pareto前沿</span>' : '<span class="pill">被支配</span>'}</td>
      </tr>`)
      .join('');
    $('#pareto-table-wrap').innerHTML = `<table class="matrix-table"><thead><tr><th>组合</th><th>目标覆盖</th><th>成本ROI</th><th>12入口可达</th><th>最坏步行</th><th>状态</th></tr></thead><tbody>${rows}</tbody></table>`;
  }

  function triggerMonteCarlo() {
    if (!STATE.evalRes) return;
    if (!STATE.mcWorker) {
      STATE.mcWorker = new Worker('/worker_mc.js');
      STATE.mcWorker.onerror = () => {
        $('#mc-ms-pill').textContent = 'Worker 异常';
        $('#mc-result-wrap').innerHTML = '<div style="font-size:12.5px;color:var(--ink-3)">蒙特卡洛抽样线程受限，请刷新后重试。</div>';
      };
      STATE.mcWorker.onmessage = (ev) => {
        const d = ev.data;
        if (d.version !== STATE.mcVersion) return;
        $('#mc-ms-pill').textContent = `Worker ${d.elapsedMs} ms · ${d.nTrials}次`;
        const keys = Object.keys(d.winRate || {});
        if (!keys.length) {
          $('#mc-result-wrap').innerHTML = '<div style="font-size:12.5px;color:var(--ink-3)">无可行组合可供稳健性抽样。</div>';
          return;
        }
        const domBanner =
          keys.length > 1 && Math.max(...Object.values(d.winRate)) === 1 && !STATE.evalRes.has_cost_diff
            ? `<div style="font-size:12.5px;color:var(--blue);margin-bottom:6px">等成本基准下 <strong>${keys.find((k) => d.winRate[k] === 1)}</strong> 在全维度随机占优（100% 胜出）；点击上方「切换差异租金模型」可观察成本权衡下的动态分布。</div>`
            : '';
        $('#mc-result-wrap').innerHTML =
          domBanner +
          keys
            .map((k) => {
              const wr = d.winRate[k];
              return `<div class="mc-row">
                <div style="font-weight:700">${k} 胜出率</div>
                <div class="cbar-track"><div class="cbar-fill" style="width:${Math.round(wr * 100)}%;background:${wr >= 0.5 ? 'var(--blue)' : 'var(--amber)'}"></div></div>
                <div class="num" style="text-align:right;font-weight:700">${fmtPct(wr)} <span style="color:var(--ink-3);font-weight:400;font-size:11px">P95遗憾 ${d.p95Regret[k].toFixed(2)}</span></div>
              </div>`;
            })
            .join('');
      };
    }
    const wc = Number($('#sl-wcov').value);
    const wr = Number($('#sl-wreach').value);
    const ww = Number($('#sl-wwalk').value);
    const wcost = Number($('#sl-wcost').value);
    const s = wc + wr + ww + wcost;
    const norm = s > 0 ? [wc / s, wr / s, ww / s, wcost / s] : [0.25, 0.25, 0.25, 0.25];
    $('#lbl-wcov').textContent = `${Math.round(norm[0] * 100)}%`;
    $('#lbl-wreach').textContent = `${Math.round(norm[1] * 100)}%`;
    $('#lbl-wwalk').textContent = `${Math.round(norm[2] * 100)}%`;
    $('#lbl-wcost').textContent = `${Math.round(norm[3] * 100)}%`;

    STATE.mcVersion += 1;
    STATE.mcWorker.postMessage({
      version: STATE.mcVersion,
      evals: STATE.evalRes.evaluations,
      weights: { coverage: wc, reachability: wr, walkSpeed: ww, costRoi: wcost },
      concentration: 40,
      nTrials: 2000,
      seed: 20261227,
    });
  }

  function renderCelfTrace() {
    const cf = STATE.celf;
    if (!cf) return;
    $('#celf-ratio-pill').textContent = `实测逼近比 ${(cf.approximation_ratio * 100).toFixed(2)}% (理论≥${(cf.theoretical_guarantee * 100).toFixed(1)}%)`;
    const bench = cf.scaling_benchmark || [];
    const benchTbl = bench.length
      ? `<div style="margin-top:10px;font-weight:800;font-size:12px">合成次模空间模拟实验（k=5，固定随机种子复现，非付费 API 调用）</div>
         <table class="matrix-table" style="margin-top:5px;font-size:11.5px">
           <thead><tr><th>候选站数 N</th><th>标准贪心查询次数</th><th>CELF 实际查询</th><th>实测降本比例</th></tr></thead>
           <tbody>${bench.map((r) => `<tr><td class="num"><strong>${r.n_candidates}</strong></td><td class="num">${r.naive_greedy_calls}</td><td class="num" style="color:var(--blue);font-weight:700">${r.celf_calls}</td><td class="num" style="color:var(--green);font-weight:800">−${r.reduction_pct}%</td></tr>`).join('')}</tbody>
         </table>`
      : '';
    $('#celf-steps-wrap').innerHTML = `
      <div style="margin-bottom:8px;color:var(--ink-2)">杭州 3 站实采回放中，CELF 以 <strong>${cf.oracle_calls_used} 次</strong>查询 100% 命中穷举最优解 <strong>${cf.selected_key}</strong>（<span class="num">${fmtInt(cf.selected_total)}</span> 台）；下方附 N=20–200 合成次模模拟对照表：</div>
      ${cf.steps
        .map((st, i) => `<div style="padding:7px 10px;border-left:3px solid var(--blue);background:var(--surface-2);margin-bottom:6px;border-radius:0 6px 6px 0">
          <div style="font-weight:700">Step ${i + 1} · ${esc(st.phase)}</div>
          <div style="font-size:12px;color:var(--ink-2)">${esc(st.note)}</div>
        </div>`)
        .join('')}
      ${benchTbl}
    `;
  }

  function renderParityAudit(pa) {
    $('#parity-audit-wrap').innerHTML = `
      <p style="margin-top:0;color:var(--ink-2)">在工程实测中，我们同一时间窗（<span class="num">${esc(pa.window)}</span>）、同一围栏（${esc(pa.site)}）并行调用高德千舆两条画像接口，发现：</p>
      <table class="matrix-table" style="margin:8px 0">
        <thead><tr><th>接口名称</th><th>返回总设备数</th><th>任务 ID</th></tr></thead>
        <tbody>
          <tr><td><code>single_location_profile</code> (单点)</td><td class="num"><strong>${fmtInt(pa.single_location_profile_total)}</strong></td><td class="num" style="font-size:11px">${esc(pa.single_taskId.slice(0, 18))}…</td></tr>
          <tr><td><code>crowd_aggregate_profile</code> (多点单元素)</td><td class="num"><strong>${fmtInt(pa.crowd_aggregate_profile_single_total)}</strong></td><td class="num" style="font-size:11px">${esc(pa.crowd_taskId.slice(0, 18))}…</td></tr>
        </tbody>
      </table>
      <div style="padding:8px 10px;border-radius:6px;background:var(--amber-soft);color:var(--amber);font-weight:600">
        系统性口径差：${fmtInt(pa.diff)} 台（比值 ${pa.ratio}）。${esc(pa.conclusion)}
      </div>
    `;
  }

  /* ==================== VIEW 3: UNIFIED 2-6 SITE NATIONAL LIVE MCP EXPLORER ==================== */
  function ensureNationalMap() {
    if (STATE.natMap || !window.AMap) return;
    STATE.natMap = new AMap.Map('national-map', {
      viewMode: '2D',
      zoom: 12.2,
      center: [121.4737, 31.2304],
      mapStyle: mapStyleName(),
    });
    STATE.natMap.addControl(new AMap.Scale());
  }

  function parseNationalSitesInput() {
    const raw = ($('#nat-sites-input')?.value || '').trim();
    return raw
      .split(/[\n,，、;；]+/)
      .map((s) => s.trim())
      .filter(Boolean)
      .slice(0, 6);
  }

  async function runNationalExplore() {
    const city = ($('#nat-city')?.value || '').trim();
    const category = $('#nat-category')?.value || '咖啡';
    const queries = parseNationalSitesInput();
    const budgetK = Math.max(1, Math.min(queries.length || 2, Number($('#nat-budget-k')?.value || 2)));
    const rawWalk = ($('#nat-walk-limit')?.value || '').trim();
    const maxWalkMin = rawWalk !== '' && Number.isFinite(Number(rawWalk)) && Number(rawWalk) > 0 ? Number(rawWalk) : null;

    if (!city || queries.length < 2) {
      showToast('请输入目标城市名称及至少 2 个候选地点（最多 6 个）', 'err');
      return;
    }
    const gen = ++STATE.natRunGen;
    const btn = $('#btn-run-national');
    const term = $('#nat-terminal');
    btn.disabled = true;
    btn.textContent = `正在分析 ${queries.length} 个候选点…`;
    $('#nat-empty-cta').style.display = 'none';
    $('#nat-results').innerHTML = `<div class="skeleton-card"></div><div class="skeleton-card"></div>`;
    term.style.display = 'block';
    term.innerHTML = `<div class="mcp-line"><span class="mcp-dim">→ 正在查询【${esc(city)} · ${esc(category)}】${queries.map(esc).join(' / ')} …</span></div>`;

    try {
      const res = await apiJson('/api/explore/national', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ city, category, queries, budget_k: budgetK, max_walk_min: maxWalkMin }),
      });
      if (gen !== STATE.natRunGen) return; // Discard stale city run!
      STATE.natData = res;
      STATE.natIsoPolygons = {};
      term.innerHTML = (res.mcp_traces || [])
        .map((t) => `<div class="mcp-line"><span>[MCP] ${esc(t.tool)} → ${esc(t.found || (t.distance_m != null ? `${t.distance_m}m/${t.duration_s}s` : ''))}</span><span class="mcp-ok">${t.latency_ms}ms</span></div>`)
        .join('') + `<div class="mcp-line"><span class="mcp-dim">共完成 ${(res.mcp_traces || []).length} 次实时调用（${res.total_ms}ms）</span></div>`;

      renderNationalResults(res);
      renderNationalMap(res);
      // Scroll results neatly into view on compact 720p screens
      setTimeout(() => {
        const resEl = $('#nat-results');
        if (resEl) resEl.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      }, 100);
    } catch (e) {
      if (gen !== STATE.natRunGen) return;
      $('#nat-results').innerHTML = '';
      term.innerHTML = `<div class="mcp-line"><span class="mcp-fail">分析失败：${esc(e.message)}</span></div>`;
      showToast(`全国探索失败：${e.message}`, 'err');
    } finally {
      if (gen === STATE.natRunGen) {
        btn.disabled = false;
        btn.textContent = '开始实时分析';
      }
    }
  }

  function renderNationalResults(res) {
    $('#nat-empty-cta').style.display = 'none';
    const cat = res.category || '咖啡';

    const scoreBars = (res.sites || [])
      .map((s) => `<div class="cbar-row" style="grid-template-columns:136px 1fr 56px">
        <div style="font-weight:700" title="${esc(s.slot + '·' + s.name)}">${s.slot}·${esc(s.name)}</div>
        <div class="cbar-track"><div class="cbar-fill" style="width:${Math.round(s.opportunity_score || 0)}%;background:${s.metro_status === 'fail' ? '#94a3b8' : (SLOT_HEX[s.slot] || '#1450a3')}"></div></div>
        <div class="cbar-val">${s.opportunity_score}分</div>
      </div>`)
      .join('');

    const sitesHtml = res.sites
      .map((s) => {
        const m = s.nearest_metro;
        const rd = s.poi_radar || {};
        const samples = (rd.competitor_samples || []).slice(0, 3).join('、');
        const fmtCnt = (v) => (v === null || v === undefined ? '限流' : v);
        const ms = s.metro_status;
        const redlinePill = res.max_walk_min != null
          ? (ms === 'pass'
            ? `<span class="pill green" style="padding:2px 7px;font-size:11.5px">达标 ≤${res.max_walk_min}分</span>`
            : ms === 'fail'
              ? `<span class="pill red" style="padding:2px 7px;font-size:11.5px">超红线淘汰</span>`
              : `<span class="pill amber" style="padding:2px 7px;font-size:11.5px">地铁未知</span>`)
          : '';
        return `<div style="padding:10px 11px;border:1px solid ${ms === 'fail' ? 'var(--red)' : 'var(--line)'};border-radius:8px;margin-bottom:8px;${ms === 'fail' ? 'opacity:0.74' : ''}">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;font-weight:800;font-size:13.5px">
            <span>${s.slot} · ${esc(s.name)}</span>
            <span style="display:inline-flex;gap:5px;align-items:center">${redlinePill}<span class="pill blue num" style="padding:2px 7px;font-size:12px">综合 ${s.opportunity_score}分</span></span>
          </div>
          <div style="font-size:12px;color:var(--ink-2);margin-top:3px">${esc(s.address || s.location)}</div>
          <div style="font-size:12px;color:var(--blue);margin-top:2px">${m ? `最近地铁：${esc(m.metro.name)}（实测步行 ${m.distance_m}m / ${(m.duration_s / 60).toFixed(1)} 分）` : '1.2km 内未检出地铁站'}</div>
          <div class="radar-grid">
            <div class="radar-cell"><div class="r-lbl">500m ${esc(cat)}</div><div class="r-val" style="color:var(--red)">${fmtCnt(rd.competitor_count)}</div></div>
            <div class="radar-cell"><div class="r-lbl">500m 写字楼</div><div class="r-val" style="color:var(--blue)">${fmtCnt(rd.office_count)}</div></div>
            <div class="radar-cell"><div class="r-lbl">500m 住宅</div><div class="r-val" style="color:var(--green)">${fmtCnt(rd.residential_count)}</div></div>
          </div>
          ${samples ? `<div style="font-size:12px;color:var(--ink-3);margin-top:5px">周边代表：${esc(samples)}</div>` : ''}
          <div style="margin-top:7px;display:flex;justify-content:space-between;align-items:center;gap:6px">
            <button class="btn btn-sm btn-live-iso" data-slot="${s.slot}" data-lon="${s.lon}" data-lat="${s.lat}" data-name="${esc(s.name)}">绘制千舆 15min 剔水圈</button>
            <span id="iso-status-${s.slot}" class="num" style="font-size:12px;color:var(--ink-3)"></span>
          </div>
        </div>`;
      })
      .join('');

    const pairsHtml = res.pairs
      .map((p) => `<div style="display:flex;justify-content:space-between;align-items:center;font-size:12.5px;padding:6px 0;border-bottom:1px solid var(--line);gap:8px">
        <span style="min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(p.from + ' ↔ ' + p.to)}"><strong>${p.pair}</strong> (${esc(p.from)} ↔ ${esc(p.to)})</span>
        <span class="num" style="white-space:nowrap">${p.distance_m != null ? `${p.distance_m}m · ${Math.round((p.duration_s || 0) / 60)}分${p.mode === 'driving' ? '(驾车)' : ''}` : '跨江'} · <strong>${p.pair_score}分</strong></span>
      </div>`)
      .join('');

    const rec = res.recommended_separated_pair;
    const recK = res.recommended_k_sites || [];
    const ci = res.competition_insight || {};
    const recKHtml = recK.length
      ? `<div style="margin-top:9px;padding:9px 11px;border-radius:6px;background:var(--green-soft);color:var(--green);font-size:12.5px;font-weight:700">防互吃最优 ${recK.length} 站推荐：${recK.map((x) => `${x.slot}·${esc(x.name)}`).join(' + ')}${res.max_walk_min != null ? `（已按 ≤${res.max_walk_min}分 地铁红线筛选）` : ''}</div>`
      : (rec ? `<div style="margin-top:9px;padding:9px 11px;border-radius:6px;background:var(--green-soft);color:var(--green);font-size:12.5px;font-weight:700">互补组合推荐：${rec.pair}（${esc(rec.from)} + ${esc(rec.to)}，综合 ${rec.pair_score}分 · 相距 ${rec.distance_m}m）</div>` : '');
    $('#nat-results').innerHTML = `
      <div class="card" style="padding:13px">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:9px;gap:8px">
          <strong style="font-size:14px">${esc(res.city)} · 机会评估 (${esc(cat)})</strong>
          <span class="pill blue">${esc(res.weather)}</span>
        </div>
        <div class="compare-bars" style="margin:0 0 10px">${scoreBars}</div>
        ${sitesHtml}
        <div style="margin-top:6px">${pairsHtml}</div>
        ${recKHtml}
        ${ci.least_crowded && ci.most_crowded ? `<div style="margin-top:7px;padding:8px 10px;border-radius:6px;background:var(--amber-soft);color:var(--amber);font-size:12px;font-weight:600">${esc(cat)}分布：${esc(ci.most_crowded.name)} 最密（${ci.most_crowded.count}家），${esc(ci.least_crowded.name)} 竞争最轻（${ci.least_crowded.count}家）。</div>` : ''}
        <button id="btn-nat-pm" class="btn btn-primary btn-sm" style="width:100%;margin-top:9px">生成【${esc(res.city)}】高德 App 踏勘地图（仅含推荐站）</button>
        <div id="nat-pm-box"></div>
        <div style="margin-top:8px;font-size:12px;color:var(--ink-3);line-height:1.5">${esc(res.honest_note)}</div>
      </div>
    `;
    $('#btn-nat-pm')?.addEventListener('click', () => generateNationalPersonalMap(res));
    $$('#nat-results .btn-live-iso').forEach((b) => {
      b.addEventListener('click', () => triggerNationalLiveIsochrone(b));
    });
  }

  async function triggerNationalLiveIsochrone(btn) {
    const runGen = STATE.natRunGen;
    const slot = btn.dataset.slot;
    const lon = Number(btn.dataset.lon);
    const lat = Number(btn.dataset.lat);
    const name = btn.dataset.name;
    const statusEl = $(`#iso-status-${slot}`);
    btn.disabled = true;
    btn.textContent = '提交异步任务…';
    if (statusEl) statusEl.textContent = '提交中…';

    try {
      const sub = await apiJson('/api/qianyu/live-isochrone/submit', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ lon, lat, name, minutes: 15, exclude_water: true }),
      });
      if (runGen !== STATE.natRunGen) return;
      let finalIso = sub.status === 'done' ? sub : null;
      if (!finalIso) {
        const ckey = sub.ckey;
        btn.textContent = '云端计算中…';
        const tStart = Date.now();
        while (Date.now() - tStart < 180000) {
          await new Promise((r) => setTimeout(r, 3200));
          if (runGen !== STATE.natRunGen) return;
          const sec = Math.round((Date.now() - tStart) / 1000);
          if (statusEl) statusEl.textContent = `计算中 ${sec}s…`;
          const polled = await apiJson(`/api/qianyu/live-isochrone/status?ckey=${encodeURIComponent(ckey)}`);
          if (runGen !== STATE.natRunGen) return;
          if (polled.status === 'done') {
            finalIso = polled;
            break;
          }
          if (polled.status === 'failed') {
            throw new Error(polled.error || '千舆计算失败');
          }
        }
        if (!finalIso) throw new Error('等待超时，任务保留在服务端缓存，稍后可重试取回');
      }
      if (runGen !== STATE.natRunGen) return;
      STATE.natIsoPolygons[slot] = finalIso;
      if (statusEl) {
        statusEl.style.color = 'var(--green)';
        statusEl.textContent = `${finalIso.area_km2} km² (${finalIso.cached ? '缓存' : `${finalIso.executionTime || ''}s`})`;
      }
      btn.textContent = '已绘制剔水圈';
      showToast(`${name} 15 分钟剔水步行圈绘制完成（${finalIso.area_km2} km²）`, 'ok');
      if (STATE.natData) renderNationalMap(STATE.natData);
    } catch (e) {
      if (runGen !== STATE.natRunGen) return;
      if (statusEl) {
        statusEl.style.color = 'var(--red)';
        statusEl.textContent = '受限';
      }
      btn.disabled = false;
      btn.textContent = '重试绘制剔水圈';
      showToast(e.message, 'err', 5000);
    }
  }

  async function generateNationalPersonalMap(res) {
    const btn = $('#btn-nat-pm');
    btn.disabled = true;
    btn.textContent = '正在生成高德踏勘地图…';
    try {
      // Export ONLY recommended feasible sites (+ their nearest metro) instead of rejected sites!
      const recSlotSet = new Set((res.recommended_k_sites || []).map((x) => x.slot));
      const pickedSites = recSlotSet.size ? res.sites.filter((s) => recSlotSet.has(s.slot)) : res.sites.slice(0, 3);
      const pts = [];
      for (const s of pickedSites) {
        pts.push({ name: s.name, poiId: s.poiId, lon: s.lon, lat: s.lat });
        if (s.nearest_metro?.metro?.lon != null) {
          const m = s.nearest_metro.metro;
          pts.push({ name: m.name, poiId: m.poiId || '', lon: m.lon, lat: m.lat });
        }
      }
      const pm = await apiJson('/api/personal-map', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ orgName: `少摆一站·${res.city}踏勘单`, title: `${res.city}推荐站点与地铁口`, points: pts }),
      });
      const qrSrc = pm.localQrUrl || `/api/qr.svg?data=${encodeURIComponent(pm.schemaUrl || pm.webUrl)}`;
      const appHref = pm.schemaUrl || pm.webUrl || 'https://ditu.amap.com/';
      $('#nat-pm-box').innerHTML = `<div class="qr-wrap" style="margin-top:9px">
        <div>
          <div class="qr-box"><img src="${esc(qrSrc)}" alt="高德个人地图离线矢量二维码"/></div>
          <div style="font-size:12px;color:var(--ink-3);text-align:center;margin-top:4px">高德 App 扫码</div>
        </div>
        <div style="font-size:12.5px">
          <div style="font-weight:800;color:var(--green)">已生成（含 ${pickedSites.length} 个推荐站 · ${pm.cached ? '缓存' : `${pm.latency_ms}ms`}）</div>
          <div class="num" style="font-size:11.5px;color:var(--ink-3);margin-top:3px">traceId: ${esc((pm.traceId || '').slice(0, 18))}…</div>
          <div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:8px">
            <a class="btn btn-sm btn-primary" href="${esc(appHref)}" target="_blank" rel="noopener">高德 App 打开</a>
            <a class="btn btn-sm" href="${esc(pm.webUrl || 'https://ditu.amap.com/')}" target="_blank" rel="noopener">网页版</a>
          </div>
        </div>
      </div>`;
      showToast(`已生成【${res.city}】高德专属踏勘二维码`, 'ok');
    } catch (e) {
      $('#nat-pm-box').innerHTML = `<div style="margin-top:6px;color:var(--red);font-size:12.5px">生成失败：${esc(e.message)}</div>`;
      showToast(`生成失败：${e.message}`, 'err');
    } finally {
      btn.disabled = false;
      btn.textContent = `重新生成【${res.city}】高德 App 踏勘地图`;
    }
  }

  function renderNationalMap(res) {
    ensureNationalMap();
    if (!STATE.natMap) return;
    const nc = $('#national-map');
    if (!nc || nc.clientWidth === 0 || nc.clientHeight === 0) return;
    for (const ov of STATE.natOverlays) {
      try { STATE.natMap.remove(ov); } catch (_) {}
    }
    STATE.natOverlays = [];

    for (const [slot, iso] of Object.entries(STATE.natIsoPolygons || {})) {
      const rings = iso?.polygons?.length ? iso.polygons : iso?.polygon?.length ? [iso.polygon] : [];
      const col = SLOT_HEX[slot] || '#08694d';
      for (const ring of rings) {
        const poly = new AMap.Polygon({
          path: ring,
          strokeColor: col,
          strokeWeight: 2.5,
          fillColor: col,
          fillOpacity: 0.18,
          zIndex: 14,
        });
        STATE.natMap.add(poly);
        STATE.natOverlays.push(poly);
      }
    }

    for (const p of res.pairs || []) {
      if (!p.polyline || p.polyline.length < 2) continue;
      const isDrv = p.mode === 'driving';
      const line = new AMap.Polyline({
        path: p.polyline,
        strokeColor: isDrv ? '#0f766e' : ((p.distance_m || 0) <= 1200 ? '#b42318' : '#1450a3'),
        strokeStyle: isDrv ? 'dashed' : 'solid',
        strokeWeight: isDrv ? 3.5 : 4,
        strokeOpacity: 0.88,
      });
      STATE.natMap.add(line);
      STATE.natOverlays.push(line);
    }

    for (const s of res.sites || []) {
      const failed = s.metro_status === 'fail';
      const col = failed ? '#64748b' : (SLOT_HEX[s.slot] || '#1450a3');
      const rd = s.poi_radar || {};
      const cTxt = rd.competitor_count != null ? `${rd.competitor_count}家同业` : '已解析';
      const statusSuffix = failed ? ' · 超红线' : '';
      const mk = new AMap.Marker({
        position: [s.lon, s.lat],
        anchor: 'bottom-center',
        content: `<div style="background:${col};color:#fff;padding:5px 10px;border-radius:7px;font-weight:700;font-size:12.5px;border:1.5px solid ${failed ? '#fca5a5' : '#fff'};box-shadow:0 3px 10px rgba(0,0,0,.25);white-space:nowrap;${failed ? 'opacity:0.8' : ''}">${s.slot} · ${esc(s.name)} <span style="opacity:.92;font-size:11.5px">(${s.opportunity_score}分 · ${cTxt}${statusSuffix})</span></div>`,
      });
      STATE.natMap.add(mk);
      STATE.natOverlays.push(mk);

      // Render nearest metro dot for spatial clarity
      const m = s.nearest_metro?.metro;
      if (m && m.lon != null && m.lat != null) {
        const mm = new AMap.CircleMarker({
          center: [m.lon, m.lat],
          radius: 5,
          strokeColor: '#fff',
          strokeWeight: 1.5,
          fillColor: '#08694d',
          fillOpacity: 0.95,
          zIndex: 25,
          title: `最近地铁：${m.name}`,
        });
        STATE.natMap.add(mm);
        STATE.natOverlays.push(mm);
      }
    }
    setTimeout(() => {
      try {
        if (STATE.natMap && STATE.natOverlays.length) {
          STATE.natMap.resize();
          STATE.natMap.setFitView(STATE.natOverlays, true, [64, 64, 64, 64]);
        }
      } catch (_) {}
    }, 120);
  }

  /* ==================== 1-CLICK EXPORT EXECUTIVE DECISION BRIEFING ==================== */
  function exportDecisionBriefing() {
    if (STATE.activeView === 'national' && STATE.natData) {
      const nat = STATE.natData;
      const recK = nat.recommended_k_sites || [];
      const htmlNat = `<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8"/><title>少摆一站 · ${esc(nat.city)} 选址分析简报</title>
      <style>body{font-family:"PingFang SC","Microsoft YaHei",sans-serif;max-width:820px;margin:28px auto;padding:0 20px;color:#111827;line-height:1.55}.hd{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:2px solid #1450a3;padding-bottom:10px}table{width:100%;border-collapse:collapse;margin-top:14px;font-size:13px}th,td{border:1px solid #d4d0c5;padding:7px 9px;text-align:left}th{background:#efede8}@media print{.no-print{display:none}}</style></head><body>
      <div class="hd"><div><div style="font-size:12px;color:#1450a3;font-weight:700">少摆一站 · CUT ONE v3.2 · 全国实时选址简报</div><h1 style="margin:4px 0 0;font-size:21px">${esc(nat.city)}（${esc(nat.category)}）推荐：${recK.map((x) => `${x.slot}·${esc(x.name)}`).join(' + ') || '无可行组合'}</h1></div><button class="no-print" onclick="window.print()" style="padding:7px 14px;background:#1450a3;color:#fff;border:none;border-radius:6px;cursor:pointer;font-weight:700">打印 / 另存 PDF</button></div>
      <p style="font-size:13px;color:#334155">生成时间：${new Date().toLocaleString('zh-CN')} ｜ 天气：${esc(nat.weather)} ｜ 计划站数 k=${nat.budget_k} ｜ 地铁红线：${nat.max_walk_min != null ? `≤${nat.max_walk_min}分` : '不限'}</p>
      <table><thead><tr><th>站点</th><th>综合分</th><th>最近地铁与步行</th><th>500m 同业/写字楼/住宅</th><th>状态</th></tr></thead><tbody>
      ${nat.sites.map((s) => `<tr><td><strong>${s.slot}·${esc(s.name)}</strong></td><td>${s.opportunity_score}</td><td>${s.nearest_metro ? `${esc(s.nearest_metro.metro.name)} (${(s.nearest_metro.duration_s / 60).toFixed(1)}分)` : '—'}</td><td>${s.poi_radar?.competitor_count ?? '—'} / ${s.poi_radar?.office_count ?? '—'} / ${s.poi_radar?.residential_count ?? '—'}</td><td>${s.metro_status === 'fail' ? '超红线淘汰' : (recK.some((x) => x.slot === s.slot) ? '推荐保留' : '备选')}</td></tr>`).join('')}
      </tbody></table>
      <p style="font-size:12px;color:#4b5563;margin-top:12px">${esc(nat.honest_note)}</p></body></html>`;
      const win = window.open('', '_blank', 'width=900,height=740');
      if (win) { win.document.open(); win.document.write(htmlNat); win.document.close(); showToast('已生成全国选址一页纸简报', 'ok'); }
      else showToast('浏览器拦截了弹窗，请允许弹窗后重试导出', 'err');
      return;
    }

    const ev = STATE.evalRes;
    const b = STATE.bundle;
    if (!ev || !b) return;
    const best = ev.best || ev.fallback_best;
    const pm = best?.personal_map;
    const qrAbs = pm?.localQrUrl ? `${window.location.origin}${pm.localQrUrl}` : '';
    const ma = b.math_audit;
    const wf = b.waterfall;
    const roi = window.__CUTONE__?.getLastRoi?.();
    const tableRows = ev.evaluations.slice();
    if (!ev.best && ev.fallback_best && !tableRows.some((x) => x.key === ev.fallback_best.key)) {
      tableRows.unshift(ev.fallback_best);
    }

    const html = `<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8"/>
    <title>少摆一站 · CUT ONE — 空间选址决策简报</title>
    <style>
      body{font-family:"PingFang SC","Microsoft YaHei",sans-serif;max-width:820px;margin:28px auto;padding:0 20px;color:#111827;line-height:1.55}
      .hd{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:2px solid #1450a3;padding-bottom:10px}
      .kicker{font-family:Consolas,monospace;font-size:11.5px;color:#1450a3;font-weight:700}
      h1{margin:4px 0 0;font-size:21px}
      .grid{display:grid;grid-template-columns:1.4fr 1fr;gap:16px;margin-top:16px}
      .box{border:1px solid #d4d0c5;border-radius:8px;padding:12px 14px;background:#faf9f6}
      table{width:100%;border-collapse:collapse;margin-top:12px;font-size:12.5px}
      th,td{border:1px solid #d4d0c5;padding:7px 8px;text-align:left}
      th{background:#efede8}
      .mono{font-family:Consolas,monospace}
      @media print{ .no-print{display:none} body{margin:8mm} }
    </style></head><body>
    <div class="hd">
      <div><div class="kicker">少摆一站 · CUT ONE v3.2 · 杭州选址决策简报</div>
      <h1>${ev.best ? '推荐落地组合' : '降级可行组合'}：${best ? `${best.key}（${esc(best.names.join(' + '))}）` : '当前约束无可行解'}</h1></div>
      <button class="no-print" onclick="window.print()" style="padding:7px 14px;background:#1450a3;color:#fff;border:none;border-radius:6px;cursor:pointer;font-weight:700">打印 / 另存 PDF</button>
    </div>
    <p style="font-size:13px;color:#334155">生成时间：${new Date().toLocaleString('zh-CN')} ｜ 数据窗：${esc(b.meta.window.label)} ｜ 模式：${STATE.domainMode === 'social' ? '15 分钟银发便民驿站' : '商业选址'} · k=${ev.budget_k} · 客群=${esc(ev.audience.name)} · 步行红线=${STATE.maxWalkMin ? `≤${STATE.maxWalkMin}分` : '不限'}</p>
    <div class="grid">
      <div class="box">
        <div class="kicker">核心结论与精确容斥核验</div>
        <ul style="font-size:13px;padding-left:18px">
          <li><strong>去重覆盖</strong>：<span class="mono">${best ? fmtInt(best.target_metric) : '—'}</span> 台（12 处入口 15min 可达 <strong>${best ? `${best.reachable_entrances}/12` : '—'}</strong>，最远步行 <strong>${best?.worst_walk_sec ? (best.worst_walk_sec / 60).toFixed(1) + 'min' : '—'}</strong>）</li>
          ${roi && STATE.domainMode === 'commercial' ? `<li><strong>实效成本</strong>：每万去重 CPM <span class="mono">¥${fmtInt(roi.cost_per_10k_reach_rmb)}</span>（较三站降 ${roi.cpm_reduction_vs_abc_pct}%），保本单站日均 ${roi.breakeven.per_site_daily_orders} 单</li>` : ''}
          <li><strong>四阶瀑布恒等式</strong>：1km 圆直加 ${fmtInt(wf.N0_circle_naive_sum)} → 去重 ${fmtSigned(wf.delta_dedup)} → 剔水步行圈 ${fmtSigned(wf.delta_boundary)} → 重选最优 ${fmtSigned(wf.delta_reselect)} = <strong>${fmtInt(wf.N3_isochrone_best)}</strong></li>
          <li><strong>集合公理复核</strong>：6/6 通过（三站共有 t = ${fmtInt(ma.regions.all_ABC)}，嘉里独有 ${fmtInt(ma.regions.only_B)} = 4.1%）</li>
        </ul>
      </div>
      <div class="box" style="text-align:center">
        <div class="kicker">高德 App 踏勘二维码</div>
        ${qrAbs ? `<img src="${esc(qrAbs)}" style="width:132px;height:132px;margin:8px auto;display:block"/>` : ''}
        <div style="font-size:12px;color:#334155">高德 App 扫码直达实地踏勘点<br/><span class="mono">traceId: ${esc((pm?.traceId || '').slice(0, 22))}</span></div>
      </div>
    </div>
    <table><thead><tr><th>候选组合</th><th>目标覆盖</th><th>成本效率</th><th>12入口可达</th><th>最远步行</th><th>状态</th></tr></thead><tbody>
      ${tableRows.map((e) => `<tr><td><strong>${e.key}</strong> (${esc(e.names.join('+'))})</td><td class="mono">${fmtInt(e.target_metric)}</td><td class="mono">${(e.reach_per_cost / 10000).toFixed(1)}万/万</td><td class="mono">${e.reachable_entrances}/12</td><td class="mono">${e.worst_walk_sec ? (e.worst_walk_sec / 60).toFixed(1) + 'm' : '—'}</td><td>${e.feasible ? (e.key === best?.key ? (ev.best ? '最优' : '降级最优') : '可行') : '淘汰'}</td></tr>`).join('')}
    </tbody></table>
    <p style="font-size:11.5px;color:#4b5563;margin-top:14px">数据溯源：全部设备计数源自高德千舆 Open API 同源 crowd_aggregate_profile（双城累计 28 项任务 / 11,614 积分全留痕）；15 分钟步行圈属腹地曝光量，不等于进店成交量。</p>
    </body></html>`;

    const win = window.open('', '_blank', 'width=900,height=780');
    if (win) {
      win.document.open();
      win.document.write(html);
      win.document.close();
      showToast('已生成可打印一页纸决策简报', 'ok');
    } else {
      showToast('浏览器拦截了弹窗，请允许弹窗后重试导出', 'err');
    }
  }

  /* ==================== 6-STEP GUIDED WORKFLOW TOUR (v3.2, Timer-Safe & Body-Level HUD) ==================== */
  const TOUR_ACTS = [
    {
      title: '单站热度错觉',
      caption: '默认两站视图下，湖滨银泰（111.1 万）、嘉里中心（110.8 万）与武林广场（114.9 万）单站去重规模几乎相当。仅凭单站热度很难判断该移除哪一站。',
      run: async () => {
        closeCopilot();
        if (STATE.domainMode !== 'commercial' && window.__CUTONE__?.setDomainMode) {
          await window.__CUTONE__.setDomainMode('commercial', false, true);
        }
        if (STATE.hz5Visible && window.__CUTONE__?.toggleHz5MapOverlay) {
          window.__CUTONE__.toggleHz5MapOverlay();
        }
        switchView('theater');
        STATE.budgetK = 2;
        STATE.audienceId = 'all';
        STATE.disabledSlots.clear();
        STATE.requiredSlots.clear();
        STATE.maxWalkMin = null;
        STATE.livePolylines = {};
        STATE.cutSlot = null;
        STATE.pillarMode = 'total';
        setCostPreset('uniform', false);
        STATE.layers.isoRaw = false;
        STATE.layers.circle1km = false;
        syncLayerChips();
        $$('#budget-seg .seg-btn').forEach((b) => b.classList.toggle('active', Number(b.dataset.k) === 2));
        $('#audience-select').value = 'all';
        if (STATE.map) STATE.map.setZoomAndCenter(14.2, [120.1632, 30.2615], false, 500);
        await recomputeEvaluation();
      },
      waitMs: 5500,
    },
    {
      title: '独有客群收缩与第 3 站边际溢价',
      caption: '模拟移除湖滨银泰，三座棱柱按同一比例尺收缩至不可替代独有量：嘉里中心独有客群仅 4.55 万（占单站 4.1%），强开第 3 站边际获客成本达 19.0 倍。',
      run: async () => {
        handleSiteCardClick('A');
      },
      waitMs: 6500,
    },
    {
      title: '西湖剔水与 5 站扩展实采对照',
      caption: '叠加西湖未剔水轮廓（净扣除 0.841 km² 水面）与实采的 D·钱江新城万象城、E·吴山广场：5 站在线 CELF 显示 ACD 净增量达 ABC 的 8.56 倍。',
      run: async () => {
        STATE.layers.isoRaw = true;
        STATE.layers.circle1km = true;
        syncLayerChips();
        renderMapLayers();
        if (!STATE.hz5Visible && window.__CUTONE__?.toggleHz5MapOverlay) {
          window.__CUTONE__.toggleHz5MapOverlay();
        }
      },
      waitMs: 6500,
    },
    {
      title: '高德官方 MCP 3.5 分钟步行红线核验',
      caption: '直连高德官方 MCP 实时拉取步行路网与天气，绘制实景轨迹并自动淘汰 4.0 分钟超限的嘉里中心，同时保持 12 处入口 15 分钟腹地口径独立。',
      run: async () => {
        if (STATE.hz5Visible && window.__CUTONE__?.toggleHz5MapOverlay) {
          window.__CUTONE__.toggleHz5MapOverlay();
        }
        STATE.layers.isoRaw = false;
        STATE.layers.circle1km = false;
        syncLayerChips();
        $('#walk-limit-slider').value = '3.5';
        await runLiveMcpWalkVerify();
      },
      waitMs: 6500,
    },
    {
      title: '双城水障与集合公理审计',
      caption: '进入容斥审计页：上海黄浦江 1km 圆 1.449 km² 虚假跨江重叠经千舆剔水降至 0.004 km²（−99.7%）；下方同步核验四阶瀑布与两两扣重误差。',
      run: async () => {
        switchView('audit');
        document.querySelector('#view-audit')?.scrollTo({ top: 0, behavior: 'instant' });
        STATE.showNaivePairwise = true;
        $('#btn-toggle-naive').textContent = '恢复精确三阶容斥';
        renderVennAndShapley();
      },
      waitMs: 7000,
    },
    {
      title: '空间问答助手与离线踏勘码交付',
      caption: '回到沙盘唤起空间问答助手解释「为什么撤嘉里不撤湖滨」，同步高亮地图并在回答卡片内交付高德 App 离线踏勘二维码。',
      run: async () => {
        STATE.showNaivePairwise = false;
        $('#btn-toggle-naive').textContent = '对比两两扣重误差';
        renderVennAndShapley();
        switchView('theater');
        await runSpatialAgent('为什么撤嘉里中心不撤湖滨银泰？');
      },
      waitMs: 8000,
    },
  ];

  function stopJudgeTour() {
    STATE.tourActive = false;
    STATE.tourRunToken += 1;
    if (STATE.tourTimer) {
      clearTimeout(STATE.tourTimer);
      STATE.tourTimer = null;
    }
    $('#tour-hud').classList.remove('active');
    const lbl = $('#btn-tour span');
    if (lbl) lbl.textContent = '功能导览';
  }

  async function playTourAct(idx) {
    if (!STATE.tourActive) return;
    if (idx >= TOUR_ACTS.length) {
      stopJudgeTour();
      showToast('功能导览演示完毕，可继续自由调整参数探索', 'ok');
      return;
    }
    const token = ++STATE.tourRunToken;
    if (STATE.tourTimer) {
      clearTimeout(STATE.tourTimer);
      STATE.tourTimer = null;
    }
    STATE.tourIdx = idx;
    const act = TOUR_ACTS[idx];
    $('#tour-hud').classList.add('active');
    $('#tour-act-badge').textContent = `步骤 ${idx + 1} / ${TOUR_ACTS.length}`;
    $('#tour-act-title').textContent = act.title;
    $('#tour-act-caption').textContent = act.caption;
    $('#tour-progress-bar').style.width = `${Math.round(((idx + 1) / TOUR_ACTS.length) * 100)}%`;

    try {
      await act.run();
    } catch (_) {}
    if (!STATE.tourActive || token !== STATE.tourRunToken) return;
    STATE.tourTimer = setTimeout(() => playTourAct(idx + 1), act.waitMs);
  }

  function runJudgeTour() {
    if (STATE.tourActive) {
      stopJudgeTour();
      return;
    }
    STATE.tourActive = true;
    const lbl = $('#btn-tour span');
    if (lbl) lbl.textContent = '停止导览';
    playTourAct(0);
  }

  /* ==================== UNIFIED EVIDENCE & TELEMETRY DRAWER ==================== */
  function openEvidenceDrawer() {
    if (window.__CUTONE__?.openTelemetryDrawer) {
      window.__CUTONE__.openTelemetryDrawer('evidence');
    }
  }

  function setCostPreset(presetId, triggerRecompute = true) {
    const preset = STATE.costPresets.find((p) => p.id === presetId) || STATE.costPresets[0];
    if (!preset) return;
    STATE.costPresetId = preset.id;
    STATE.siteCosts = { ...preset.costs };
    if (preset.id === 'uniform') STATE.optimizeBy = 'coverage';
    if ($('#cost-preset-select')) $('#cost-preset-select').value = preset.id;
    if (triggerRecompute) recomputeEvaluation();
  }

  function switchView(name) {
    STATE.activeView = name;
    $$('.nav-tab').forEach((t) => t.classList.toggle('active', t.dataset.view === name));
    $$('.view').forEach((v) => v.classList.toggle('active', v.id === `view-${name}`));
    if (name === 'national') {
      setTimeout(() => {
        ensureNationalMap();
        if (STATE.natMap) STATE.natMap.resize();
      }, 120);
    } else if (name === 'theater' && STATE.map) {
      setTimeout(() => {
        STATE.map.resize();
        renderMapLayers();
      }, 150);
    } else if (name === 'audit') {
      renderParetoTable();
      triggerMonteCarlo();
    }
  }

  function closeLayersPopover() {
    const pop = $('#layers-popover');
    if (pop) pop.hidden = true;
    $('#btn-layers-menu')?.setAttribute('aria-expanded', 'false');
  }

  function syncLayerChips() {
    $$('.chip-toggle').forEach((ch) => ch.classList.toggle('on', !!STATE.layers[ch.dataset.layer]));
  }

  function bindEvents() {
    $$('.nav-tab').forEach((t) => t.addEventListener('click', () => switchView(t.dataset.view)));

    // Slim Map Toolbar: Layer Popover + Segmented Pillar Scale
    $('#btn-layers-menu')?.addEventListener('click', (e) => {
      e.stopPropagation();
      const pop = $('#layers-popover');
      if (!pop) return;
      pop.hidden = !pop.hidden;
      $('#btn-layers-menu')?.setAttribute('aria-expanded', String(!pop.hidden));
    });
    document.addEventListener('click', (e) => {
      const pop = $('#layers-popover');
      if (pop && !pop.hidden && !e.target.closest('.popover-anchor')) {
        closeLayersPopover();
      }
    });

    $$('.chip-toggle').forEach((ch) => {
      ch.addEventListener('click', () => {
        const k = ch.dataset.layer;
        if (!k) return;
        STATE.layers[k] = !STATE.layers[k];
        syncLayerChips();
        renderMapLayers();
      });
    });

    $('#btn-toggle-note')?.addEventListener('click', () => {
      const el = $('#map-note-detail');
      el.style.display = el.style.display === 'none' ? 'block' : 'none';
    });

    $('#btn-pillar-total')?.addEventListener('click', () => {
      STATE.pillarMode = 'total';
      updatePillarBadge();
      renderMapLayers();
    });
    $('#btn-pillar-excl')?.addEventListener('click', () => {
      STATE.pillarMode = 'exclusive';
      updatePillarBadge();
      renderMapLayers();
    });

    // Clean context reset + requiredSlots auto-pruning when switching budget k!
    $$('#budget-seg .seg-btn').forEach((b) => {
      b.addEventListener('click', () => {
        STATE.budgetK = Number(b.dataset.k);
        STATE.cutSlot = null;
        STATE.pillarMode = STATE.budgetK === 3 ? 'exclusive' : 'total';
        if (STATE.requiredSlots.size > STATE.budgetK) {
          const kept = Array.from(STATE.requiredSlots).slice(0, STATE.budgetK);
          STATE.requiredSlots = new Set(kept);
          showToast(`预算减至 ${STATE.budgetK} 站，已自动收敛锁定门店为：${kept.join(' / ')}`, 'info');
        }
        $$('#budget-seg .seg-btn').forEach((x) => x.classList.toggle('active', x === b));
        recomputeEvaluation();
      });
    });

    $('#audience-select').addEventListener('change', (e) => {
      STATE.audienceId = e.target.value;
      recomputeEvaluation();
    });

    $('#cost-preset-select')?.addEventListener('change', (e) => {
      setCostPreset(e.target.value, true);
    });

    $$('#opt-seg .seg-btn[data-opt]').forEach((b) => {
      b.addEventListener('click', () => {
        if (STATE.domainMode === 'social') return;
        STATE.optimizeBy = b.dataset.opt;
        if (STATE.optimizeBy === 'roi' && STATE.costPresetId === 'uniform') {
          setCostPreset('commercial_rent', false);
          showToast('已自动启用「商圈差异租金」以对比每万元性价比', 'info');
        }
        recomputeEvaluation();
      });
    });

    $('#btn-toggle-rent-audit')?.addEventListener('click', () => {
      setCostPreset(STATE.costPresetId === 'commercial_rent' ? 'uniform' : 'commercial_rent', true);
    });

    $$('#require-seg .seg-btn[data-require]').forEach((b) => {
      b.addEventListener('click', () => {
        const sl = b.dataset.require;
        if (STATE.requiredSlots.has(sl)) {
          STATE.requiredSlots.delete(sl);
        } else {
          if (STATE.requiredSlots.size >= STATE.budgetK) {
            showToast(`当前预算仅留 ${STATE.budgetK} 站，最多锁定 ${STATE.budgetK} 座存量门店`, 'err');
            return;
          }
          STATE.disabledSlots.delete(sl);
          STATE.requiredSlots.add(sl);
          if (STATE.cutSlot === sl) STATE.cutSlot = null;
        }
        recomputeEvaluation();
      });
    });

    $$('#disable-seg .seg-btn[data-disable]').forEach((b) => {
      b.addEventListener('click', () => {
        const sl = b.dataset.disable;
        if (STATE.disabledSlots.has(sl)) STATE.disabledSlots.delete(sl);
        else {
          STATE.requiredSlots.delete(sl);
          STATE.disabledSlots.add(sl);
          if (STATE.cutSlot === sl) STATE.cutSlot = null;
        }
        recomputeEvaluation();
      });
    });
    $('#btn-reset-disable').addEventListener('click', () => {
      STATE.disabledSlots.clear();
      STATE.requiredSlots.clear();
      STATE.cutSlot = null;
      recomputeEvaluation();
    });

    // Debounced live preview on walk-limit slider (no out-of-order burst!)
    $('#walk-limit-slider').addEventListener('input', (e) => {
      STATE.maxWalkMin = Number(e.target.value);
      syncWalkRedlineUI();
      if (STATE.walkDebounceTimer) clearTimeout(STATE.walkDebounceTimer);
      STATE.walkDebounceTimer = setTimeout(() => {
        recomputeEvaluation();
      }, 110);
    });
    $('#btn-run-mcp').addEventListener('click', runLiveMcpWalkVerify);
    $('#btn-clear-walk').addEventListener('click', () => {
      STATE.maxWalkMin = null;
      STATE.livePolylines = {};
      STATE.liveMetroWalkSec = null;
      STATE.cutSlot = null;
      $('#mcp-status-pill').className = 'pill';
      $('#mcp-status-pill').textContent = '红线：未启用';
      $('#mcp-terminal').innerHTML = `<div class="mcp-line"><span class="mcp-dim">红线已取消。拖动滑块可即时预演，或点击「实时核验路网」重新查路。</span></div>`;
      if (STATE.map) STATE.map.setPitch(46, false, 400);
      recomputeEvaluation();
    });

    $('#btn-live-pm').addEventListener('click', async () => {
      const target = STATE.evalRes?.best || STATE.evalRes?.fallback_best;
      if (!target) {
        showToast('当前无可行组合可签发踏勘单', 'err');
        return;
      }
      const pts = target.personal_map?.lineList?.[0]?.pointInfoList?.length
        ? target.personal_map.lineList[0].pointInfoList
        : derivePointsForSlots(target.slots);
      if (!pts.length) return;
      const btn = $('#btn-live-pm');
      btn.disabled = true;
      btn.textContent = '刷新中…';
      try {
        const res = await apiJson('/api/personal-map', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ orgName: `少摆一站·踏勘(${target.key})`, title: `推荐组合${target.key}`, points: pts }),
        });
        target.personal_map = res;
        renderPersonalMapCard(target);
        showToast(`已刷新 ${target.key} 高德专属踏勘地图`, 'ok');
      } catch (e) {
        showToast(`刷新失败：${e.message}`, 'err');
      } finally {
        btn.disabled = false;
        btn.textContent = '刷新踏勘码';
      }
    });

    // Copilot Drawer controls
    $('#btn-open-copilot')?.addEventListener('click', () => {
      $('#copilot-drawer').classList.toggle('open');
    });
    $('#btn-close-copilot')?.addEventListener('click', closeCopilot);
    $('#btn-copilot-clear')?.addEventListener('click', () => {
      STATE.agentContext = null;
      STATE.agentHistory = [];
      $('#agent-feed').innerHTML = `<div class="copilot-welcome">对话记录已清空，可点击上方快捷问题或输入新问题。</div>`;
    });
    $('#btn-agent-send')?.addEventListener('click', () => runSpatialAgent($('#agent-input').value));
    $('#agent-input')?.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !STATE.agentBusy) runSpatialAgent($('#agent-input').value);
    });
    $$('#agent-presets button').forEach((btn) => {
      btn.addEventListener('click', () => runSpatialAgent(btn.dataset.q));
    });

    $('#btn-toggle-naive').addEventListener('click', () => {
      STATE.showNaivePairwise = !STATE.showNaivePairwise;
      $('#btn-toggle-naive').textContent = STATE.showNaivePairwise ? '恢复精确三阶容斥' : '对比两两扣重误差';
      renderVennAndShapley();
    });

    ['#sl-wcov', '#sl-wreach', '#sl-wwalk', '#sl-wcost'].forEach((sel) => {
      $(sel)?.addEventListener('input', triggerMonteCarlo);
    });

    // Unified National Explorer presets (handles 2-6 sites in ONE code path!)
    $$('#city-presets button').forEach((btn) => {
      btn.addEventListener('click', () => {
        const qs = (btn.dataset.q || '').split(',').map((s) => s.trim()).filter(Boolean);
        if ($('#nat-city')) $('#nat-city').value = btn.dataset.city || '';
        if (btn.dataset.cat && $('#nat-category')) $('#nat-category').value = btn.dataset.cat;
        if ($('#nat-sites-input')) $('#nat-sites-input').value = qs.join('\n');
        if ($('#nat-budget-k')) $('#nat-budget-k').value = btn.dataset.k || '2';
        if ($('#nat-walk-limit')) $('#nat-walk-limit').value = '';
        runNationalExplore();
      });
    });
    $('#btn-run-national').addEventListener('click', runNationalExplore);
    $('#btn-nat-quickstart')?.addEventListener('click', runNationalExplore);

    $('#btn-export-brief')?.addEventListener('click', exportDecisionBriefing);

    // Layered Escape key: closes ONLY the topmost open overlay!
    document.addEventListener('keydown', (e) => {
      if (e.key !== 'Escape') return;
      if ($('#telemetry-drawer')?.classList.contains('open')) {
        $('#telemetry-drawer').classList.remove('open');
      } else if ($('#layers-popover') && !$('#layers-popover').hidden) {
        closeLayersPopover();
      } else if ($('#copilot-drawer')?.classList.contains('open')) {
        closeCopilot();
      } else if (STATE.tourActive) {
        stopJudgeTour();
      }
    });

    $('#btn-tour').addEventListener('click', runJudgeTour);
    $('#btn-tour-stop')?.addEventListener('click', stopJudgeTour);
    $('#btn-tour-next')?.addEventListener('click', () => {
      if (STATE.tourTimer) clearTimeout(STATE.tourTimer);
      playTourAct(STATE.tourIdx + 1);
    });

    $('#btn-theme').addEventListener('click', () => {
      STATE.dark = !STATE.dark;
      document.documentElement.setAttribute('data-theme', STATE.dark ? 'dark' : 'light');
      if (STATE.map) {
        STATE.map.setMapStyle(mapStyleName());
        renderMapLayers();
      }
      if (STATE.natMap) STATE.natMap.setMapStyle(mapStyleName());
    });
  }

  async function boot() {
    bindEvents();
    try {
      const [cfg, data] = await Promise.all([apiJson('/api/config'), apiJson('/api/bundle')]);
      STATE.cfg = cfg;
      STATE.bundle = data.bundle;
      STATE.demographics = data.demographics;
      STATE.costPresets = data.cost_presets || cfg.costPresets || [];
      STATE.evalRes = data.default_eval;
      STATE.celf = data.celf_trace;
      STATE.v3Expansion = data.v3_expansion || null;
      STATE.v3EvidenceIndex = data.v3_evidence_index || [];
      STATE.platformBenchmark = data.platform_vs_formb_benchmark || [];
      if (data.llm_server_configured && $('#copilot-engine-badge')) {
        $('#copilot-engine-badge').className = 'pill green';
        $('#copilot-engine-badge').textContent = cfg.llmServerModel || '外部模型';
      }

      $('#audience-select').innerHTML = (data.audiences || [])
        .map((a) => `<option value="${esc(a.id)}">${esc(a.name)}</option>`)
        .join('');
      $('#cost-preset-select').innerHTML = STATE.costPresets
        .map((c) => `<option value="${esc(c.id)}">${esc(c.name)}</option>`)
        .join('');

      renderDecisionRail();
      renderMathAuditChamber();
      initAmapSdk();
      window.dispatchEvent(new CustomEvent('cutone:ready', { detail: data }));
    } catch (e) {
      $('#verdict-box').innerHTML = `<div class="verdict-headline" style="color:var(--red)">数据加载失败</div><div class="verdict-delta">${esc(e.message)}</div>`;
    }
  }

  window.__CUTONE__ = {
    STATE,
    apiJson,
    showToast,
    copyToClipboard,
    switchView,
    setCostPreset,
    recomputeEvaluation,
    updatePillarBadge,
    renderNationalResults,
    renderNationalMap,
    esc,
    fmtInt,
    fmtWan,
    fmtPct,
  };

  window.addEventListener('DOMContentLoaded', boot);
})();
