/**
 * Train Tracker — Home Assistant Sidebar Panel
 * Native Web Component (no build step required), styled with HA theme tokens.
 */

import { UK_STATIONS } from "./stations.js";

// Ignores case and punctuation, so "walton on thames" finds Walton-on-Thames.
const searchKey = (text) =>
  text
    .toUpperCase()
    .replace(/&/g, " AND ")
    .replace(/['’.]/g, "")
    .replace(/[^A-Z0-9]+/g, " ")
    .trim();

const STATION_INDEX = UK_STATIONS.map(([crs, name]) => {
  const key = searchKey(name);
  // Also without "London", so "waterloo" finds London Waterloo before Waterloo (Merseyside).
  return { crs, name, keys: [key, key.replace(/^LONDON /, "")] };
});

/** Stations matching a typed name or CRS code, best match first. */
function findStations(typed) {
  const q = searchKey(typed);
  if (q.length < 2) return [];
  const rank = ({ crs, keys }) => {
    if (crs === q || keys.includes(q)) return 0;
    if (keys.some((key) => key.startsWith(q))) return 1;
    if (keys[0].includes(` ${q}`)) return 2;
    return keys[0].includes(q) ? 3 : 4;
  };
  return STATION_INDEX.map((station) => [rank(station), station])
    .filter(([r]) => r < 4)
    .sort(([a], [b]) => a - b)
    .map(([, station]) => station);
}

class TrainTrackerPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._hass = null;
    this._narrow = false;
    this._state = null;
    this._loading = true;
    this._refreshing = false;
    this._error = null;
    this._selectedEntryId = window.localStorage.getItem("train_tracker_entry_id") || null;
    this._direction = new Date().getHours() < 13 ? "outbound" : "homebound";
    this._settingsOpen = false;
    this._settingsPayload = null;
    this._savingSettings = false;
    this._delayRepayEntries = [];
    this._expandedClaimId = null;
    this._copiedField = null;
    this._pollTimer = null;
    // Live Trains tab state
    this._liveMode = false;
    this._learningMode = false;
    this._learning = null;
    this._liveText = { from: "", to: "" };
    this._liveTyping = null; // "from" or "to" while its suggestions are showing
    this._liveRequest = null; // the search in progress, if any
    this._liveResults = null;
    this._liveError = null;
  }

  set hass(hass) {
    const firstLoad = !this._hass;
    this._hass = hass;
    if (firstLoad) {
      this._fetchState();
      this._startPolling();
    }
  }

  set narrow(value) {
    this._narrow = Boolean(value);
    this._render();
  }

  disconnectedCallback() {
    if (this._pollTimer) {
      clearInterval(this._pollTimer);
      this._pollTimer = null;
    }
  }

  _startPolling() {
    if (this._pollTimer) clearInterval(this._pollTimer);
    this._pollTimer = setInterval(() => {
      if (!this._settingsOpen) this._fetchState(true);
    }, 30000);
  }

  async _openSettings() {
    if (!this._hass) return;
    try {
      const msg = { type: "train_tracker/get_user_settings" };
      if (this._selectedEntryId) msg.entry_id = this._selectedEntryId;
      this._settingsPayload = await this._hass.callWS(msg);
      this._settingsOpen = true;
      this._error = null;
    } catch (err) {
      this._error = err?.message || "Unable to load profile settings.";
    }
    this._render();
  }

  async _saveSettings(formEl) {
    if (!this._hass || !this._settingsPayload) return;
    const fd = new FormData(formEl);
    const settings = {
      commuter_name: fd.get("commuter_name"),
      tracker_entity: fd.get("tracker_entity"),
      commuter_notify_service: fd.get("commuter_notify_service"),
      partner_notify_service: fd.get("partner_notify_service"),
      home_station: fd.get("home_station"),
      work_station: fd.get("work_station"),
      primary_via: fd.get("primary_via"),
      fallback_via: fd.get("fallback_via"),
      approach_radius_m: Number(fd.get("approach_radius_m")),
      response_timeout_min: Number(fd.get("response_timeout_min")),
      min_change_sec: Number(fd.get("min_change_sec")),
      door_close_sec: Number(fd.get("door_close_sec")),
      delay_alert_min: Number(fd.get("delay_alert_min")),
      morning_start_hour: Number(fd.get("morning_start_hour")),
      morning_end_hour: Number(fd.get("morning_end_hour")),
      evening_start_hour: Number(fd.get("evening_start_hour")),
      evening_end_hour: Number(fd.get("evening_end_hour")),
    };

    this._savingSettings = true;
    this._render();
    try {
      this._state = await this._hass.callWS({
        type: "train_tracker/save_user_settings",
        entry_id: this._settingsPayload.entry_id,
        settings,
      });
      this._settingsOpen = false;
      this._settingsPayload = null;
      this._error = null;
    } catch (err) {
      this._error = err?.message || "Failed to save profile settings.";
    } finally {
      this._savingSettings = false;
      this._render();
    }
  }

  async _fetchState(silent = false) {
    if (!this._hass) return;
    if (!silent) {
      this._loading = true;
      this._render();
    }
    try {
      const msg = { type: "train_tracker/state" };
      if (this._selectedEntryId) msg.entry_id = this._selectedEntryId;
      this._state = await this._hass.callWS(msg);
      // Only adopt server's entry_id on first load; never let a stale response
      // overwrite an explicit tab selection the user has already made.
      if (!this._selectedEntryId && this._state?.selected_entry_id) {
        this._selectedEntryId = this._state.selected_entry_id;
      }
      this._error = null;
    } catch (err) {
      this._error = err?.message || "Unable to load Train Tracker state.";
    } finally {
      this._loading = false;
      this._render();
    }
    // Load delay repay log in background (non-blocking)
    this._fetchDelayRepay();
  }

  async _fetchDelayRepay() {
    if (!this._hass) return;
    try {
      const msg = { type: "train_tracker/delay_repay_log" };
      const result = await this._hass.callWS(msg);
      this._delayRepayEntries = result?.entries || [];
      // Update only the delay repay section in-place to avoid a full re-render
      // race with the already-wired main DOM.
      const section = this.shadowRoot?.querySelector(".dr-section-host");
      if (section) {
        try {
          section.innerHTML = this._renderDelayRepay();
          this._wireDelayRepay();
        } catch (e) {
          console.error("[TrainTracker] delay repay render error:", e);
        }
      } else {
        // Section not in DOM yet — fall back to full render.
        this._render();
      }
    } catch (err) {
      console.error("[TrainTracker] delay_repay_log fetch failed:", err);
    }
  }

  _toggleClaimExpand(entryId) {
    this._expandedClaimId = this._expandedClaimId === entryId ? null : entryId;
    this._copiedField = null;
    this._updateDelayRepaySection();
  }

  async _copyField(fieldKey, value) {
    try {
      await navigator.clipboard.writeText(value);
      this._copiedField = fieldKey;
      this._updateDelayRepaySection();
      setTimeout(() => {
        this._copiedField = null;
        this._updateDelayRepaySection();
      }, 1800);
    } catch (_) {}
  }

  async _toggleDelayRepayClaimed(delayId, currentlyClaimed) {
    if (!this._hass) return;
    try {
      const result = await this._hass.callWS({
        type: "train_tracker/delay_repay_mark_claimed",
        delay_id: delayId,
        claimed: !currentlyClaimed,
      });
      this._delayRepayEntries = result?.entries || [];
      this._updateDelayRepaySection();
    } catch (_) {
      // non-critical
    }
  }

  async _callAction(type, payload = {}) {
    if (!this._hass) return;
    this._refreshing = true;
    this._render();
    try {
      const msg = { type, ...payload };
      if (this._selectedEntryId) msg.entry_id = this._selectedEntryId;
      this._state = await this._hass.callWS(msg);
      this._error = null;
    } catch (err) {
      this._error = err?.message || "Action failed.";
    } finally {
      this._refreshing = false;
      this._render();
    }
  }

  _renderCommuterSwitcher() {
    const commuters = this._state?.commuters || [];
    const pills = commuters
      .map((c) => {
        const active = !this._liveMode && c.entry_id === this._selectedEntryId;
        const trackingDot =
          c.status === "tracking" ? `<span class="live-dot" title="Tracking active"></span>` : "";
        return `
          <button
            class="commuter-pill ${active ? "active" : ""}"
            data-entry-id="${this._escape(c.entry_id)}"
          >
            ${trackingDot}
            <span>${this._escape(c.commuter_name)}</span>
            <span class="pill-route">${this._escape(c.home_station)} ↔ ${this._escape(
          c.work_station
        )}</span>
          </button>
        `;
      })
      .join("");
    const liveBtn = `
      <button class="commuter-pill ${this._liveMode ? "active" : ""}" data-live-trains="1">
        <span>🔍 Live Trains</span>
      </button>
    `;
    const learnBtn = `
      <button class="commuter-pill ${this._learningMode ? "active" : ""}" data-learning="1">
        <span>Learning</span>
      </button>
    `;
    return `<div class="commuter-bar">${pills}${liveBtn}${learnBtn}</div>`;
  }

  _formatMargin(sec) {
    if (sec === null || sec === undefined) return "";
    const sign = sec < 0 ? "-" : "";
    const abs = Math.abs(sec);
    const m = Math.floor(abs / 60);
    const s = abs % 60;
    return s ? `${sign}${m}m ${s}s` : `${sign}${m}m`;
  }

  _connBadge(status, marginSec, isUnofficial) {
    if (status === "direct") {
      return `<span class="badge badge-direct">Direct</span>`;
    }
    const marginText = this._formatMargin(marginSec);
    const uno = isUnofficial ? " • Unofficial" : "";
    if (status === "comfortable") {
      return `<span class="badge badge-ok">Change ${marginText}</span>`;
    }
    if (status === "tight") {
      return `<span class="badge badge-warn">Tight ${marginText}${uno}</span>`;
    }
    if (status === "at_risk") {
      return `<span class="badge badge-danger">At Risk ${marginText}</span>`;
    }
    return `<span class="badge badge-muted">No connection</span>`;
  }

  _escape(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  _inboundLine(svc) {
    const inb = svc?.inbound;
    if (!inb) return "";
    const late = inb.lateness_sec;
    let status;
    if (inb.is_cancelled) status = "cancelled";
    else if (late == null) status = inb.expected || "no update";
    else if (late > 60) status = `${Math.round(late / 60)} min late`;
    else status = "on time";
    const cls = inb.is_cancelled || (late != null && late > 300) ? "badge-danger" : "badge-muted";
    const from = inb.origin_name ? ` from ${this._escape(inb.origin_name)}` : "";
    return `<span class="badge ${cls}">Inbound ${this._escape(inb.headcode || "train")}${from} at ${this._escape(inb.at_crs)}, ${this._escape(status)}</span>`;
  }

  _coachPill(svc) {
    const coaches = svc?.coaches;
    if (!coaches || coaches <= 0) return "";
    if (svc.is_short_formed) {
      return `<span class="badge badge-danger">${this._escape(coaches)} coaches • Short</span>`;
    }
    return `<span class="badge badge-muted">${this._escape(coaches)} coaches</span>`;
  }

  _renderActiveJourney(journey) {
    if (!journey || (journey.status !== "tracking" && journey.status !== "arrived")) {
      return "";
    }
    const svc = journey.active_service;
    const conn = journey.connecting_service;
    const isArrived = journey.status === "arrived";
    const lockBadge =
      journey.lock_mode === "gps_guessed"
        ? `<span class="badge badge-warn">GPS Auto-Match</span>`
        : `<span class="badge badge-ok">Confirmed</span>`;

    const delayBadge =
      journey.delay_minutes > 0
        ? `<span class="badge badge-danger">+${journey.delay_minutes}m late</span>`
        : `<span class="badge badge-ok">On time</span>`;

    const lastLateSec = journey.last_passed_lateness_sec;
    const lastLateText = journey.last_passed_lateness_text || "";
    const lastPassedTime = journey.last_passed_stop_time || "";
    const lastSubParts = [lastPassedTime, lastLateText].filter(Boolean);
    const lastSubCls =
      lastLateSec == null
        ? ""
        : lastLateSec >= 60
        ? "status-warn"
        : "status-ok";

    const allCps = svc?.calling_points || [];
    const boardIdx = svc?.board_crs
      ? allCps.findIndex((cp) => cp.crs === svc.board_crs)
      : -1;
    const startIdx = boardIdx > 2 ? boardIdx - 2 : 0;
    const alightCrs = conn
      ? journey.active_option?.interchange_crs
      : journey.destination_crs;
    const alightIdx = alightCrs
      ? allCps.findIndex((cp, i) => i >= Math.max(0, boardIdx) && cp.crs === alightCrs)
      : -1;
    const endIdx =
      alightIdx >= 0 && alightIdx + 3 < allCps.length ? alightIdx + 3 : allCps.length;
    const visibleCps = allCps.slice(startIdx, endIdx);
    const hiddenBefore = startIdx;
    const hiddenAfter = allCps.length - endIdx;

    const beforeRow =
      hiddenBefore > 0
        ? `<div class="cp-row cp-passed"><span class="cp-name">… ${hiddenBefore} earlier stops from ${this._escape(
            svc?.origin_name || ""
          )}</span></div>`
        : "";
    const afterRow =
      hiddenAfter > 0
        ? `<div class="cp-row cp-passed"><span class="cp-name">… continues to ${this._escape(
            svc?.destination_name || ""
          )}</span></div>`
        : "";

    const callingPoints =
      beforeRow +
      visibleCps
        .map((cp) => {
          const cls = cp.is_cancelled
            ? "cp-cancelled"
            : cp.has_passed
            ? "cp-passed"
            : cp.crs === journey.next_stop_crs
            ? "cp-next"
            : "cp-upcoming";
          const timeStr = cp.at || cp.et || cp.st || "";
          return `
          <div class="cp-row ${cls}">
            <span class="cp-dot"></span>
            <span class="cp-name">${this._escape(cp.location_name)}</span>
            <span class="cp-time">${this._escape(timeStr)}</span>
          </div>
        `;
        })
        .join("") +
      afterRow;

    const connBlock = conn
      ? `
        <div class="conn-box ${journey.connection_status}">
          <div>
            <strong>Connecting Leg 2:</strong>
            ${this._escape(conn.std)} ${this._escape(conn.board_crs)} → ${this._escape(
          journey.destination_crs
        )}
            ${conn.platform ? `<span class="plat-pill">Plat ${this._escape(conn.platform)}</span>` : ""}
            ${this._coachPill(conn)}
          </div>
          <div>${this._connBadge(
            journey.connection_status,
            journey.connection_margin_sec,
            false
          )}</div>
        </div>
      `
      : "";

    return `
      <section class="card active-card">
        <div class="card-header">
          <div>
            <div class="eyebrow">${isArrived ? "JOURNEY ARRIVED" : "ACTIVE JOURNEY"}</div>
            <h2>
              ${this._escape(svc?.std || "")} to ${this._escape(svc?.destination_name || "")}
              ${
                svc?.platform
                  ? `<span class="plat-pill">Plat ${this._escape(svc.platform)}</span>`
                  : ""
              }
              ${this._coachPill(svc)}
            </h2>
          </div>
          <div class="badges">
            ${lockBadge}
            ${delayBadge}
          </div>
        </div>

        <div class="kpi-grid">
          <div class="kpi">
            <span class="kpi-label">ETA ${this._escape(journey.destination_crs)}</span>
            <span class="kpi-value">${this._escape(journey.eta_destination || "TBC")}</span>
          </div>
          <div class="kpi">
            <span class="kpi-label">${
              journey.next_stop_at_platform ? "At Platform" : "Next Stop"
            }</span>
            <span class="kpi-value">${this._escape(journey.next_stop_name || "—")}</span>
            <span class="kpi-sub">${this._escape(
              journey.next_stop_at_platform && journey.next_stop_eta
                ? `Dep ${journey.next_stop_eta}`
                : journey.next_stop_eta || ""
            )}</span>
          </div>
          <div class="kpi">
            <span class="kpi-label">Last Passed</span>
            <span class="kpi-value">${this._escape(journey.last_passed_stop_name || "Not departed")}</span>
            ${
              lastSubParts.length
                ? `<span class="kpi-sub ${lastSubCls}">${this._escape(lastSubParts.join(" • "))}</span>`
                : ""
            }
          </div>
        </div>

        ${
          journey.delay_reason
            ? `<div class="alert-banner alert-warn">${this._escape(journey.delay_reason)}</div>`
            : ""
        }

        ${connBlock}

        ${callingPoints ? `<div class="timeline">${callingPoints}</div>` : ""}

        <div class="action-row">
          ${
            journey.direction === "homebound"
              ? `<button class="btn btn-secondary" data-action="send_update">Send Update to Jo</button>`
              : ""
          }
          ${
            conn
              ? `<button class="btn btn-secondary" data-action="stop_interchange">Stop at ${this._escape(
                  journey.active_option?.interchange_crs || "Interchange"
                )}</button>`
              : ""
          }
          <button class="btn btn-danger" data-action="cancel">End Journey</button>
        </div>
      </section>
    `;
  }

  _renderOptions(rec, activeJourney) {
    if (!rec) {
      return `<div class="card empty">No live departure data yet. Tap Refresh to query Darwin.</div>`;
    }

    const bannerClass = rec.primary_disrupted ? "alert-danger" : "alert-info";
    const activeOptId = activeJourney?.active_option?.option_id;

    const cards = (rec.options || [])
      .map((opt) => {
        const leg1 = opt.leg1;
        const leg2 = opt.leg2;
        const isLocked = activeJourney?.status === "tracking" && activeOptId === opt.option_id;
        const plat1 = leg1.platform ? `Plat ${leg1.platform}` : "Plat TBC";
        const statusCls =
          leg1.status_text === "On time"
            ? "status-ok"
            : leg1.status_text === "Cancelled"
            ? "status-bad"
            : "status-warn";

        const leg2Line = leg2
          ? `
            <div class="leg2-row">
              <span>
                Change at <strong>${this._escape(opt.interchange_crs)}</strong>
                (arr ${this._escape(opt.interchange_arrival || "?")}) →
                <strong>${this._escape(leg2.effective_departure || leg2.std)}</strong>
                ${leg2.platform ? `<span class="plat-pill small">Plat ${this._escape(leg2.platform)}</span>` : ""}
                ${this._coachPill(leg2)}
              </span>
              ${this._connBadge(
                opt.connection_status,
                opt.connection_margin_sec,
                opt.is_unofficial_connection
              )}
            </div>
          `
          : `
            <div class="leg2-row">
              <span>${this._escape(opt.notes || "Direct service")}</span>
              ${this._connBadge(opt.connection_status, null, false)}
            </div>
          `;

        return `
          <div class="option-card ${isLocked ? "option-locked" : ""} ${
          !opt.is_viable ? "option-dim" : ""
        }">
            <div class="option-top">
              <div class="dep-block">
                <span class="dep-time">${this._escape(leg1.std || "?")}</span>
                <span class="dep-status ${statusCls}">${this._escape(leg1.status_text)}</span>
              </div>

              <div class="route-block">
                <div class="route-title">
                  <strong>${this._escape(opt.route_label)}</strong>
                  <span class="plat-pill">${this._escape(plat1)}</span>
                  ${this._coachPill(leg1)}
                  ${this._inboundLine(leg1)}
                </div>
                <div class="route-sub">
                  To ${this._escape(leg1.destination_name)}
                  ${
                    opt.total_duration_min != null
                      ? ` • ${opt.total_duration_min} min`
                      : ""
                  }
                </div>
              </div>

              <div class="arr-block">
                <span class="arr-label">Arr ${this._escape(opt.destination_crs)}</span>
                <span class="arr-time">${this._escape(
                  opt.destination_arrival || opt.interchange_arrival || "—"
                )}</span>
              </div>
            </div>

            ${leg2Line}

            ${
              opt.notes && leg2
                ? `<div class="option-note">${this._escape(opt.notes)}</div>`
                : ""
            }
            ${
              leg1.delay_reason
                ? `<div class="option-note warn">${this._escape(leg1.delay_reason)}</div>`
                : ""
            }

            <div class="option-footer">
              <button
                class="btn ${isLocked ? "btn-secondary" : "btn-primary"}"
                data-select-option="${this._escape(opt.option_id)}"
                ${isLocked ? "disabled" : ""}
              >
                ${
                  isLocked
                    ? "Tracking this train"
                    : leg1.platform
                    ? "I'm on this train"
                    : "Track & Alert Platform"
                }
              </button>
            </div>
          </div>
        `;
      })
      .join("");

    return `
      <div class="alert-banner ${bannerClass}">
        <strong>${this._escape(rec.headline)}</strong>
        ${
          rec.disruption_summary
            ? `<div class="disruption-detail">${this._escape(rec.disruption_summary)}</div>`
            : ""
        }
      </div>
      <div class="options-list">
        ${cards || `<div class="card empty">No matching services in the next 2 hours.</div>`}
      </div>
    `;
  }

  _renderLog(journey) {
    const entries = journey?.notification_log || [];
    if (!entries.length) return "";
    const rows = [...entries]
      .reverse()
      .slice(0, 8)
      .map(
        (e) => `
        <div class="log-row">
          <span class="log-time">${this._escape(e.time)}</span>
          <span class="badge ${e.recipient === "partner" ? "badge-direct" : "badge-muted"}">
            ${e.recipient === "partner" ? "Jo" : "Ben"}
          </span>
          <span class="log-msg">${this._escape(e.message)}</span>
        </div>
      `
      )
      .join("");

    return `
      <section class="card">
        <h3>Recent Notifications</h3>
        <div class="log-list">${rows}</div>
      </section>
    `;
  }

  async _searchLiveTrains() {
    const [from] = findStations(this._liveText.from);
    const [to] = findStations(this._liveText.to);
    this._liveTyping = null;
    this._liveRequest = null;
    this._liveResults = null;
    this._liveError = null;

    const unmatched = (from ? (to ? "" : this._liveText.to) : this._liveText.from).trim();
    if (!from || unmatched) {
      this._liveError = unmatched
        ? `No station matches "${unmatched}".`
        : "Enter a station to search from.";
      this._render();
      return;
    }

    this._liveText = { from: from.name, to: to?.name ?? "" };
    const request = { type: "train_tracker/live_departures", from_crs: from.crs };
    if (to) request.to_crs = to.crs;
    this._liveRequest = request;
    // On a phone, close the keyboard so it doesn't cover the results.
    if (matchMedia("(pointer: coarse)").matches) this.shadowRoot.activeElement?.blur();
    this._render();

    let results = null;
    let error = null;
    try {
      const { services } = await this._hass.callWS(request);
      results = { from, to, services };
    } catch (err) {
      error = err?.message || "Unable to load departures.";
    }
    if (this._liveRequest !== request) return; // a newer search has replaced this one
    this._liveRequest = null;
    this._liveResults = results;
    this._liveError = error;
    this._render();
  }

  _liveSuggestions(field) {
    if (this._liveTyping !== field) return "";
    return findStations(this._liveText[field])
      .slice(0, 8)
      .map(
        ({ crs, name }) =>
          `<button type="button" class="lt-suggest-item" data-name="${this._escape(name)}">
            ${this._escape(name)} <span class="lt-crs">${crs}</span>
          </button>`
      )
      .join("");
  }

  async _openLearning() {
    this._learningMode = true;
    this._liveMode = false;
    this._learning = null;
    this._render();
    try {
      this._learning = await this._hass.callWS({ type: "train_tracker/learning" });
    } catch (err) {
      this._learning = { error: err?.message || String(err) };
    }
    if (this._learningMode) this._render();
  }

  _renderLearning() {
    const data = this._learning;
    if (!data) return `<div class="card empty">Loading what Train Tracker has learnt.</div>`;
    if (data.error) {
      return `<div class="card empty">Could not load learning data: ${this._escape(data.error)}</div>`;
    }

    const lengths = data.train_lengths || [];
    const lengthRows = lengths.length
      ? lengths
          .map((t) => {
            const usual = t.usual_coaches
              ? `${t.usual_coaches} coaches`
              : `not yet (${t.days_seen} of 3 days)`;
            const history = Object.entries(t.history)
              .map(([day, coaches]) => `${day.slice(5)}: ${coaches}`)
              .join(" · ");
            return `
              <div class="learn-row">
                <div><strong>${this._escape(t.train)}</strong> <span class="pill-route">${this._escape(t.day_type)}</span></div>
                <div>Usual: ${this._escape(usual)}</div>
                <div class="learn-hist">${this._escape(history)}</div>
              </div>`;
          })
          .join("")
      : `<div class="learn-hist">Nothing learnt yet. It starts with the trains on your routes.</div>`;

    const days = data.inbound_log || [];
    const logRows = days.length
      ? days
          .map((d) => {
            const trains = d.trains
              .map((t) => {
                const inb = t.inbound;
                let text = "no link found";
                if (inb) {
                  const from = inb.origin_name ? ` from ${inb.origin_name}` : "";
                  let status;
                  if (inb.is_cancelled) status = "cancelled";
                  else if (inb.lateness_sec == null) status = inb.expected || "no update";
                  else if (inb.lateness_sec > 60) status = `${Math.round(inb.lateness_sec / 60)} min late`;
                  else status = "on time";
                  text = `${inb.headcode || "train"}${from} at ${inb.at_crs}, ${status}`;
                }
                return `
                  <div class="learn-row">
                    <div><strong>${this._escape(t.train)}</strong> <span class="learn-hist">checked ${this._escape(t.checked_at)}</span></div>
                    <div>${this._escape(text)}</div>
                  </div>`;
              })
              .join("");
            return `<div class="learn-day"><div class="learn-date">${this._escape(d.date)}</div>${trains}</div>`;
          })
          .join("")
      : `<div class="learn-hist">No inbound checks recorded yet.</div>`;

    return `
      <section class="card learn-card">
        <h3 class="lt-heading">Train lengths learnt</h3>
        ${lengthRows}
      </section>
      <section class="card learn-card">
        <h3 class="lt-heading">Inbound checks (last 8 days)</h3>
        ${logRows}
      </section>`;
  }

  _renderLiveTrains() {
    const renderField = (field, label, placeholder) => `
      <div class="lt-field">
        <label class="lt-label" for="lt-${field}">${label}</label>
        <input
          class="lt-input"
          id="lt-${field}"
          data-field="${field}"
          value="${this._escape(this._liveText[field])}"
          placeholder="${placeholder}"
          autocomplete="off"
          spellcheck="false"
          enterkeyhint="search"
        />
        <div class="lt-suggest">${this._liveSuggestions(field)}</div>
      </div>
    `;

    return `
      <section class="card lt-card">
        <h3 class="lt-heading">Live Departures</h3>
        <form class="lt-form" id="lt-form">
          <div class="lt-field-wrap">
            ${renderField("from", "From", "Station name or CRS (e.g. WYB)")}
            ${renderField(
              "to",
              `To <span class="lt-optional">(optional)</span>`,
              "Filter by destination"
            )}
          </div>
          <button class="btn btn-primary lt-search-btn">
            ${this._liveRequest ? "Searching…" : "Search"}
          </button>
        </form>
        ${
          this._liveError
            ? `<div class="alert-banner alert-danger lt-error">${this._escape(this._liveError)}</div>`
            : ""
        }
        ${this._liveResults ? this._renderLiveResults(this._liveResults) : ""}
      </section>
    `;
  }

  _renderLiveResults({ from, to, services }) {
    if (!services.length) {
      return `<p class="empty">No trains found in the next two hours.</p>`;
    }

    const rows = services
      .map((svc) => {
        const statusClass = svc.is_cancelled
          ? "status-bad"
          : svc.status_text === "On time"
          ? "status-ok"
          : "status-warn";
        const stops = svc.calling_points
          .slice(1) // the first is the station searched from
          .map((cp) => {
            const time = cp.is_cancelled ? "cancelled" : cp.effective_time ?? "";
            return this._escape(`${cp.location_name} ${time}`);
          })
          .join(" · ");
        const reason = svc.cancel_reason || svc.delay_reason;

        return `
          <div class="lt-row ${svc.is_cancelled ? "lt-cancelled" : ""}">
            <div class="lt-row-head">
              <span class="lt-time">${this._escape(svc.std)}</span>
              <span class="lt-dest">${this._escape(svc.destination_name)}</span>
              <span class="lt-status ${statusClass}">${this._escape(svc.status_text)}</span>
              ${svc.platform ? `<span class="lt-platform">Plat ${this._escape(svc.platform)}</span>` : ""}
              ${svc.coaches ? `<span class="lt-coaches">${this._escape(svc.coaches)} coaches</span>` : ""}
            </div>
            ${svc.is_cancelled ? "" : `<div class="lt-cps">${stops}</div>`}
            ${reason ? `<div class="lt-reason">${this._escape(reason)}</div>` : ""}
          </div>
        `;
      })
      .join("");

    const title = to ? `${from.name} → ${to.name}` : `Departures from ${from.name}`;
    return `
      <div class="lt-results">
        <div class="lt-results-title">${this._escape(title)}</div>
        ${rows}
      </div>
    `;
  }

  _renderDelayRepay() {
    const entries = this._delayRepayEntries;
    if (!entries) return "";

    const rows = entries
      .slice(0, 50)
      .map((e, i) => {
        const claimed = Boolean(e.claimed);
        const dateStr = e.date
          ? new Date(e.date + "T12:00:00").toLocaleDateString("en-GB", {
              weekday: "short",
              day: "numeric",
              month: "short",
              year: "numeric",
            })
          : "";
        const dirLabel = e.direction === "outbound" ? "→ Work" : "→ Home";
        const route = this._escape(e.route_label || "Direct");
        const planned =
          e.planned_departure && e.planned_arrival
            ? `${this._escape(e.planned_departure)} → ${this._escape(e.planned_arrival)}`
            : e.planned_departure
            ? `Dep ${this._escape(e.planned_departure)}`
            : "";
        const actual = e.actual_arrival ? `Arr ${this._escape(e.actual_arrival)}` : "";
        const delay = `+${e.delay_minutes} min`;
        return `
          <div class="dr-row ${claimed ? "dr-claimed" : ""}">
            <div class="dr-left">
              <span class="dr-date">${this._escape(dateStr)}</span>
              <span class="dr-route">${dirLabel} · ${route}</span>
              ${planned ? `<span class="dr-times">${planned}${actual ? ` · actual ${actual}` : ""}</span>` : ""}
            </div>
            <div class="dr-right">
              <span class="dr-delay ${claimed ? "" : "status-warn"}">${delay} late</span>
              ${
                !claimed
                  ? `<button class="btn btn-primary dr-claim-btn" data-claim-entry-idx="${i}">
                      ${this._expandedClaimId === e.id ? "Hide ▲" : "Claim →"}
                    </button>`
                  : ""
              }
              <label class="dr-claim-label" title="${claimed ? "Claimed — click to unmark" : "Mark as claimed"}">
                <input
                  type="checkbox"
                  class="dr-claim-cb"
                  data-delay-id="${this._escape(e.id)}"
                  data-claimed="${claimed ? "1" : "0"}"
                  ${claimed ? "checked" : ""}
                />
                ${claimed ? "Claimed ✓" : "Filed? ☐"}
              </label>
            </div>
          </div>
          ${this._expandedClaimId === e.id ? this._renderClaimCard(e) : ""}
        `;
      })
      .join("");

    const unclaimed = entries.filter((e) => !e.claimed).length;
    const badge =
      unclaimed > 0
        ? `<span class="dr-badge">${unclaimed} unclaimed</span>`
        : `<span class="dr-badge dr-badge-ok">All claimed</span>`;

    return `
      <section class="card">
        <div class="dr-header">
          <h3>Delay Repay Log</h3>
          ${badge}
        </div>
        ${
          entries.length === 0
            ? `<p class="empty">No eligible delays recorded yet (≥15 min threshold).</p>`
            : `<div class="dr-list">${rows}</div>`
        }
      </section>
    `;
  }

  _renderClaimCard(e) {
    const d = e.date ? new Date(e.date + "T12:00:00") : null;
    const dateStr = d
      ? d.toLocaleDateString("en-GB", {
          weekday: "long",
          day: "numeric",
          month: "long",
          year: "numeric",
        })
      : "";
    const origin = e.origin_name || e.origin_crs || "";
    const dest   = e.destination_name || e.destination_crs || "";

    const fields = [
      { key: "date",      label: "Date",              value: dateStr },
      { key: "origin",    label: "From",              value: origin },
      { key: "dest",      label: "To",                value: dest },
      { key: "dep",       label: "Planned departure", value: e.planned_departure || "" },
      { key: "arr_plan",  label: "Planned arrival",   value: e.planned_arrival || "" },
      { key: "arr_act",   label: "Actual arrival",    value: e.actual_arrival || "" },
      { key: "delay",     label: "Delay (minutes)",   value: String(e.delay_minutes) },
    ].filter((f) => f.value);

    const rows = fields
      .map((f) => {
        const copied = this._copiedField === `${e.id}:${f.key}`;
        return `
          <div class="cc-row">
            <span class="cc-label">${f.label}</span>
            <span class="cc-value">${this._escape(f.value)}</span>
            <button
              class="cc-copy ${copied ? "cc-copied" : ""}"
              data-copy-id="${this._escape(e.id)}"
              data-copy-key="${f.key}"
              data-copy-val="${this._escape(f.value)}"
              title="Copy ${f.label}"
            >${copied ? "✓" : "Copy"}</button>
          </div>`;
      })
      .join("");

    return `
      <div class="claim-card">
        <div class="claim-card-head">
          <span>Claim reference details</span>
          <a href="https://delayrepay.southwesternrailway.com/" target="_blank" rel="noopener" class="btn btn-primary cc-portal-btn">
            Open SWR Portal ↗
          </a>
        </div>
        <div class="cc-fields">${rows}</div>
      </div>
    `;
  }

  _renderSelectOptions(options, currentVal) {
    const list = [...(options || [])];
    if (currentVal && !list.some((o) => o.value === currentVal)) {
      list.splice(1, 0, { value: currentVal, label: currentVal });
    }
    return list
      .map(
        (o) =>
          `<option value="${this._escape(o.value)}" ${
            o.value === currentVal ? "selected" : ""
          }>${this._escape(o.label)}</option>`
      )
      .join("");
  }

  _renderSettingsModal() {
    if (!this._settingsOpen || !this._settingsPayload) return "";
    const s = this._settingsPayload.settings || {};
    const trackerOpts = this._renderSelectOptions(
      this._settingsPayload.tracker_options,
      s.tracker_entity || ""
    );
    const commuterNotifyOpts = this._renderSelectOptions(
      this._settingsPayload.notify_options,
      s.commuter_notify_service || ""
    );
    const partnerNotifyOpts = this._renderSelectOptions(
      this._settingsPayload.notify_options,
      s.partner_notify_service || ""
    );

    return `
      <div class="modal-backdrop" data-close-backdrop="1">
        <div class="modal-card">
          <div class="modal-header">
            <div>
              <div class="eyebrow">COMMUTER PROFILE</div>
              <h2>Settings — ${this._escape(s.commuter_name || "Commuter")}</h2>
            </div>
            <button class="icon-btn" type="button" data-close-settings="1" title="Close">✕</button>
          </div>

          <form id="profile-settings-form" class="settings-form">
            <div class="form-grid">
              <label class="field">
                <span>Commuter Name</span>
                <input name="commuter_name" required value="${this._escape(s.commuter_name)}" />
              </label>
              <label class="field">
                <span>Device Tracker / Person</span>
                <select name="tracker_entity">${trackerOpts}</select>
              </label>
              <label class="field">
                <span>Commuter Notify Service</span>
                <select name="commuter_notify_service">${commuterNotifyOpts}</select>
              </label>
              <label class="field">
                <span>Partner Notify Service (Homebound only)</span>
                <select name="partner_notify_service">${partnerNotifyOpts}</select>
              </label>
              <label class="field">
                <span>Home Station CRS</span>
                <input name="home_station" required maxlength="3" value="${this._escape(s.home_station)}" />
              </label>
              <label class="field">
                <span>Destination / Work Station CRS</span>
                <input name="work_station" required maxlength="3" value="${this._escape(s.work_station)}" />
              </label>
              <label class="field">
                <span>Primary Interchange CRS (blank = direct)</span>
                <input name="primary_via" maxlength="3" value="${this._escape(s.primary_via)}" />
              </label>
              <label class="field">
                <span>Fallback Interchange CRS codes, in order (e.g. WOK, VIR)</span>
                <input name="fallback_via" pattern="[A-Za-z]{3}([, ]+[A-Za-z]{3})*[, ]*" title="Three-letter station codes, e.g. WOK, VIR" value="${this._escape(s.fallback_via)}" />
              </label>
              <label class="field">
                <span>Approach Radius (m)</span>
                <input type="number" name="approach_radius_m" min="300" max="5000" step="100" value="${this._escape(s.approach_radius_m)}" />
              </label>
              <label class="field">
                <span>Prompt Timeout (min)</span>
                <input type="number" name="response_timeout_min" min="2" max="30" value="${this._escape(s.response_timeout_min)}" />
              </label>
              <label class="field">
                <span>Min Platform Change (sec)</span>
                <input type="number" name="min_change_sec" min="60" max="600" step="15" value="${this._escape(s.min_change_sec)}" />
              </label>
              <label class="field">
                <span>Door-Close Cutoff (sec)</span>
                <input type="number" name="door_close_sec" min="0" max="90" step="5" value="${this._escape(s.door_close_sec)}" />
              </label>
              <label class="field">
                <span>Partner Delay Alert (min)</span>
                <input type="number" name="delay_alert_min" min="2" max="30" value="${this._escape(s.delay_alert_min)}" />
              </label>
              <label class="field">
                <span>Outbound Window (Start–End Hour)</span>
                <div class="inline-pair">
                  <input type="number" name="morning_start_hour" min="4" max="11" value="${this._escape(s.morning_start_hour)}" />
                  <span>to</span>
                  <input type="number" name="morning_end_hour" min="7" max="14" value="${this._escape(s.morning_end_hour)}" />
                </div>
              </label>
              <label class="field">
                <span>Homebound Window (Start–End Hour)</span>
                <div class="inline-pair">
                  <input type="number" name="evening_start_hour" min="12" max="20" value="${this._escape(s.evening_start_hour)}" />
                  <span>to</span>
                  <input type="number" name="evening_end_hour" min="18" max="23" value="${this._escape(s.evening_end_hour)}" />
                </div>
              </label>
            </div>

            <div class="modal-footer">
              <button class="btn btn-secondary" type="button" data-close-settings="1">Cancel</button>
              <button class="btn btn-primary" type="submit" ${this._savingSettings ? "disabled" : ""}>
                ${this._savingSettings ? "Saving…" : "Save Profile"}
              </button>
            </div>
          </form>
        </div>
      </div>
    `;
  }

  _render() {
    // Rebuilding the panel destroys the focused input. Unless focus is put back, the next letter
    // typed goes to Home Assistant's shortcuts instead ("a" opens Assist).
    const {
      id: focusedId,
      value: focusedValue,
      selectionStart,
      selectionEnd,
    } = this.shadowRoot.activeElement ?? {};

    const cfg = this._state?.config || {};
    const journey = this._state?.journey || null;
    const rec =
      this._direction === "homebound" ? this._state?.homebound : this._state?.outbound;

    const homeCrs = cfg.home_station || "ASN";
    const workCrs = cfg.work_station || "WAT";

    this.shadowRoot.innerHTML = `
      <style>
        :host {
          display: block;
          min-height: 100vh;
          background: var(--primary-background-color, #111);
          color: var(--primary-text-color, #eee);
          font-family: var(--paper-font-body1_-_font-family, Roboto, sans-serif);
        }
        .topbar {
          display: flex;
          align-items: center;
          justify-content: space-between;
          padding: 12px 16px;
          background: var(--app-header-background-color, var(--primary-color, #03a9f4));
          color: var(--app-header-text-color, #fff);
          position: sticky;
          top: 0;
          z-index: 10;
        }
        .topbar-left {
          display: flex;
          align-items: center;
          gap: 10px;
        }
        .topbar h1 {
          margin: 0;
          font-size: 1.2rem;
          font-weight: 500;
        }
        .container {
          max-width: 920px;
          margin: 0 auto;
          padding: 16px;
          display: flex;
          flex-direction: column;
          gap: 14px;
        }
        .tabs[hidden] { display: none; }
        .tabs {
          display: grid;
          grid-template-columns: 1fr 1fr;
          gap: 8px;
          background: var(--card-background-color, #1c1c1c);
          padding: 6px;
          border-radius: 12px;
          border: 1px solid var(--divider-color, rgba(255,255,255,0.1));
        }
        .tab-btn {
          border: none;
          padding: 10px 12px;
          border-radius: 8px;
          font-size: 0.95rem;
          font-weight: 500;
          cursor: pointer;
          background: transparent;
          color: var(--secondary-text-color, #aaa);
        }
        .tab-btn.active {
          background: var(--primary-color, #03a9f4);
          color: #fff;
        }
        .card {
          background: var(--card-background-color, #1c1c1c);
          border: 1px solid var(--divider-color, rgba(255,255,255,0.1));
          border-radius: 12px;
          padding: 16px;
        }
        .active-card {
          border-color: var(--primary-color, #03a9f4);
        }
        .card-header {
          display: flex;
          justify-content: space-between;
          align-items: flex-start;
          gap: 12px;
          flex-wrap: wrap;
        }
        .eyebrow {
          font-size: 0.72rem;
          letter-spacing: 0.08em;
          color: var(--primary-color, #03a9f4);
          font-weight: 600;
        }
        h2, h3 { margin: 4px 0 8px 0; font-weight: 500; }
        .kpi-grid {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
          gap: 10px;
          margin: 12px 0;
        }
        .kpi {
          background: var(--secondary-background-color, rgba(255,255,255,0.04));
          padding: 10px 12px;
          border-radius: 8px;
          display: flex;
          flex-direction: column;
        }
        .kpi-label { font-size: 0.75rem; color: var(--secondary-text-color, #aaa); }
        .kpi-value { font-size: 1.15rem; font-weight: 600; margin-top: 2px; }
        .kpi-sub { font-size: 0.8rem; color: var(--secondary-text-color, #aaa); }
        .alert-banner {
          padding: 12px 14px;
          border-radius: 10px;
          font-size: 0.92rem;
          line-height: 1.4;
        }
        .alert-info {
          background: rgba(3, 169, 244, 0.14);
          border: 1px solid rgba(3, 169, 244, 0.4);
        }
        .alert-warn {
          background: rgba(255, 152, 0, 0.15);
          border: 1px solid rgba(255, 152, 0, 0.45);
          margin: 8px 0;
        }
        .alert-danger {
          background: rgba(244, 67, 54, 0.15);
          border: 1px solid rgba(244, 67, 54, 0.5);
        }
        .disruption-detail {
          margin-top: 4px;
          font-size: 0.85rem;
          opacity: 0.9;
        }
        .options-list {
          display: flex;
          flex-direction: column;
          gap: 10px;
        }
        .option-card {
          background: var(--card-background-color, #1c1c1c);
          border: 1px solid var(--divider-color, rgba(255,255,255,0.1));
          border-radius: 12px;
          padding: 14px 16px;
          display: flex;
          flex-direction: column;
          gap: 8px;
        }
        .option-locked {
          border-color: var(--success-color, #4caf50);
          box-shadow: 0 0 0 1px var(--success-color, #4caf50);
        }
        .option-dim { opacity: 0.72; }
        .option-top {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 12px;
        }
        .dep-block { min-width: 72px; }
        .dep-time { display: block; font-size: 1.35rem; font-weight: 700; }
        .dep-status { font-size: 0.78rem; font-weight: 500; }
        .status-ok { color: var(--success-color, #4caf50); }
        .status-warn { color: var(--warning-color, #ff9800); }
        .status-bad { color: var(--error-color, #f44336); }
        .route-block { flex: 1; }
        .route-title { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
        .route-sub { font-size: 0.82rem; color: var(--secondary-text-color, #aaa); margin-top: 2px; }
        .arr-block { text-align: right; min-width: 68px; }
        .arr-label { display: block; font-size: 0.72rem; color: var(--secondary-text-color, #aaa); }
        .arr-time { font-size: 1.2rem; font-weight: 600; }
        .leg2-row {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 8px;
          flex-wrap: wrap;
          font-size: 0.86rem;
          padding-top: 6px;
          border-top: 1px solid var(--divider-color, rgba(255,255,255,0.08));
        }
        .option-note { font-size: 0.8rem; color: var(--secondary-text-color, #aaa); }
        .option-note.warn { color: var(--warning-color, #ff9800); }
        .option-footer { display: flex; justify-content: flex-end; margin-top: 2px; }
        .plat-pill {
          display: inline-block;
          background: var(--primary-color, #03a9f4);
          color: #fff;
          font-size: 0.75rem;
          font-weight: 600;
          padding: 2px 8px;
          border-radius: 999px;
        }
        .plat-pill.small { font-size: 0.7rem; padding: 1px 6px; }
        .badges { display: flex; gap: 6px; flex-wrap: wrap; }
        .badge {
          display: inline-block;
          font-size: 0.75rem;
          font-weight: 600;
          padding: 3px 8px;
          border-radius: 999px;
        }
        .badge-ok { background: rgba(76, 175, 80, 0.2); color: #66bb6a; }
        .badge-warn { background: rgba(255, 152, 0, 0.22); color: #ffa726; }
        .badge-danger { background: rgba(244, 67, 54, 0.22); color: #ef5350; }
        .badge-direct { background: rgba(3, 169, 244, 0.2); color: #29b6f6; }
        .badge-muted { background: rgba(158, 158, 158, 0.2); color: #bdbdbd; }
        .conn-box {
          display: flex;
          justify-content: space-between;
          align-items: center;
          flex-wrap: wrap;
          gap: 8px;
          padding: 10px 12px;
          border-radius: 8px;
          background: var(--secondary-background-color, rgba(255,255,255,0.04));
          margin: 8px 0;
        }
        .timeline {
          margin: 12px 0;
          display: flex;
          flex-direction: column;
          gap: 6px;
          border-left: 2px solid var(--divider-color, rgba(255,255,255,0.15));
          padding-left: 14px;
        }
        .cp-row {
          display: flex;
          align-items: center;
          justify-content: space-between;
          font-size: 0.86rem;
          position: relative;
        }
        .cp-dot {
          width: 8px;
          height: 8px;
          border-radius: 50%;
          position: absolute;
          left: -19px;
          background: var(--secondary-text-color, #888);
        }
        .cp-passed { opacity: 0.55; }
        .cp-passed .cp-dot { background: var(--success-color, #4caf50); }
        .cp-next { font-weight: 700; color: var(--primary-color, #03a9f4); }
        .cp-next .cp-dot { background: var(--primary-color, #03a9f4); transform: scale(1.3); }
        .cp-cancelled { text-decoration: line-through; color: var(--error-color, #f44336); }
        .action-row {
          display: flex;
          gap: 8px;
          flex-wrap: wrap;
          margin-top: 12px;
        }
        .btn {
          border: none;
          border-radius: 8px;
          padding: 8px 14px;
          font-size: 0.86rem;
          font-weight: 600;
          cursor: pointer;
        }
        .btn:disabled { opacity: 0.6; cursor: default; }
        .btn-primary { background: var(--primary-color, #03a9f4); color: #fff; }
        .btn-secondary {
          background: var(--secondary-background-color, rgba(255,255,255,0.1));
          color: var(--primary-text-color, #eee);
        }
        .btn-danger { background: rgba(244, 67, 54, 0.2); color: #ef5350; }
        .btn-ghost {
          background: rgba(255,255,255,0.18);
          color: #fff;
        }
        .log-list { display: flex; flex-direction: column; gap: 6px; }
        .log-row { display: flex; align-items: center; gap: 8px; font-size: 0.84rem; }
        .log-time { font-family: monospace; color: var(--secondary-text-color, #aaa); }
        .empty { text-align: center; color: var(--secondary-text-color, #aaa); }
        .dr-header { display: flex; align-items: center; gap: 10px; margin-bottom: 10px; }
        .dr-header h3 { margin: 0; }
        .dr-badge {
          font-size: 0.75rem;
          font-weight: 600;
          padding: 2px 8px;
          border-radius: 10px;
          background: rgba(255,152,0,0.2);
          color: var(--warning-color, #ff9800);
        }
        .dr-badge-ok {
          background: rgba(76,175,80,0.15);
          color: var(--success-color, #4caf50);
        }
        .dr-list { display: flex; flex-direction: column; gap: 6px; }
        .dr-row {
          display: flex;
          align-items: flex-start;
          justify-content: space-between;
          gap: 12px;
          padding: 8px 10px;
          border-radius: 8px;
          background: var(--secondary-background-color, rgba(255,255,255,0.05));
          font-size: 0.83rem;
        }
        .dr-claimed { opacity: 0.55; }
        .dr-left { display: flex; flex-direction: column; gap: 2px; flex: 1; min-width: 0; }
        .dr-date { font-weight: 600; }
        .dr-route { color: var(--secondary-text-color, #aaa); }
        .dr-times { font-family: monospace; font-size: 0.8rem; color: var(--secondary-text-color, #aaa); }
        .dr-right { display: flex; flex-direction: column; align-items: flex-end; gap: 4px; white-space: nowrap; }
        .dr-delay { font-weight: 700; font-size: 0.88rem; }
        .dr-claim-label {
          display: flex;
          align-items: center;
          gap: 5px;
          cursor: pointer;
          font-size: 0.78rem;
          color: var(--secondary-text-color, #aaa);
        }
        .dr-claim-cb { cursor: pointer; accent-color: var(--success-color, #4caf50); }
        .dr-claim-btn { padding: 4px 10px; font-size: 0.78rem; }
        .claim-card {
          margin: 2px 0 6px 0;
          border: 1px solid var(--primary-color, #03a9f4);
          border-radius: 8px;
          overflow: hidden;
          font-size: 0.83rem;
        }
        .claim-card-head {
          display: flex;
          justify-content: space-between;
          align-items: center;
          padding: 7px 10px;
          background: rgba(3,169,244,0.1);
          font-weight: 600;
          font-size: 0.8rem;
          color: var(--primary-color, #03a9f4);
        }
        .cc-portal-btn { padding: 4px 10px; font-size: 0.78rem; text-decoration: none; }
        .cc-fields { display: flex; flex-direction: column; }
        .cc-row {
          display: flex;
          align-items: center;
          gap: 8px;
          padding: 5px 10px;
          border-top: 1px solid var(--divider-color, rgba(255,255,255,0.08));
        }
        .cc-label { width: 130px; flex-shrink: 0; color: var(--secondary-text-color, #aaa); }
        .cc-value { flex: 1; font-family: monospace; }
        .cc-copy {
          flex-shrink: 0;
          padding: 2px 8px;
          font-size: 0.75rem;
          border: 1px solid var(--divider-color, rgba(255,255,255,0.2));
          border-radius: 5px;
          background: transparent;
          color: var(--secondary-text-color, #aaa);
          cursor: pointer;
        }
        .cc-copied { color: var(--success-color, #4caf50); border-color: var(--success-color, #4caf50); }
        /* Learning */
        .learn-card { margin-bottom: 12px; }
        .learn-row { padding: 6px 0; border-bottom: 1px solid var(--divider-color, #333); font-size: 0.9rem; }
        .learn-row:last-child { border-bottom: 0; }
        .learn-hist { font-size: 0.78rem; color: var(--secondary-text-color, #aaa); }
        .learn-day { margin-bottom: 10px; }
        .learn-date { font-weight: 600; margin-bottom: 4px; }

        /* Live Trains */
        .lt-card { position: relative; }
        .lt-heading { margin: 0 0 12px; font-size: 1rem; font-weight: 600; }
        .lt-form { display: flex; gap: 10px; align-items: flex-end; flex-wrap: wrap; }
        .lt-field-wrap { display: flex; gap: 10px; flex: 1; flex-wrap: wrap; }
        .lt-field { display: flex; flex-direction: column; gap: 4px; flex: 1; min-width: 160px; position: relative; }
        .lt-label { font-size: 0.78rem; color: var(--secondary-text-color, #aaa); }
        .lt-optional { font-weight: 400; opacity: 0.7; }
        .lt-input {
          background: var(--secondary-background-color, rgba(255,255,255,0.06));
          color: var(--primary-text-color, #eee);
          border: 1px solid var(--divider-color, rgba(255,255,255,0.16));
          border-radius: 8px;
          padding: 8px 10px;
          font-size: 0.92rem;
          width: 100%;
          box-sizing: border-box;
        }
        .lt-search-btn { align-self: flex-end; white-space: nowrap; }
        .lt-suggest {
          display: none;
          position: absolute;
          top: 100%;
          left: 0; right: 0;
          z-index: 20;
          background: var(--card-background-color, #1c1c1c);
          border: 1px solid var(--divider-color, rgba(255,255,255,0.18));
          border-radius: 8px;
          margin-top: 2px;
          padding: 4px 0;
          box-shadow: 0 6px 18px rgba(0,0,0,0.4);
        }
        .lt-field:focus-within .lt-suggest:not(:empty) { display: block; }
        .lt-suggest-item {
          display: flex;
          justify-content: space-between;
          gap: 8px;
          width: 100%;
          padding: 9px 12px;
          border: none;
          background: none;
          color: inherit;
          font: inherit;
          font-size: 0.88rem;
          text-align: left;
          cursor: pointer;
        }
        .lt-suggest-item:hover,
        .lt-suggest-item:focus-visible { background: var(--secondary-background-color, rgba(255,255,255,0.08)); }
        .lt-crs { font-family: monospace; font-size: 0.78rem; color: var(--secondary-text-color, #aaa); }
        .lt-error, .lt-results { margin-top: 14px; }
        .lt-results-title { font-size: 0.82rem; color: var(--secondary-text-color, #aaa); margin-bottom: 8px; font-weight: 600; }
        .lt-row {
          display: flex;
          flex-direction: column;
          gap: 3px;
          padding: 8px 0;
          border-top: 1px solid var(--divider-color, rgba(255,255,255,0.08));
        }
        .lt-row.lt-cancelled { opacity: 0.55; }
        .lt-row-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
        .lt-time { font-weight: 700; font-size: 1rem; min-width: 42px; font-family: monospace; }
        .lt-dest { flex: 1; font-weight: 500; }
        .lt-status { font-size: 0.8rem; }
        .lt-platform { font-size: 0.78rem; background: rgba(255,255,255,0.08); border-radius: 4px; padding: 2px 6px; }
        .lt-coaches { font-size: 0.78rem; color: var(--secondary-text-color, #aaa); }
        .lt-cps { font-size: 0.75rem; color: var(--secondary-text-color, #aaa); line-height: 1.4; }
        .lt-reason { font-size: 0.75rem; color: var(--warning-color, #ff9800); margin-top: 2px; }
        .commuter-bar {
          display: flex;
          gap: 8px;
          flex-wrap: wrap;
        }
        .commuter-pill {
          display: inline-flex;
          align-items: center;
          gap: 6px;
          border: 1px solid var(--divider-color, rgba(255,255,255,0.14));
          background: var(--card-background-color, #1c1c1c);
          color: var(--primary-text-color, #eee);
          padding: 8px 14px;
          border-radius: 999px;
          font-size: 0.9rem;
          font-weight: 500;
          cursor: pointer;
        }
        .commuter-pill.active {
          border-color: var(--primary-color, #03a9f4);
          background: rgba(3, 169, 244, 0.18);
        }
        .pill-route {
          font-size: 0.78rem;
          color: var(--secondary-text-color, #aaa);
        }
        .live-dot {
          width: 8px;
          height: 8px;
          border-radius: 50%;
          background: var(--success-color, #4caf50);
        }
        .topbar-right {
          display: flex;
          align-items: center;
          gap: 8px;
        }
        .icon-btn {
          display: inline-flex;
          align-items: center;
          justify-content: center;
          width: 36px;
          height: 36px;
          border: none;
          border-radius: 8px;
          background: rgba(255,255,255,0.18);
          color: inherit;
          cursor: pointer;
          font-size: 1rem;
        }
        .icon-btn svg { width: 20px; height: 20px; fill: currentColor; }
        .modal-backdrop {
          position: fixed;
          inset: 0;
          background: rgba(0, 0, 0, 0.65);
          z-index: 50;
          display: flex;
          align-items: center;
          justify-content: center;
          padding: 16px;
        }
        .modal-card {
          background: var(--card-background-color, #1c1c1c);
          border: 1px solid var(--divider-color, rgba(255,255,255,0.15));
          border-radius: 14px;
          width: 100%;
          max-width: 680px;
          max-height: 88vh;
          overflow-y: auto;
          padding: 18px 20px;
        }
        .modal-header {
          display: flex;
          justify-content: space-between;
          align-items: flex-start;
          margin-bottom: 12px;
        }
        .modal-header .icon-btn {
          background: var(--secondary-background-color, rgba(255,255,255,0.08));
        }
        .form-grid {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
          gap: 12px;
        }
        .field {
          display: flex;
          flex-direction: column;
          gap: 5px;
          font-size: 0.82rem;
          color: var(--secondary-text-color, #aaa);
        }
        .field input,
        .field select {
          background: var(--secondary-background-color, rgba(255,255,255,0.06));
          color: var(--primary-text-color, #eee);
          border: 1px solid var(--divider-color, rgba(255,255,255,0.16));
          border-radius: 8px;
          padding: 8px 10px;
          font-size: 0.92rem;
        }
        .field select option {
          background: var(--card-background-color, #1c1c1c);
          color: var(--primary-text-color, #eee);
        }
        .inline-pair {
          display: flex;
          align-items: center;
          gap: 8px;
        }
        .inline-pair input { flex: 1; min-width: 0; }
        .modal-footer {
          display: flex;
          justify-content: flex-end;
          gap: 10px;
          margin-top: 18px;
          padding-top: 12px;
          border-top: 1px solid var(--divider-color, rgba(255,255,255,0.1));
        }
      </style>

      <header class="topbar">
        <div class="topbar-left">
          ${this._narrow ? `<ha-menu-button></ha-menu-button>` : ""}
          <h1>Train Tracker${
            cfg.commuter_name ? ` — ${this._escape(cfg.commuter_name)}` : ""
          }</h1>
        </div>
        <div class="topbar-right">
          <button class="btn btn-ghost" data-action="refresh" ${this._refreshing ? "disabled" : ""}>
            ${this._refreshing ? "Refreshing…" : "Refresh"}
          </button>
          <button
            class="icon-btn"
            data-open-settings="1"
            title="Settings for ${this._escape(cfg.commuter_name || "selected commuter")}"
            aria-label="Commuter Profile Settings"
          >
            <svg viewBox="0 0 24 24"><path d="M19.14,12.94c0.04-0.3,0.06-0.61,0.06-0.94c0-0.32-0.02-0.64-0.07-0.94l2.03-1.58c0.18-0.14,0.23-0.41,0.12-0.61 l-1.92-3.32c-0.12-0.22-0.37-0.29-0.59-0.22l-2.39,0.96c-0.5-0.38-1.03-0.7-1.62-0.94L14.4,2.81c-0.04-0.24-0.24-0.41-0.48-0.41 h-3.84c-0.24,0-0.43,0.17-0.47,0.41L9.25,5.35C8.66,5.59,8.12,5.92,7.63,6.29L5.24,5.33c-0.22-0.08-0.47,0-0.59,0.22L2.74,8.87 C2.62,9.08,2.66,9.34,2.86,9.48l2.03,1.58C4.84,11.36,4.8,11.69,4.8,12s0.02,0.64,0.07,0.94l-2.03,1.58 c-0.18,0.14-0.23,0.41-0.12,0.61l1.92,3.32c0.12,0.22,0.37,0.29,0.59,0.22l2.39-0.96c0.5,0.38,1.03,0.7,1.62,0.94l0.36,2.54 c0.05,0.24,0.24,0.41,0.48,0.41h3.84c0.24,0,0.44-0.17,0.47-0.41l0.36-2.54c0.59-0.24,1.13-0.56,1.62-0.94l2.39,0.96 c0.22,0.08,0.47,0,0.59-0.22l1.92-3.32c0.12-0.22,0.07-0.47-0.12-0.61L19.14,12.94z M12,15.6c-1.98,0-3.6-1.62-3.6-3.6 s1.62-3.6,3.6-3.6s3.6,1.62,3.6,3.6S13.98,15.6,12,15.6z"/></svg>
          </button>
        </div>
      </header>

      <main class="container">
        ${this._renderCommuterSwitcher()}
        ${this._error ? `<div class="alert-banner alert-danger">${this._escape(this._error)}</div>` : ""}

        ${this._learningMode ? "" : this._renderActiveJourney(journey)}

        <div class="tabs" ${this._liveMode || this._learningMode ? "hidden" : ""}>
          <button
            class="tab-btn ${this._direction === "outbound" ? "active" : ""}"
            data-direction="outbound"
          >
            Outbound (${this._escape(homeCrs)} → ${this._escape(workCrs)})
          </button>
          <button
            class="tab-btn ${this._direction === "homebound" ? "active" : ""}"
            data-direction="homebound"
          >
            Homebound (${this._escape(workCrs)} → ${this._escape(homeCrs)})
          </button>
        </div>

        ${
          this._learningMode
            ? this._renderLearning()
            : this._liveMode
            ? this._renderLiveTrains()
            : this._loading
            ? `<div class="card empty">Loading live rail data…</div>`
            : this._renderOptions(rec, journey)
        }

        ${this._liveMode || this._learningMode ? "" : this._renderLog(journey)}
        <div class="dr-section-host">${(() => { try { return this._renderDelayRepay(); } catch(e) { console.error("[TrainTracker] delay repay render error:", e); return ""; } })()}</div>
      </main>
      ${this._renderSettingsModal()}
    `;

    // Wire up HA mobile menu button if narrow
    const menuBtn = this.shadowRoot.querySelector("ha-menu-button");
    if (menuBtn) {
      menuBtn.hass = this._hass;
      menuBtn.narrow = this._narrow;
    }

    // Wire up commuter switcher
    this.shadowRoot.querySelectorAll("[data-entry-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._selectedEntryId = btn.getAttribute("data-entry-id");
        window.localStorage.setItem("train_tracker_entry_id", this._selectedEntryId);
        this._liveMode = false;
        this._learningMode = false;
        this._fetchState();
      });
    });

    // Wire up Live Trains tab
    const liveBtn = this.shadowRoot.querySelector("[data-live-trains]");
    if (liveBtn) {
      liveBtn.addEventListener("click", () => {
        this._liveMode = true;
        this._learningMode = false;
        this._render();
      });
    }

    const learnBtn = this.shadowRoot.querySelector("[data-learning]");
    if (learnBtn) {
      learnBtn.addEventListener("click", () => this._openLearning());
    }

    // Wire up buttons
    this.shadowRoot.querySelectorAll("[data-direction]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._direction = btn.getAttribute("data-direction");
        this._render();
      });
    });

    this.shadowRoot.querySelectorAll("[data-select-option]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const optionId = btn.getAttribute("data-select-option");
        this._callAction("train_tracker/select_option", {
          option_id: optionId,
          direction: this._direction,
        });
      });
    });

    const actionMap = {
      refresh: "train_tracker/refresh",
      cancel: "train_tracker/cancel_journey",
      stop_interchange: "train_tracker/stop_at_interchange",
      send_update: "train_tracker/send_update",
    };
    Object.entries(actionMap).forEach(([key, wsType]) => {
      const el = this.shadowRoot.querySelector(`[data-action="${key}"]`);
      if (el) el.addEventListener("click", () => this._callAction(wsType));
    });

    const openSettingsBtn = this.shadowRoot.querySelector("[data-open-settings]");
    if (openSettingsBtn) {
      openSettingsBtn.addEventListener("click", () => this._openSettings());
    }

    this.shadowRoot.querySelectorAll("[data-close-settings]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._settingsOpen = false;
        this._render();
      });
    });

    const backdrop = this.shadowRoot.querySelector("[data-close-backdrop]");
    if (backdrop) {
      backdrop.addEventListener("click", (ev) => {
        if (ev.target === backdrop) {
          this._settingsOpen = false;
          this._render();
        }
      });
    }

    const settingsForm = this.shadowRoot.querySelector("#profile-settings-form");
    if (settingsForm) {
      settingsForm.addEventListener("submit", (ev) => {
        ev.preventDefault();
        this._saveSettings(settingsForm);
      });
    }

    this._wireDelayRepay();
    this._wireLiveTrains();

    const focused = focusedId && this.shadowRoot.getElementById(focusedId);
    if (focused) {
      focused.focus({ preventScroll: true });
      if (selectionStart != null && focused.value === focusedValue) {
        focused.setSelectionRange(selectionStart, selectionEnd);
      }
    }
  }

  _wireLiveTrains() {
    const form = this.shadowRoot.getElementById("lt-form");
    if (!form) return;

    form.addEventListener("submit", (ev) => {
      ev.preventDefault();
      this._searchLiveTrains();
    });

    form.querySelectorAll(".lt-field").forEach((fieldEl) => {
      const input = fieldEl.querySelector("input");
      const list = fieldEl.querySelector(".lt-suggest");
      const { field } = input.dataset;

      input.addEventListener("focus", () => {
        // Typing over a chosen station replaces it.
        if (this._liveTyping !== field) input.select();
      });
      input.addEventListener("input", () => {
        this._liveText[field] = input.value;
        this._liveTyping = field;
        list.innerHTML = this._liveSuggestions(field);
      });

      // The list only shows while the input has focus, so don't let a click take focus away.
      list.addEventListener("mousedown", (ev) => ev.preventDefault());
      list.addEventListener("click", (ev) => {
        const item = ev.target.closest("[data-name]");
        if (!item) return;
        this._liveText[field] = item.dataset.name;
        this._liveTyping = null;
        if (this._liveText.from.trim()) {
          this._searchLiveTrains();
        } else {
          this._render();
        }
      });
    });
  }

  _updateDelayRepaySection() {
    const section = this.shadowRoot?.querySelector(".dr-section-host");
    if (!section) return;
    try {
      section.innerHTML = this._renderDelayRepay();
      this._wireDelayRepay();
    } catch (e) {
      console.error("[TrainTracker] delay repay render error:", e);
    }
  }

  _wireDelayRepay() {
    const root = this.shadowRoot?.querySelector(".dr-section-host") || this.shadowRoot;
    if (!root) return;

    root.querySelectorAll(".dr-claim-cb").forEach((cb) => {
      cb.addEventListener("change", () => {
        const delayId = cb.getAttribute("data-delay-id");
        const claimed = cb.getAttribute("data-claimed") === "1";
        this._toggleDelayRepayClaimed(delayId, claimed);
      });
    });

    root.querySelectorAll(".dr-claim-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = parseInt(btn.getAttribute("data-claim-entry-idx"), 10);
        const entry = (this._delayRepayEntries || [])[idx];
        if (entry) this._toggleClaimExpand(entry.id);
      });
    });

    root.querySelectorAll(".cc-copy").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id  = btn.getAttribute("data-copy-id");
        const key = btn.getAttribute("data-copy-key");
        const val = btn.getAttribute("data-copy-val");
        this._copyField(`${id}:${key}`, val);
      });
    });
  }
}

// Home Assistant asks for the tag with the version in it (see __init__.py). The plain tag is for
// installs updating from 0.5.14 or older, which keep asking for it until they restart.
const version = new URL(import.meta.url).searchParams.get("v") ?? "0";
for (const tag of ["train-tracker-panel", `train-tracker-panel-${version.replaceAll(".", "-")}`]) {
  // A class can only be registered under one tag, hence the subclass.
  if (!customElements.get(tag)) customElements.define(tag, class extends TrainTrackerPanel {});
}
