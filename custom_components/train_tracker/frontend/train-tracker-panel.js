/**
 * Train Tracker — Home Assistant Sidebar Panel
 * Native Web Component (no build step required), styled with HA theme tokens.
 */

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
    this._pollTimer = null;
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
    this._pollTimer = setInterval(() => this._fetchState(true), 30000);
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
      if (this._state?.selected_entry_id) {
        this._selectedEntryId = this._state.selected_entry_id;
      }
      this._error = null;
    } catch (err) {
      this._error = err?.message || "Unable to load Train Tracker state.";
    } finally {
      this._loading = false;
      this._render();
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
      if (this._state?.selected_entry_id) {
        this._selectedEntryId = this._state.selected_entry_id;
      }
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
    if (commuters.length <= 1) return "";
    const pills = commuters
      .map((c) => {
        const active = c.entry_id === this._selectedEntryId;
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
    return `<div class="commuter-bar">${pills}</div>`;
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

  _coachPill(coaches) {
    if (!coaches || coaches <= 0) return "";
    const shortMax = this._state?.config?.short_form_coaches ?? 5;
    if (coaches <= shortMax) {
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
            ${this._coachPill(conn.coaches)}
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
              ${this._coachPill(svc?.coaches)}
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

  _render() {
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
      </style>

      <header class="topbar">
        <div class="topbar-left">
          ${this._narrow ? `<ha-menu-button></ha-menu-button>` : ""}
          <h1>Train Tracker${
            cfg.commuter_name ? ` — ${this._escape(cfg.commuter_name)}` : ""
          }</h1>
        </div>
        <button class="btn btn-ghost" data-action="refresh" ${this._refreshing ? "disabled" : ""}>
          ${this._refreshing ? "Refreshing…" : "Refresh"}
        </button>
      </header>

      <main class="container">
        ${this._renderCommuterSwitcher()}
        ${this._error ? `<div class="alert-banner alert-danger">${this._escape(this._error)}</div>` : ""}

        ${this._renderActiveJourney(journey)}

        <div class="tabs">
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
          this._loading
            ? `<div class="card empty">Loading live rail data…</div>`
            : this._renderOptions(rec, journey)
        }

        ${this._renderLog(journey)}
      </main>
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
        this._fetchState();
      });
    });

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
  }
}

if (!customElements.get("train-tracker-panel")) {
  customElements.define("train-tracker-panel", TrainTrackerPanel);
}
