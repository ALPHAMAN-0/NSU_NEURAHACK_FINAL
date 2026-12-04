/* NRW Command Platform -- operator UI.
 *
 * Vanilla ES2018, no build step, no dependencies, no CDN. Everything the
 * demo needs is in this repo, because venue wifi is not something to bet
 * a live demonstration on.
 *
 * The UI's job is to make the platform HONEST. Concretely:
 *
 *   - priority and confidence are shown as two separate numbers, never
 *     merged into a single score;
 *   - every coloured DMA can be opened to see the evidence and the
 *     breakdown that produced its rank;
 *   - when the platform is degraded, in fallback, or serving a cached
 *     snapshot, the header says so -- the operator is never shown a
 *     confident-looking queue that is actually guesswork.
 */

(function () {
  "use strict";

  // ------------------------------------------------------------- helpers

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  function el(tag, attrs, children) {
    const node = document.createElement(tag);
    if (attrs) {
      for (const key of Object.keys(attrs)) {
        if (key === "class") node.className = attrs[key];
        else if (key === "text") node.textContent = attrs[key];
        else if (key === "html") node.innerHTML = attrs[key];
        else if (key.startsWith("on") && typeof attrs[key] === "function") {
          node.addEventListener(key.slice(2).toLowerCase(), attrs[key]);
        } else if (attrs[key] !== null && attrs[key] !== undefined) {
          node.setAttribute(key, attrs[key]);
        }
      }
    }
    (children || []).forEach((child) => {
      if (child === null || child === undefined) return;
      node.appendChild(
        typeof child === "string" ? document.createTextNode(child) : child
      );
    });
    return node;
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
    return node;
  }

  function fmt(value, digits) {
    if (value === null || value === undefined) return "--";
    const n = Number(value);
    if (!isFinite(n)) return "--";
    return n.toFixed(digits === undefined ? 2 : digits);
  }

  function toast(message, kind) {
    const node = $("#toast");
    node.textContent = message;
    node.className = "toast" + (kind ? " is-" + kind : "");
    node.hidden = false;
    clearTimeout(toast._timer);
    toast._timer = setTimeout(() => {
      node.hidden = true;
    }, 4200);
  }

  async function api(path, options) {
    const response = await fetch(path, Object.assign({
      headers: { "Content-Type": "application/json" },
    }, options || {}));
    const text = await response.text();
    let payload = null;
    try {
      payload = text ? JSON.parse(text) : null;
    } catch (err) {
      payload = { error: "bad_response", detail: text.slice(0, 200) };
    }
    if (!response.ok) {
      const detail = payload && payload.detail
        ? (typeof payload.detail === "string" ? payload.detail : JSON.stringify(payload.detail))
        : (payload && payload.detail) || response.statusText;
      const error = new Error(detail || "request failed");
      error.status = response.status;
      error.payload = payload;
      throw error;
    }
    return payload;
  }

  // --------------------------------------------------------- app state

  const state = {
    queue: null,
    selectedDma: null,
    selectedCase: null,
    cases: [],
    scenarios: [],
    view: "queue",
  };

  // -------------------------------------------------------------- header

  function renderMode(mode, note) {
    const badge = $("#mode-badge");
    badge.className = "mode-badge mode-" + (mode || "unknown");
    $("#mode-text").textContent = describeMode(mode);

    const banner = $("#mode-banner");
    if (mode === "full" || !mode) {
      banner.hidden = true;
      return;
    }
    banner.hidden = false;
    banner.className = "banner mode-" + mode;
    banner.textContent = (note ? note + " " : "") + modeHeadline(mode);
  }

  function describeMode(mode) {
    switch (mode) {
      case "full": return "full fusion";
      case "degraded": return "degraded";
      case "fallback": return "fallback ranker";
      case "cached": return "cached snapshot";
      default: return "unknown mode";
    }
  }

  function modeHeadline(mode) {
    switch (mode) {
      case "degraded":
        return "At least one role could not see its data. Affected assessments are marked degraded and their confidence is capped.";
      case "fallback":
        return "The intelligent path is unavailable. This queue comes from the rules-only fallback ranker: it is usable, it is not clever, and every item needs a human.";
      case "cached":
        return "The fresh computation failed, so the last known good ranking is being served.";
      default:
        return "";
    }
  }

  // --------------------------------------------------------------- queue

  function confidenceBand(value) {
    if (value < 0.35) return "band-low";
    if (value < 0.6) return "band-mid";
    return "";
  }

  function priorityColour(score) {
    if (score === null || score === undefined) return "#334155";
    const t = Math.max(0, Math.min(1, score));
    // Blue (quiet) -> cyan -> amber -> red (urgent).
    const stops = [
      { at: 0.0, rgb: [30, 58, 95] },
      { at: 0.35, rgb: [56, 189, 248] },
      { at: 0.7, rgb: [251, 191, 36] },
      { at: 1.0, rgb: [248, 113, 113] },
    ];
    let lo = stops[0];
    let hi = stops[stops.length - 1];
    for (let i = 0; i < stops.length - 1; i += 1) {
      if (t >= stops[i].at && t <= stops[i + 1].at) {
        lo = stops[i];
        hi = stops[i + 1];
        break;
      }
    }
    const span = hi.at - lo.at || 1;
    const f = (t - lo.at) / span;
    const rgb = lo.rgb.map((c, i) => Math.round(c + (hi.rgb[i] - c) * f));
    return "rgb(" + rgb.join(",") + ")";
  }

  function renderQueue() {
    const list = clear($("#queue-list"));
    if (!state.queue || !state.queue.queue) {
      list.appendChild(el("div", { class: "loading", text: "No queue available." }));
      return;
    }

    const items = state.queue.queue;
    if (!items.length) {
      list.appendChild(el("div", { class: "loading", text: "The queue is empty." }));
      return;
    }

    items.forEach((item) => {
      const chip = (cls, text) => el("span", { class: "chip " + cls, text: text });

      const chips = [];
      if (item.next_step) chips.push(chip("chip-next", item.next_step.replace(/_/g, " ")));
      if (item.review_required) chips.push(chip("chip-hold", "hold for review"));
      if (item.conflicts && item.conflicts.length) chips.push(chip("chip-conflict", "conflict"));
      if (item.degraded) chips.push(chip("chip-degraded", "degraded"));

      const node = el("div", {
        class: "q-item" + (state.selectedDma === item.dma_id ? " is-selected" : ""),
        style: "border-left-color:" + priorityColour(item.priority_score),
        onclick: () => selectDma(item.dma_id),
      }, [
        el("div", { class: "q-rank", text: String(item.rank) }),
        el("div", { class: "q-main" }, [
          el("div", { class: "q-dma", text: item.dma_id }),
          el("div", { class: "q-name", text: dmaName(item.dma_id) }),
          el("div", { class: "q-metrics" }, [
            el("span", { class: "metric metric-priority" }, [
              document.createTextNode("priority "),
              el("b", { text: fmt(item.priority_score, 3) }),
            ]),
            el("span", { class: "metric metric-confidence" }, [
              document.createTextNode("confidence "),
              el("b", { text: fmt(item.confidence, 3) }),
            ]),
          ]),
        ]),
        el("div", { class: "q-right" }, [
          el("div", { class: "row", style: "gap:5px" }, chips),
          el("div", { class: "conf-bar" }, [
            el("div", {
              class: "conf-fill " + confidenceBand(item.confidence),
              style: "width:" + Math.round(item.confidence * 100) + "%",
            }),
          ]),
        ]),
      ]);
      list.appendChild(node);
    });
  }

  const dmaNames = {};
  function dmaName(dmaId) {
    return dmaNames[dmaId] || "";
  }

  // -------------------------------------------------------------- drawer

  // Which drawer is on screen right now. The queue and the map both open
  // a DMA, but they have separate drawers -- writing the evidence into
  // the hidden one would look like the click did nothing.
  function activeDrawer() {
    return state.view === "map" ? $("#map-drawer") : $("#drawer");
  }

  async function selectDma(dmaId) {
    state.selectedDma = dmaId;
    renderQueue();
    const drawer = activeDrawer();
    // Replace the drawer contents rather than appending to them, so the
    // loading placeholder cannot survive into the rendered evidence.
    clear(drawer);
    drawer.appendChild(el("div", { class: "loading", text: "Loading " + dmaId + "..." }));

    let detail;
    try {
      detail = await api("/api/dma/" + encodeURIComponent(dmaId));
    } catch (err) {
      clear(drawer);
      drawer.appendChild(el("div", { class: "reason-box is-conflict", text: "Could not load " + dmaId + ": " + err.message }));
      return;
    }

    if (detail.dma) dmaNames[dmaId] = detail.dma.name || dmaId;
    renderQueue();
    clear(drawer);
    drawDetail(drawer, detail);
    // The map highlights the selected DMA, so it has to be redrawn.
    if (state.view === "map") loadMap();
  }

  function drawDetail(drawer, detail) {
    const a = detail.assessment;
    const dma = detail.dma || {};

    drawer.appendChild(el("h2", { text: a.dma_id }));
    drawer.appendChild(el("p", {
      class: "drawer-sub",
      text: [dma.name, dma.zone_code, dma.population_est ? dma.population_est + " people" : ""]
        .filter(Boolean).join(" · "),
    }));

    // -- the two numbers, side by side, never merged ----------------------
    drawer.appendChild(el("h3", { text: "Assessment" }));
    drawer.appendChild(el("dl", { class: "kv" }, [
      el("dt", { text: "Rank" }), el("dd", { text: "#" + a.rank }),
      el("dt", { text: "Priority" }), el("dd", { text: fmt(a.priority_score, 3) + "  (orders the queue)" }),
      el("dt", { text: "Confidence" }), el("dd", { text: fmt(a.confidence, 3) + "  (gates the action)" }),
      el("dt", { text: "Next step" }), el("dd", { text: a.next_step.replace(/_/g, " ") }),
      el("dt", { text: "Owner role" }), el("dd", { text: a.suggested_owner_role || "--" }),
    ]));

    if (a.review_required) {
      drawer.appendChild(el("div", { class: "reason-box is-conflict" }, [
        el("strong", { text: "Held for a human. " }),
        document.createTextNode(a.review_reason || ""),
      ]));
    }

    if (a.conflicts && a.conflicts.length) {
      drawer.appendChild(el("h3", { text: "Where the signals disagree" }));
      a.conflicts.forEach((c) => {
        drawer.appendChild(el("div", { class: "reason-box is-conflict", text: c }));
      });
    }

    if (a.degraded) {
      drawer.appendChild(el("h3", { text: "Degraded inputs" }));
      drawer.appendChild(el("div", {
        class: "reason-box is-degraded",
        text: "Degraded roles: " + (a.degraded_roles || []).join(", ") +
          ". Confidence is capped because the assessment rests on less evidence than it would normally need.",
      }));
    }

    if (a.alert_bn) {
      drawer.appendChild(el("h3", { text: "Operator alert (Bangla)" }));
      drawer.appendChild(el("div", { class: "alert-bn", text: a.alert_bn }));
      drawer.appendChild(el("p", { class: "small faint", text: "English: " + (a.alert_en || "") }));
    }

    // -- the ranking breakdown --------------------------------------------
    drawer.appendChild(el("h3", { text: "Why this rank" }));
    (a.factor_breakdown || []).forEach((f) => {
      const contribution = f.contribution || 0;
      const maxContribution = Math.max.apply(
        null,
        (a.factor_breakdown || []).map((x) => x.contribution || 0).concat([0.001])
      );
      const pct = Math.round((contribution / maxContribution) * 100);
      drawer.appendChild(el("div", { class: "factor" }, [
        el("div", { class: "factor-head" }, [
          el("span", { class: "factor-role", text: f.role }),
          el("span", {
            class: "factor-contrib",
            text: "score " + fmt(f.score, 3) + " x weight " + fmt(f.weight, 2) +
              " = " + fmt(contribution, 3),
          }),
        ]),
        el("div", { class: "factor-track" }, [
          el("div", {
            class: "factor-fill" + (f.degraded ? " is-degraded" : ""),
            style: "width:" + pct + "%",
          }),
        ]),
        f.degraded
          ? el("div", { class: "factor-note", text: "degraded: " + (f.degrade_reason || "input unavailable") })
          : null,
      ]));
    });

    // -- the alternatives --------------------------------------------------
    if (a.alternatives && a.alternatives.length) {
      drawer.appendChild(el("h3", { text: "Other explanations considered" }));
      a.alternatives.forEach((alt) => {
        drawer.appendChild(el("div", { class: "reason-box" }, [
          el("strong", { text: alt.label + ". " }),
          document.createTextNode(alt.detail || ""),
        ]));
      });
    }

    // -- what the machine did NOT decide -------------------------------------
    if (a.human_decisions && a.human_decisions.length) {
      drawer.appendChild(el("h3", { text: "Decided by a person, not by the platform" }));
      drawer.appendChild(el("p", {
        class: "small faint",
        text: "These parts of the judgement were never the platform's to make. It ranks, explains and holds — a person acts.",
      }));
      const list = el("ul", { class: "human-decisions" });
      a.human_decisions.forEach((d) => {
        list.appendChild(el("li", { text: d }));
      });
      drawer.appendChild(list);
    }

    // -- the metric series --------------------------------------------------
    const series = detail.series || [];
    if (series.length) {
      drawer.appendChild(el("h3", { text: "Apparent loss history" }));
      drawer.appendChild(el("p", {
        class: "small faint",
        text: "inflow - metered consumption, per day. A rising line is loss; a negative value is physically impossible and points at a metering artefact.",
      }));
      drawer.appendChild(sparkline(series));
      const flagged = series.filter((s) => (s.data_quality_flags || "") !== "ok");
      if (flagged.length) {
        drawer.appendChild(el("p", {
          class: "small faint",
          text: "Flagged readings: " + flagged.length + " of " + series.length +
            " (" + Array.from(new Set(flagged.map((s) => s.data_quality_flags))).join(", ") + ")",
        }));
      }
    }

    // -- the evidence --------------------------------------------------------
    drawer.appendChild(el("h3", { text: "Evidence" }));
    (a.evidence || []).forEach((ev) => {
      drawer.appendChild(el("div", { class: "evidence-item" }, [
        el("div", { class: "evidence-label", text: ev.label }),
        el("div", { class: "evidence-value", text: String(ev.value) }),
        ev.detail ? el("div", { class: "evidence-detail", text: ev.detail }) : null,
        el("div", { class: "evidence-source", text: "source: " + (ev.source || "n/a") }),
      ]));
    });

    // -- case creation ------------------------------------------------------
    drawer.appendChild(el("h3", { text: "Open a case" }));
    const ownerSel = el("select", { id: "case-owner" }, [
      el("option", { value: "", text: "-- pick an owner role --" }),
      el("option", { value: "crew_lead_night", text: "crew_lead_night (acoustic / leak detection)" }),
      el("option", { value: "zone_engineer_mirpur", text: "zone_engineer_mirpur (zone engineer)" }),
      el("option", { value: "meter_audit_team", text: "meter_audit_team (metering / billing)" }),
      el("option", { value: "nrw_analyst", text: "nrw_analyst (validation)" }),
      el("option", { value: "control_room_coordinator", text: "control_room_coordinator (control room)" }),
    ]);
    const titleInput = el("input", {
      id: "case-title",
      type: "text",
      maxlength: "200",
      placeholder: "Short description of what to investigate",
    });
    const woInput = el("input", {
      id: "case-wo",
      type: "text",
      maxlength: "32",
      placeholder: "linked work order (optional)",
    });

    drawer.appendChild(el("div", { class: "form-row" }, [el("label", { text: "Owner role" }), ownerSel]));
    drawer.appendChild(el("div", { class: "form-row" }, [el("label", { text: "Title" }), titleInput]));
    drawer.appendChild(el("div", { class: "form-row" }, [el("label", { text: "Linked work order" }), woInput]));
    drawer.appendChild(el("div", { class: "form-actions" }, [
      el("button", {
        class: "btn btn-primary btn-sm",
        text: "Open case",
        onclick: () => openCase(a, ownerSel.value, titleInput.value, woInput.value),
      }),
      el("button", {
        class: "btn btn-sm",
        text: "Copy explanation",
        onclick: () => copyExplanation(a),
      }),
    ]));

    // -- the work orders ------------------------------------------------------
    if ((detail.work_orders || []).length) {
      drawer.appendChild(el("h3", { text: "Work orders" }));
      detail.work_orders.forEach((wo) => {
        drawer.appendChild(el("div", { class: "evidence-item" }, [
          el("div", { class: "evidence-label", text: wo.wo_id + " -- " + (wo.status || "") }),
          el("div", { class: "evidence-detail", text:
            "opened " + (wo.opened_at || "?") + " | type " + (wo.type || "?") +
            " | owner " + (wo.assignee_role || "unassigned") +
            (wo.sla_hours_remaining !== null && wo.sla_hours_remaining !== undefined
              ? " | SLA " + fmt(wo.sla_hours_remaining, 1) + " h left" : "") }),
        ]));
      });
    }

    // -- critical sites --------------------------------------------------------
    if ((detail.critical_sites || []).length) {
      drawer.appendChild(el("h3", { text: "Critical sites in this DMA" }));
      detail.critical_sites.forEach((site) => {
        drawer.appendChild(el("div", { class: "evidence-item" }, [
          el("div", { class: "evidence-label", text: site.name }),
          el("div", { class: "evidence-detail", text: site.site_type }),
        ]));
      });
    }

    // -- feed status ------------------------------------------------------------
    if ((detail.feed_status || []).length) {
      drawer.appendChild(el("h3", { text: "Feed status" }));
      detail.feed_status.forEach((feed) => {
        drawer.appendChild(el("div", { class: "evidence-item" }, [
          el("div", { class: "evidence-label", text: feed.sensor_id + " -- " + (feed.feed_status || "") }),
          el("div", { class: "evidence-detail", text: "last live at " + (feed.last_live_at || "?") }),
        ]));
      });
    }
  }

  function sparkline(series) {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("class", "spark");
    svg.setAttribute("viewBox", "0 0 300 74");
    svg.setAttribute("preserveAspectRatio", "none");

    const values = series.map((s) => (s.apparent_loss_kl === null ? null : s.apparent_loss_kl));
    const clean = values.filter((v) => v !== null);
    if (!clean.length) return svg;

    const min = Math.min.apply(null, clean);
    const max = Math.max.apply(null, clean);
    const span = (max - min) || 1;
    const pad = 4;

    // Zero line -- negative loss is impossible, so it must be visible.
    const zeroY = pad + (1 - (0 - min) / span) * (74 - 2 * pad);
    if (min < 0) {
      const zero = document.createElementNS(ns, "line");
      zero.setAttribute("x1", 0);
      zero.setAttribute("x2", 300);
      zero.setAttribute("y1", zeroY);
      zero.setAttribute("y2", zeroY);
      zero.setAttribute("stroke", "#7f1d1d");
      zero.setAttribute("stroke-width", "1");
      zero.setAttribute("stroke-dasharray", "3 3");
      svg.appendChild(zero);
    }

    const step = series.length > 1 ? 300 / (series.length - 1) : 300;
    let path = "";
    let open = false;
    values.forEach((v, i) => {
      if (v === null) { open = false; return; }
      const x = i * step;
      const y = pad + (1 - (v - min) / span) * (74 - 2 * pad);
      path += (open ? "L" : "M") + x.toFixed(1) + " " + y.toFixed(1) + " ";
      open = true;
    });

    const line = document.createElementNS(ns, "path");
    line.setAttribute("d", path.trim());
    line.setAttribute("fill", "none");
    line.setAttribute("stroke", "#38bdf8");
    line.setAttribute("stroke-width", "1.5");
    svg.appendChild(line);

    return svg;
  }

  async function openCase(assessment, ownerRole, title, woId) {
    if (!title || !title.trim()) {
      toast("A case needs a title.", "error");
      return;
    }
    if (!ownerRole) {
      toast("Pick an owner role first -- every case needs an owner.", "error");
      return;
    }
    try {
      const created = await api("/api/cases", {
        method: "POST",
        body: JSON.stringify({
          dma_id: assessment.dma_id,
          title: title.trim(),
          owner_role: ownerRole,
          next_step: assessment.next_step,
          priority_score: assessment.priority_score,
          confidence: assessment.confidence,
          risk_patterns: assessment.risk_patterns || [],
          linked_wo_id: woId || "",
        }),
      });
      toast("Case " + created.case_id + " opened.", "ok");
      state.selectedCase = created.case_id;
      switchView("cases");
      await loadCases();
    } catch (err) {
      toast("Could not open the case: " + err.message, "error");
    }
  }

  async function copyExplanation(assessment) {
    const text = [
      "DMA " + assessment.dma_id + " (rank #" + assessment.rank + ")",
      "Priority " + fmt(assessment.priority_score, 3) +
        " | Confidence " + fmt(assessment.confidence, 3),
      "Pattern: " + (assessment.risk_patterns || []).join(", "),
      "Next step: " + assessment.next_step + " -- " + assessment.next_step_reason,
      assessment.conflicts && assessment.conflicts.length
        ? "Signals disagree: " + assessment.conflicts.join(" ")
        : "",
      "Evidence:",
    ].concat(
      (assessment.evidence || []).map(
        (e) => "  - " + e.label + " = " + e.value + (e.detail ? " (" + e.detail + ")" : "")
      )
    ).filter(Boolean).join("\n");

    try {
      await navigator.clipboard.writeText(text);
      toast("Explanation copied to the clipboard.", "ok");
    } catch (err) {
      toast("Clipboard unavailable: " + err.message, "error");
    }
  }

  // ----------------------------------------------------------------- map

  async function loadMap() {
    const svg = clear($("#map-svg"));
    let data;
    try {
      data = await api("/api/map");
    } catch (err) {
      svg.appendChild(el("text", { x: 20, y: 40, fill: "#f87171", text: "Map unavailable: " + err.message }));
      return;
    }

    const ns = "http://www.w3.org/2000/svg";
    const W = 1000;
    const H = 700;

    // Project lat/lon onto the SVG canvas. The Data_Pack DMAs sit around
    // Dhaka, so a simple equirectangular projection with the latitude
    // scaled by cos(lat) is more than accurate enough for a schematic
    // operator map.
    const centres = (data.centres || []).filter((c) => c.lat !== null && c.lon !== null);
    if (!centres.length) {
      svg.appendChild(el("text", { x: 20, y: 40, fill: "#64748b", text: "No DMA centroids available." }));
      return;
    }

    const lats = centres.map((c) => c.lat);
    const lons = centres.map((c) => c.lon);
    const midLat = (Math.min.apply(null, lats) + Math.max.apply(null, lats)) / 2;
    const kx = Math.cos((midLat * Math.PI) / 180);

    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    centres.forEach((c) => {
      const x = c.lon * kx;
      const y = c.lat;
      minX = Math.min(minX, x); maxX = Math.max(maxX, x);
      minY = Math.min(minY, y); maxY = Math.max(maxY, y);
    });
    const spanX = (maxX - minX) || 1;
    const spanY = (maxY - minY) || 1;
    const scale = Math.min((W - 120) / spanX, (H - 120) / spanY);

    function project(lon, lat) {
      return {
        x: 60 + (lon * kx - minX) * scale,
        y: H - 60 - (lat - minY) * scale,
      };
    }

    // -- boundary polygons --------------------------------------------------
    // The polygons are drawn FIRST so the centroid markers sit on top of
    // them. A marker overlapping a polygon would otherwise swallow the
    // polygon's click and leave that area of the map dead.
    (data.features || []).forEach((feature) => {
      const geometry = feature.geometry || {};
      const rings = geometry.type === "Polygon" ? geometry.coordinates
        : geometry.type === "MultiPolygon" ? [].concat.apply([], geometry.coordinates)
        : [];
      rings.forEach((ring) => {
        const points = ring.map((pair) => {
          const p = project(pair[0], pair[1]);
          return p.x.toFixed(1) + "," + p.y.toFixed(1);
        });
        const polygon = document.createElementNS(ns, "polygon");
        polygon.setAttribute("points", points.join(" "));
        polygon.setAttribute("class", "dma-shape" + (state.selectedDma === feature.dma_id ? " is-selected" : ""));
        polygon.setAttribute("fill", priorityColour(feature.priority_score));
        polygon.setAttribute("fill-opacity", "0.55");
        polygon.addEventListener("click", () => selectDma(feature.dma_id));
        const title = document.createElementNS(ns, "title");
        title.textContent = feature.dma_id + " -- priority " + fmt(feature.priority_score, 3) +
          ", confidence " + fmt(feature.confidence, 3);
        polygon.appendChild(title);
        svg.appendChild(polygon);
      });
    });

    // -- centres ----------------------------------------------------------------
    centres.forEach((c) => {
      const p = project(c.lon, c.lat);
      const group = document.createElementNS(ns, "g");

      const dot = document.createElementNS(ns, "circle");
      dot.setAttribute("cx", p.x);
      dot.setAttribute("cy", p.y);
      dot.setAttribute("r", 7);
      dot.setAttribute("fill", priorityColour(c.priority_score));
      dot.setAttribute("stroke", "#0b0f13");
      dot.setAttribute("stroke-width", 1.6);
      dot.setAttribute("class", "dma-centre-dot");
      dot.style.cursor = "pointer";
      dot.addEventListener("click", (event) => {
        event.stopPropagation();
        selectDma(c.dma_id);
      });

      const label = document.createElementNS(ns, "text");
      label.setAttribute("x", p.x);
      label.setAttribute("y", p.y - 12);
      label.setAttribute("class", "dma-centre");
      label.textContent = c.dma_id.replace("DMA-", "");

      group.appendChild(dot);
      group.appendChild(label);
      svg.appendChild(group);
    });

    // -- critical sites ------------------------------------------------------------
    // Site markers are decoration: they must not intercept a click meant
    // for the DMA underneath them.
    (data.critical_sites || []).forEach((site) => {
      if (site.lat === null || site.lon === null) return;
      const p = project(site.lon, site.lat);
      const dot = document.createElementNS(ns, "circle");
      dot.setAttribute("cx", p.x);
      dot.setAttribute("cy", p.y);
      dot.setAttribute("r", 3.4);
      dot.setAttribute("class", "site-dot");
      const title = document.createElementNS(ns, "title");
      title.textContent = (site.name || "site") + " (" + (site.site_type || "") + ")";
      dot.appendChild(title);
      svg.appendChild(dot);
    });
  }

  // ---------------------------------------------------------------- cases

  async function loadCases() {
    const list = clear($("#cases-list"));
    try {
      const data = await api("/api/cases");
      state.cases = data.cases || [];
    } catch (err) {
      list.appendChild(el("div", { class: "reason-box is-conflict", text: "Could not load cases: " + err.message }));
      return;
    }

    if (!state.cases.length) {
      list.appendChild(el("div", { class: "loading", text: "No cases yet. Open one from the queue." }));
      return;
    }

    state.cases.forEach((c) => {
      const node = el("div", {
        class: "case-item" + (state.selectedCase === c.case_id ? " is-selected" : ""),
        onclick: () => selectCase(c.case_id),
      }, [
        el("div", { class: "case-head" }, [
          el("span", { class: "case-title", text: c.title }),
          el("span", { class: "chip status-" + c.status, text: c.status.replace(/_/g, " ") }),
        ]),
        el("div", { class: "case-meta", text:
          c.case_id + " · " + c.dma_id +
          " · owner " + (c.owner_role || "unassigned") +
          (c.owner_name ? " (" + c.owner_name + ")" : "") +
          " · priority " + fmt(c.priority_score, 3) +
          " · confidence " + fmt(c.confidence, 3) }),
        c.false_positive
          ? el("div", { class: "small", style: "color:#fcd34d", text: "documented false positive" })
          : null,
      ]);
      list.appendChild(node);
    });
  }

  async function selectCase(caseId) {
    state.selectedCase = caseId;
    await loadCases();
    const drawer = clear($("#case-drawer"));
    drawer.appendChild(el("div", { class: "loading", text: "Loading " + caseId + "..." }));

    let c;
    try {
      c = await api("/api/cases/" + encodeURIComponent(caseId));
    } catch (err) {
      drawer.appendChild(el("div", { class: "reason-box is-conflict", text: "Could not load the case: " + err.message }));
      return;
    }

    drawer.appendChild(el("h2", { text: c.case_id }));
    drawer.appendChild(el("p", { class: "drawer-sub", text: c.title }));
    drawer.appendChild(el("dl", { class: "kv" }, [
      el("dt", { text: "DMA" }), el("dd", { text: c.dma_id }),
      el("dt", { text: "Status" }), el("dd", { text: c.status.replace(/_/g, " ") }),
      el("dt", { text: "Owner role" }), el("dd", { text: c.owner_role || "unassigned" }),
      el("dt", { text: "Owner name" }), el("dd", { text: c.owner_name || "--" }),
      el("dt", { text: "Next step" }), el("dd", { text: (c.next_step || "--").replace(/_/g, " ") }),
      el("dt", { text: "Priority" }), el("dd", { text: fmt(c.priority_score, 3) }),
      el("dt", { text: "Confidence" }), el("dd", { text: fmt(c.confidence, 3) }),
      el("dt", { text: "Opened" }), el("dd", { text: c.opened_at || "--" }),
      el("dt", { text: "Work order" }), el("dd", { text: c.linked_wo_id || "--" }),
    ]));

    if (c.false_positive) {
      drawer.appendChild(el("div", { class: "case-alert" }, [
        el("strong", { text: "Documented false positive. " }),
        document.createTextNode(c.false_positive_reason || ""),
      ]));
    }

    drawer.appendChild(el("h3", { text: "Actions" }));
    drawer.appendChild(caseActions(c, drawer));

    drawer.appendChild(el("h3", { text: "Audit trail" }));
    const list = el("ul", { class: "audit-list" });
    (c.audit || []).forEach((a) => {
      list.appendChild(el("li", { class: "audit-item" }, [
        el("div", { class: "audit-action", text: a.action.replace(/_/g, " ") }),
        el("div", { class: "audit-detail", text: a.detail }),
        el("div", { class: "audit-meta", text:
          a.ts + " · " + a.actor + (a.policy_version ? " · " + a.policy_version : "") }),
      ]));
    });
    if (!(c.audit || []).length) {
      list.appendChild(el("li", { class: "audit-item", text: "No events recorded." }));
    }
    drawer.appendChild(list);
  }

  function caseActions(c, drawer) {
    const wrap = el("div", {});
    const noteInput = el("textarea", {
      id: "case-note-" + c.case_id,
      maxlength: "1000",
      placeholder: "Note (required to resolve or close)",
    });
    const ownerInput = el("input", {
      id: "case-owner-name-" + c.case_id,
      type: "text",
      maxlength: "80",
      placeholder: "Person taking it (optional)",
    });

    const terminal = c.status === "resolved" || c.status === "closed";
    if (terminal) {
      wrap.appendChild(el("div", {
        class: "reason-box",
        text: "This case is " + c.status + ". It is terminal -- the audit trail is final.",
      }));
      return wrap;
    }

    wrap.appendChild(el("div", { class: "form-row" }, [el("label", { text: "Person" }), ownerInput]));
    wrap.appendChild(el("div", { class: "form-row" }, [el("label", { text: "Note" }), noteInput]));

    const act = (path, label, body) => {
      wrap.appendChild(el("button", {
        class: "btn btn-sm" + (path.indexOf("resolve") >= 0 ? " btn-primary" : ""),
        text: label,
        onclick: async () => {
          const payload = Object.assign({
            actor: "control_room_coordinator",
            note: noteInput.value.trim(),
            owner_name: ownerInput.value.trim(),
          }, body || {});
          try {
            await api("/api/cases/" + c.case_id + "/" + path, {
              method: "POST",
              body: JSON.stringify(payload),
            });
            toast("Case updated.", "ok");
            await selectCase(c.case_id);
          } catch (err) {
            toast("Refused: " + err.message, "error");
          }
        },
      }));
    };

    const actions = el("div", { class: "form-actions" });
    if (c.status === "open") {
      actions.appendChild(el("button", {
        class: "btn btn-sm btn-primary",
        text: "Assign to crew lead",
        onclick: async () => {
          try {
            await api("/api/cases/" + c.case_id + "/assign", {
              method: "POST",
              body: JSON.stringify({
                owner_role: "crew_lead_night",
                owner_name: ownerInput.value.trim(),
                actor: "control_room_coordinator",
                note: noteInput.value.trim() || "assigned to the night crew lead",
              }),
            });
            toast("Case assigned.", "ok");
            await selectCase(c.case_id);
          } catch (err) {
            toast("Refused: " + err.message, "error");
          }
        },
      }));
    }
    if (c.status === "assigned") {
      act("acknowledge", "Acknowledge", { actor: "crew_lead_night" });
    }
    act("escalate", "Escalate", { to_owner_role: "zone_engineer_mirpur" });
    act("resolve", "Resolve", { actor: "nrw_analyst" });
    wrap.appendChild(actions);

    const fpButton = el("button", {
      class: "btn btn-sm",
      text: "Record false positive",
      onclick: async () => {
        const reason = window.prompt(
          "Why is this a false positive? (at least 8 characters, e.g. \"billing batch artefact\")"
        );
        if (!reason) return;
        try {
          await api("/api/cases/" + c.case_id + "/false-positive", {
            method: "POST",
            body: JSON.stringify({ reason: reason, actor: "nrw_analyst" }),
          });
          toast("False positive documented.", "ok");
          await selectCase(c.case_id);
        } catch (err) {
          toast("Refused: " + err.message, "error");
        }
      },
    });
    wrap.appendChild(el("div", { class: "form-actions" }, [fpButton]));

    return wrap;
  }

  // ------------------------------------------------------------ scenarios

  async function loadScenarios() {
    const grid = clear($("#scenario-grid"));
    let data;
    try {
      data = await api("/api/scenarios");
    } catch (err) {
      grid.appendChild(el("div", { class: "reason-box is-conflict", text: "Could not load scenarios: " + err.message }));
      return;
    }
    state.scenarios = data.scenarios || [];

    state.scenarios.forEach((scn) => {
      grid.appendChild(el("div", { class: "scenario-card" }, [
        el("div", { class: "scenario-id", text: "Scenario " + scn.scenario_id }),
        el("div", { class: "scenario-title", text: scn.title }),
        el("div", { class: "scenario-desc", text: scn.description }),
        el("div", { class: "scenario-files", text: "files: " + (scn.files || []).join(", ") }),
        el("div", { class: "scenario-expect", text: "Expected: " + scn.expect }),
        el("div", { class: "form-actions" }, [
          el("button", {
            class: "btn btn-primary btn-sm",
            text: "Replay " + scn.scenario_id,
            onclick: () => replayScenario(scn.scenario_id),
          }),
        ]),
      ]));
    });

    grid.appendChild(el("div", { class: "scenario-card" }, [
      el("div", { class: "scenario-id", text: "Reset" }),
      el("div", { class: "scenario-title", text: "Remove all overlays" }),
      el("div", { class: "scenario-desc", text:
        "Removes every scenario overlay row and returns the platform to the clean baseline. The starter rows and the generated history are untouched." }),
      el("div", { class: "form-actions" }, [
        el("button", {
          class: "btn btn-sm",
          text: "Reset to baseline",
          onclick: async () => {
            try {
              await api("/api/scenarios/reset", { method: "POST" });
              toast("Overlays removed; the platform is back on the baseline.", "ok");
              await loadQueue(true);
              await loadScenarios();
            } catch (err) {
              toast("Reset failed: " + err.message, "error");
            }
          },
        }),
      ]),
    ]));
  }

  async function replayScenario(id) {
    const result = clear($("#scenario-result"));
    result.hidden = false;
    result.appendChild(el("h3", { text: "Replaying scenario " + id + "..." }));
    try {
      const data = await api("/api/scenarios/" + id + "/replay", { method: "POST" });
      clear(result);
      result.appendChild(el("h3", { text: "Scenario " + data.scenario_id + ": " + data.title }));
      result.appendChild(el("p", { class: "view-sub", text: data.expect }));

      (data.findings || []).forEach((f) => {
        const facts = [];
        const fact = (label, value, cls) => {
          facts.push(el("span", { class: cls || "", text: label + ": " + value }));
        };
        if (f.confidence !== undefined) fact("confidence", fmt(f.confidence, 3));
        if (f.priority_score !== undefined) fact("priority", fmt(f.priority_score, 3));
        if (f.next_step) fact("next step", f.next_step.replace(/_/g, " "));
        if (f.review_required !== undefined) {
          fact("held for review", f.review_required ? "yes" : "no", f.review_required ? "yes" : "no");
        }
        if (f.conflict_detected !== undefined) {
          fact("conflict", f.conflict_detected ? "yes" : "no", f.conflict_detected ? "yes" : "no");
        }
        if (f.degraded !== undefined) {
          fact("degraded", f.degraded ? "yes" : "no", f.degraded ? "yes" : "no");
        }
        if (f.routes_to_verification !== undefined) {
          fact("verification first", f.routes_to_verification ? "yes" : "no",
            f.routes_to_verification ? "yes" : "no");
        }
        if (f.routes_to_meter_audit !== undefined) {
          fact("meter audit", f.routes_to_meter_audit ? "yes" : "no",
            f.routes_to_meter_audit ? "yes" : "no");
        }
        if (f.claims_leak_signature !== undefined) {
          fact("claims a leak signature", f.claims_leak_signature ? "yes" : "no",
            f.claims_leak_signature ? "no" : "yes");
        }
        if (f.owner_preserved !== undefined) {
          fact("owner preserved", f.owner_preserved ? "yes" : "no", f.owner_preserved ? "yes" : "no");
        }

        const children = [
          el("div", { class: "finding-head" }, [
            el("span", { class: "finding-dma", text: f.dma_id || f.work_order_id || "" }),
            f.status ? el("span", { class: "chip status-" + f.status, text: f.status }) : null,
          ]),
        ];
        if (f.patterns && f.patterns.length) {
          children.push(el("div", { class: "small faint", text: "patterns: " + f.patterns.join(", ") }));
        }
        if (f.conflicts && f.conflicts.length) {
          children.push(el("div", { class: "reason-box is-conflict", text: f.conflicts.join(" ") }));
        }
        if (f.alternatives && f.alternatives.length) {
          children.push(el("div", { class: "small faint", text: "alternatives: " + f.alternatives.join("; ") }));
        }
        children.push(el("div", { class: "finding-facts" }, facts));
        result.appendChild(el("div", { class: "finding" }, children));
      });

      await loadQueue(true);
      toast("Scenario " + id + " replayed.", "ok");
    } catch (err) {
      clear(result);
      result.appendChild(el("div", { class: "reason-box is-conflict", text: "Replay failed: " + err.message }));
    }
  }

  // -------------------------------------------------------- observability

  async function loadObservability() {
    const grid = clear($("#obs-grid"));
    let health;
    let metrics;
    try {
      health = await api("/api/health");
      metrics = await api("/api/metrics");
    } catch (err) {
      grid.appendChild(el("div", { class: "reason-box is-conflict", text: "Could not load health: " + err.message }));
      return;
    }

    const card = (title, rows) => {
      const c = el("div", { class: "obs-card" }, [el("h3", { text: title })]);
      rows.forEach((row) => {
        c.appendChild(el("div", { class: "obs-row" }, [
          el("span", { text: row[0] }),
          el("span", { class: row[2] || "", text: row[1] }),
        ]));
      });
      grid.appendChild(c);
    };

    card("Service", [
      ["status", health.status, health.status === "ok" ? "obs-ok" : "obs-bad"],
      ["ready", String(health.ready), health.ready ? "obs-ok" : "obs-bad"],
      ["uptime", health.uptime_seconds + " s"],
      ["platform clock", health.platform_now],
      ["ranking mode", health.checks.ranking ? health.checks.ranking.mode : "n/a"],
    ]);

    Object.keys(health.checks || {}).forEach((name) => {
      const check = health.checks[name];
      card("check: " + name, Object.keys(check).map((k) => [
        k,
        String(check[k]),
        k === "ok" ? (check[k] ? "obs-ok" : "obs-bad") : "",
      ]));
    });

    const counters = metrics.counters || {};
    card("Counters", Object.keys(counters).map((k) => [k, String(counters[k])]));

    card("Versions", [
      ["policy version", metrics.policy_version],
      ["pipeline version", metrics.pipeline_version],
    ]);
  }

  // ------------------------------------------------------------- loading

  async function loadQueue(force) {
    try {
      const data = await api("/api/queue" + (force ? "?force=true" : ""));
      state.queue = data;
      // The queue payload carries the DMA names, so every row can be
      // labelled without opening each one.
      if (data.names) {
        Object.keys(data.names).forEach((dmaId) => {
          dmaNames[dmaId] = data.names[dmaId];
        });
      }
      renderMode(data.mode, data.note);
      $("#platform-clock").textContent = data.policy_version + " · " + data.pipeline_version;
      renderQueue();
    } catch (err) {
      toast("Could not load the queue: " + err.message, "error");
    }
  }

  function switchView(view) {
    state.view = view;
    $$(".tab").forEach((tab) => {
      tab.classList.toggle("is-active", tab.dataset.view === view);
    });
    $$(".view").forEach((section) => {
      section.classList.toggle("is-active", section.id === "view-" + view);
    });

    if (view === "map") loadMap();
    if (view === "cases") loadCases();
    if (view === "scenarios") loadScenarios();
    if (view === "observability") loadObservability();
  }

  // ---------------------------------------------------------------- init

  function init() {
    $$(".tab").forEach((tab) => {
      tab.addEventListener("click", () => switchView(tab.dataset.view));
    });

    $("#btn-refresh").addEventListener("click", async () => {
      $("#btn-refresh").disabled = true;
      try {
        await api("/api/refresh", { method: "POST" });
        await loadQueue(true);
        toast("Ranking refreshed.", "ok");
      } catch (err) {
        toast("Refresh failed: " + err.message, "error");
      }
      $("#btn-refresh").disabled = false;
    });

    loadQueue(false);
    // Keep the header honest about the platform's state without the
    // operator having to reload the page.
    setInterval(() => {
      if (state.view === "queue") loadQueue(false);
    }, 30000);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
