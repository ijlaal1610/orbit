const $ = (id) => document.getElementById(id);
const message = (text, error = false) => { $("message").textContent = text; $("message").className = error ? "message error" : "message"; };
const fmt = (value) => value ? new Date(value).toLocaleString() : "—";
const toIso = (value) => value ? new Date(value).toISOString() : null;
let viewer = null;
let searchTimer = null;
let selectedOrbitalEpoch = null;
let availablePasses = [];
const selectedPassIndexes = new Set();
const satdumpPolling = new Set();
let satdumpProfiles = [];
let missionTimelineRecords = [];
let missionCalendarMonth = new Date(new Date().getFullYear(), new Date().getMonth(), 1);
let selectedMissionDate = null;
let sdrCaptureRecords = [];
let satdumpJobRecords = [];
let satdumpProductRecords = [];

async function api(path, options = {}) {
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || response.statusText);
  return data;
}


async function loadMountTracking() {
  try {
    const data = await api("/api/mount/tracking");
    $("mount-track-button").disabled = false;
    $("mount-track-stop-button").disabled = !data.active;
    if (data.active) {
      $("mount-track-norad").value = data.satellite.norad_id;
      $("mount-track-message").textContent = "Tracking " + data.satellite.name + " · NORAD " + data.satellite.norad_id;
      $("mount-track-details").textContent = "Current look angle: azimuth " + data.pointing.azimuth_deg.toFixed(2) + "°, elevation " + data.pointing.elevation_deg.toFixed(2) + "° · range " + data.pointing.range_km.toFixed(1) + " km · orbital epoch " + data.orbital_epoch + ".";
    } else if (data.reason) {
      $("mount-track-message").textContent = data.reason;
    } else {
      $("mount-track-message").textContent = "No satellite tracking session active.";
    }
  } catch (error) { $("mount-track-message").textContent = error.message; }
}

async function loadMountStatus() {
  try {
    const data = await api("/api/mount/status");
    await loadMountTracking();
    $("mount-azimuth").textContent = data.position.azimuth_deg.toFixed(1) + "°";
    $("mount-elevation").textContent = data.position.elevation_deg.toFixed(1) + "°";
    $("mount-azimuth-target").textContent = "Target " + data.target.azimuth_deg.toFixed(1) + "°";
    $("mount-elevation-target").textContent = "Target " + data.target.elevation_deg.toFixed(1) + "°";
    $("mount-state").textContent = data.state.replaceAll("_"," ").toUpperCase();
    $("mount-eta").textContent = data.state === "moving" ? data.estimated_seconds_remaining.toFixed(1) + " s remaining" : "No movement";
    $("mount-safety-note").textContent = data.notice;
    $("mount-limits").textContent = "Soft limits: azimuth " + data.limits.azimuth_min_deg + "°–" + data.limits.azimuth_max_deg + "° · elevation " + data.limits.elevation_min_deg + "°–" + data.limits.elevation_max_deg + "° · slew rates " + data.rates.azimuth_deg_per_second + "°/s azimuth, " + data.rates.elevation_deg_per_second + "°/s elevation.";
    $("mount-estop-button").disabled = data.emergency_stop;
    $("mount-reset-button").disabled = !data.emergency_stop;
    $("mount-move-button").disabled = data.emergency_stop;
    $("mount-stop-button").disabled = data.state !== "moving";
  } catch (error) { $("mount-message").textContent = "Simulator unavailable: " + error.message; }
}

async function mountAction(path, payload) {
  $("mount-message").textContent = "Sending simulator command…";
  for (const id of ["mount-move-button","mount-stop-button","mount-estop-button","mount-reset-button"]) $(id).disabled = true;
  try {
    const data = await api(path, {method:"POST",headers:payload ? {"Content-Type":"application/json"} : {},body:payload ? JSON.stringify(payload) : undefined});
    $("mount-message").textContent = data.state.replaceAll("_"," ") + (data.emergency_stop ? " · emergency stop latched" : "");
  } catch (error) { $("mount-message").textContent = error.message; }
  await loadMountStatus();
}

function initMountControls() {
  $("mount-move-form").addEventListener("submit", (event) => {
    event.preventDefault();
    mountAction("/api/mount/move", {azimuth_deg:Number($("mount-target-azimuth").value),elevation_deg:Number($("mount-target-elevation").value)});
  });
  $("mount-stop-button").addEventListener("click", () => mountAction("/api/mount/stop"));
  $("mount-estop-button").addEventListener("click", () => mountAction("/api/mount/emergency-stop"));
  $("mount-reset-button").addEventListener("click", () => mountAction("/api/mount/reset"));
  $("mount-track-button").addEventListener("click", async () => {
    const norad_id = $("mount-track-norad").value.trim();
    $("mount-track-message").textContent = "Calculating satellite look angle…";
    $("mount-track-button").disabled = true;
    try {
      const data = await api("/api/mount/track", {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({norad_id})});
      $("mount-track-message").textContent = "Tracking started for " + data.satellite.name + ".";
      await loadMountTracking();
    } catch (error) { $("mount-track-message").textContent = error.message; }
    finally { $("mount-track-button").disabled = false; }
  });
  $("mount-track-stop-button").addEventListener("click", async () => {
    try { await api("/api/mount/tracking/stop", {method:"POST"}); $("mount-track-message").textContent = "Satellite tracking stopped."; }
    catch (error) { $("mount-track-message").textContent = error.message; }
    await loadMountStatus();
  });
  loadMountStatus();
  window.setInterval(loadMountStatus, 1000);
}

async function loadStatus() {
  try {
    const [health, station] = await Promise.all([api("/api/health"), api("/api/station")]);
    $("service-status").textContent = "SYSTEM ONLINE";
    $("station-name").textContent = station.name;
    $("station-coords").textContent = station.configured ? `${station.latitude.toFixed(4)}, ${station.longitude.toFixed(4)} · ${station.elevation_m} m` : "Set coordinates in .env";
    $("sat-count").textContent = health.catalogue_count;
    $("catalogue-updated").textContent = health.catalogue_updated_at ? `Updated ${fmt(health.catalogue_updated_at)}` : "No catalogue loaded";
    if (!health.catalogue_count) message("Service ready. Refresh the satellite catalogue to begin.");
    await loadSatellites();
    if (health.catalogue_count) await loadPositions();
    await loadObservations();
  } catch (error) { $("service-status").textContent = "SERVICE OFFLINE"; message(error.message, true); }
}

async function loadSatellites(query = "") {
  const data = await api(`/api/satellites?limit=500&q=${encodeURIComponent(query)}`);
  const rows = $("satellite-rows"); rows.replaceChildren();
  for (const sat of data.satellites) {
    const tr = document.createElement("tr");
    for (const value of [sat.OBJECT_NAME || "Unknown", sat.NORAD_CAT_ID || "—", sat.EPOCH || "—"]) { const td = document.createElement("td"); td.textContent = value; tr.appendChild(td); }
    rows.appendChild(tr);
  }
  if (!data.satellites.length) rows.innerHTML = '<tr><td colspan="3">No matching satellites.</td></tr>';
  $("sat-count").textContent = data.count;
}

function initGlobe() {
  const host = $("globe");
  if (!window.Cesium) { $("globe-message").textContent = "3D globe library could not be loaded. Check your internet connection."; return; }
  try {
    viewer = new Cesium.Viewer("globe", {animation:false,timeline:false,baseLayerPicker:false,geocoder:false,homeButton:true,sceneModePicker:false,navigationHelpButton:false,fullscreenButton:true,infoBox:true,selectionIndicator:true,terrainProvider:new Cesium.EllipsoidTerrainProvider(),imageryProvider:new Cesium.UrlTemplateImageryProvider({url:"https://tile.openstreetmap.org/{z}/{x}/{y}.png",credit:"© OpenStreetMap contributors"})});
    viewer.scene.globe.enableLighting = true; viewer.camera.flyHome(0); $("globe-message").remove();
  } catch (error) { host.textContent = `Unable to initialise globe: ${error.message}`; }
}

async function loadPositions() {
  const button = $("positions-button"); button.disabled = true;
  try {
    const data = await api("/api/positions?limit=150");
    if (viewer) {
      viewer.entities.removeAll();
      for (const sat of data.positions) viewer.entities.add({name:`${sat.name} · NORAD ${sat.norad_id}`,position:Cesium.Cartesian3.fromDegrees(sat.longitude,sat.latitude,sat.altitude_km*1000),point:{pixelSize:7,color:Cesium.Color.fromCssColorString("#62d9e8"),outlineColor:Cesium.Color.WHITE,outlineWidth:1},label:{text:sat.name,font:"11px sans-serif",fillColor:Cesium.Color.WHITE,outlineColor:Cesium.Color.BLACK,outlineWidth:2,style:Cesium.LabelStyle.FILL_AND_OUTLINE,pixelOffset:new Cesium.Cartesian2(0,-13),show:false}});
    }
  } catch (error) { message(error.message, true); } finally { button.disabled = false; }
}

function renderPasses(passes) {
  availablePasses = passes.slice(0, 50);
  selectedPassIndexes.clear();
  const body = $("pass-rows"); body.replaceChildren();
  for (const [index, item] of availablePasses.entries()) {
    const tr = document.createElement("tr");
    for (const value of [item.name, fmt(item.rise), fmt(item.culmination), fmt(item.set)]) {
      const td = document.createElement("td"); td.textContent = value; tr.appendChild(td);
    }
    const action = document.createElement("td");
    const selectLabel = document.createElement("label"); selectLabel.className = "pass-select-label";
    const checkbox = document.createElement("input"); checkbox.type = "checkbox"; checkbox.className = "pass-select"; checkbox.value = String(index);
    checkbox.addEventListener("change", () => {
      if (checkbox.checked) selectedPassIndexes.add(index); else selectedPassIndexes.delete(index);
      updatePassSelection();
    });
    selectLabel.append(checkbox, document.createTextNode(" Select"));
    const button = document.createElement("button"); button.className = "tiny-button"; button.textContent = "＋ Plan";
    button.addEventListener("click", () => fillObservation(item));
    action.append(selectLabel, button); tr.appendChild(action); body.appendChild(tr);
  }
  if (!availablePasses.length) {
    const row = document.createElement("tr"); const cell = document.createElement("td");
    cell.colSpan = 5; cell.textContent = "No qualifying passes found in this window."; row.appendChild(cell); body.appendChild(row);
  }
  updatePassSelection();
}

function updatePassSelection() {
  const count = selectedPassIndexes.size;
  const button = $("schedule-selected-passes");
  if (button) button.disabled = count === 0;
  const label = $("selected-pass-count");
  if (label) label.textContent = count ? `${count} pass(es) selected for review` : "Select passes to schedule them together.";
}

async function scheduleSelectedPasses() {
  const button = $("schedule-selected-passes");
  const selected = [...selectedPassIndexes].sort((a, b) => a - b).map((index) => availablePasses[index]).filter(Boolean);
  if (!selected.length) return;
  button.disabled = true;
  $("pass-schedule-message").textContent = "Saving selected observation sessions…";
  try {
    const result = await api("/api/observations/from-passes", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({passes: selected})
    });
    const parts = [];
    if (result.created_count) parts.push(`${result.created_count} session(s) scheduled`);
    if (result.duplicate_count) parts.push(`${result.duplicate_count} already existed and were skipped`);
    $("pass-schedule-message").textContent = parts.join("; ") || "No new sessions were created.";
    selectedPassIndexes.clear();
    for (const checkbox of document.querySelectorAll(".pass-select")) checkbox.checked = false;
    updatePassSelection();
    await loadObservations();
  } catch (error) {
    $("pass-schedule-message").textContent = error.message;
  } finally {
    updatePassSelection();
  }
}

function fillObservation(item) {
  $("obs-name").value = item.name || ""; $("obs-norad").value = item.norad_id || "";
  $("obs-start").value = toLocalInput(item.rise); $("obs-end").value = toLocalInput(item.set);
  $("obs-notes").value = `Predicted pass. Peak: ${fmt(item.culmination)}. Minimum elevation: ${item.minimum_elevation_deg}°.`;
  selectedOrbitalEpoch = item.orbital_epoch || null;
  $("observatory").scrollIntoView({behavior:"smooth",block:"start"}); $("obs-message").textContent = "Pass details filled in. Review and schedule the session.";
}

function toLocalInput(value) {
  const date = new Date(value); const offset = date.getTimezoneOffset() * 60000;
  return new Date(date.getTime() - offset).toISOString().slice(0,16);
}

function localDateKey(value) {
  const date = new Date(value);
  return date.getFullYear() + "-" + String(date.getMonth() + 1).padStart(2, "0") + "-" + String(date.getDate()).padStart(2, "0");
}

function renderMissionCalendar() {
  const monthLabel = $("mission-calendar-month");
  const grid = $("mission-calendar-grid");
  if (!monthLabel || !grid) return;
  const year = missionCalendarMonth.getFullYear();
  const month = missionCalendarMonth.getMonth();
  monthLabel.textContent = missionCalendarMonth.toLocaleDateString(undefined, {month:"long",year:"numeric"});
  grid.replaceChildren();
  const firstWeekday = new Date(year, month, 1).getDay();
  const daysInMonth = new Date(year, month + 1, 0).getDate();
  for (let blank = 0; blank < firstWeekday; blank++) {
    const spacer = document.createElement("span"); spacer.className = "calendar-blank"; spacer.setAttribute("aria-hidden","true"); grid.appendChild(spacer);
  }
  const countsByDate = new Map();
  for (const mission of missionTimelineRecords) {
    const key = localDateKey(mission.scheduled_start);
    countsByDate.set(key, (countsByDate.get(key) || 0) + 1);
  }
  const today = localDateKey(new Date().toISOString());
  for (let day = 1; day <= daysInMonth; day++) {
    const key = year + "-" + String(month + 1).padStart(2, "0") + "-" + String(day).padStart(2, "0");
    const count = countsByDate.get(key) || 0;
    const button = document.createElement("button");
    button.type = "button"; button.className = "calendar-day" + (count ? " has-missions" : "") + (key === selectedMissionDate ? " selected" : "") + (key === today ? " today" : "");
    button.setAttribute("aria-label", key + (count ? ", " + count + " mission(s)" : ", no missions"));
    const number = document.createElement("span"); number.textContent = day;
    button.appendChild(number);
    if (count) { const badge = document.createElement("small"); badge.textContent = count + (count === 1 ? " mission" : " missions"); button.appendChild(badge); }
    button.addEventListener("click", () => {
      selectedMissionDate = selectedMissionDate === key ? null : key;
      renderMissionCalendar();
      renderMissionTimeline();
    });
    grid.appendChild(button);
  }
  $("mission-calendar-selection").textContent = selectedMissionDate ? "Showing missions scheduled on " + selectedMissionDate + ". Select the date again or choose All dates." : "Select a date to filter the mission timeline.";
  $("mission-calendar-clear").disabled = !selectedMissionDate;
}

function renderMissionTimeline() {
  const timeline = $("mission-timeline");
  timeline.replaceChildren();
  const records = selectedMissionDate
    ? missionTimelineRecords.filter((mission) => localDateKey(mission.scheduled_start) === selectedMissionDate)
    : missionTimelineRecords;
  $("mission-timeline-caption").textContent = selectedMissionDate ? records.length + " mission(s) on selected date" : records.length + " recent and upcoming session(s)";
  if (!records.length) {
    const empty = document.createElement("p"); empty.className = "muted";
    empty.textContent = selectedMissionDate ? "No missions are scheduled on this date." : "Your mission timeline will appear here after the first observation is scheduled.";
    timeline.appendChild(empty);
    return;
  }
  const stateLabels = {upcoming:"Upcoming",in_window:"Scheduled window",observing:"Active",completed:"Completed",missed:"Missed",skipped:"Skipped"};
  for (const mission of records) {
    const item = document.createElement("article"); item.className = "timeline-item timeline-" + mission.mission_state;
    const marker = document.createElement("span"); marker.className = "timeline-marker"; marker.setAttribute("aria-hidden","true");
    const body = document.createElement("div"); body.className = "timeline-body";
    const heading = document.createElement("div"); heading.className = "timeline-heading";
    const name = document.createElement("strong"); name.textContent = mission.satellite_name + (mission.satellite_norad_id ? " · " + mission.satellite_norad_id : "");
    const state = document.createElement("span"); state.className = "state state-" + mission.mission_state; state.textContent = stateLabels[mission.mission_state] || mission.mission_state;
    heading.append(name,state);
    const date = document.createElement("p"); date.className = "muted"; date.textContent = fmt(mission.scheduled_start) + " — " + fmt(mission.scheduled_end);
    const detail = document.createElement("small"); detail.className = "provenance";
    detail.textContent = mission.asset_count + " linked asset(s) · " + (mission.observed_start ? "Observed from " + fmt(mission.observed_start) : "No actual start recorded");
    const open = document.createElement("button"); open.className = "tiny-button secondary"; open.textContent = "View details";
    open.addEventListener("click", () => $("mission-card-" + mission.id)?.scrollIntoView({behavior:"smooth",block:"center"}));
    body.append(heading,date,detail,open); item.append(marker,body); timeline.appendChild(item);
  }
}

function renderMissionIntelligence(data) {
  const counts = data.counts || {};
  const metrics = $("mission-metrics");
  metrics.replaceChildren();
  for (const [label, value] of [
    ["TOTAL MISSIONS", counts.total || 0], ["UPCOMING", counts.upcoming || 0],
    ["ACTIVE", counts.active || 0], ["COMPLETED", counts.completed || 0],
    ["MISSED", counts.missed || 0]
  ]) {
    const card = document.createElement("article");
    const caption = document.createElement("span"); caption.textContent = label;
    const number = document.createElement("strong"); number.textContent = value.toLocaleString();
    card.append(caption, number); metrics.appendChild(card);
  }

  const nextHost = $("mission-next");
  nextHost.replaceChildren();
  const nextTitle = document.createElement("strong"); nextTitle.textContent = "Next scheduled mission";
  nextHost.appendChild(nextTitle);
  if (data.next_observation) {
    const next = data.next_observation;
    const name = document.createElement("p"); name.className = "mission-next-name";
    name.textContent = next.satellite_name + (next.satellite_norad_id ? " · NORAD " + next.satellite_norad_id : "");
    const time = document.createElement("p"); time.className = "muted";
    time.textContent = fmt(next.scheduled_start) + " — " + fmt(next.scheduled_end);
    const open = document.createElement("button"); open.className = "tiny-button"; open.textContent = "Open mission details";
    open.addEventListener("click", () => $("mission-card-" + next.id)?.scrollIntoView({behavior:"smooth",block:"center"}));
    nextHost.append(name, time, open);
  } else {
    const empty = document.createElement("p"); empty.className = "muted";
    empty.textContent = "No future planned mission. Schedule a pass or create a session above.";
    nextHost.appendChild(empty);
  }

  missionTimelineRecords = data.timeline || [];
  renderMissionCalendar();
  renderMissionTimeline();
}

async function loadObservations() {
  const status = $("status-filter").value;
  const [data, assetData, intelligence] = await Promise.all([api(`/api/observations?limit=200${status ? `&status=${encodeURIComponent(status)}` : ""}`), api("/api/observation-assets"), api("/api/observations/intelligence?limit=500")]);
  renderMissionIntelligence(intelligence);
  const linkedAssets = assetData.assets || [];
  $("observation-count").textContent = data.count;
  const host = $("observation-list"); host.replaceChildren();
  if (!data.observations.length) { const p = document.createElement("p"); p.className = "muted"; p.textContent = "No sessions match this filter. Schedule an observation above."; host.appendChild(p); return; }
  for (const item of data.observations) {
    const card = document.createElement("article"); card.className = "observation-card"; card.id = "mission-card-" + item.id;
    const heading = document.createElement("div"); heading.className = "observation-title";
    const title = document.createElement("strong"); title.textContent = item.satellite_name + (item.satellite_norad_id ? ` · NORAD ${item.satellite_norad_id}` : "");
    const badge = document.createElement("span"); badge.className = `state state-${item.status}`; badge.textContent = item.status;
    heading.append(title,badge); card.appendChild(heading);
    const time = document.createElement("p"); time.className = "muted"; time.textContent = `Scheduled: ${fmt(item.scheduled_start)} — ${fmt(item.scheduled_end)}`; card.appendChild(time);
    if (item.observed_start || item.observed_end) { const actual = document.createElement("p"); actual.className = "muted"; actual.textContent = `Actual: ${fmt(item.observed_start)} — ${fmt(item.observed_end)}`; card.appendChild(actual); }
    const notes = document.createElement("p"); notes.className = "observation-notes"; notes.textContent = item.notes || "No notes recorded."; card.appendChild(notes);
    const provenance = document.createElement("small"); provenance.className = "provenance"; provenance.textContent = `Source: ${item.data_source} · Orbital epoch: ${item.orbital_epoch || "not recorded"}`; card.appendChild(provenance);
    const controls = document.createElement("div"); controls.className = "observation-controls";
    const statusSelect = document.createElement("select");
    for (const state of ["planned","observing","completed","skipped"]) { const option = document.createElement("option"); option.value = state; option.textContent = state[0].toUpperCase()+state.slice(1); option.selected = item.status === state; statusSelect.appendChild(option); }
    statusSelect.addEventListener("change", () => { const patch = {status:statusSelect.value}; if (statusSelect.value === "observing" && !item.observed_start) patch.observed_start = new Date().toISOString(); if (statusSelect.value === "completed" && !item.observed_end) patch.observed_end = new Date().toISOString(); updateObservation(item.id,patch); });
    const edit = document.createElement("button"); edit.className = "tiny-button secondary"; edit.textContent = "Edit notes"; edit.addEventListener("click", async () => { const next = window.prompt("Update observation notes", item.notes || ""); if (next !== null) await updateObservation(item.id,{notes:next}); });
    controls.append(statusSelect,edit); card.appendChild(controls);

    const assetPanel = document.createElement("div"); assetPanel.className = "observation-assets";
    const assetHeading = document.createElement("strong"); assetHeading.textContent = "Linked recordings and products"; assetPanel.appendChild(assetHeading);
    const attached = linkedAssets.filter((asset) => asset.observation_id === item.id);
    if (attached.length) {
      for (const asset of attached) {
        const row = document.createElement("div"); row.className = "asset-link-row";
        const label = document.createElement("a");
        label.textContent = asset.asset_type === "product" ? ("Product · " + asset.asset_id + " · " + asset.relative_path) : ((asset.asset_type === "capture" ? "Capture" : "SatDump job") + " · " + asset.asset_id);
        if (asset.asset_type === "product") label.href = "/api/satdump/jobs/" + encodeURIComponent(asset.asset_id) + "/products/" + asset.relative_path.split("/").map(encodeURIComponent).join("/");
        else if (asset.asset_type === "capture") label.href = "/api/sdr/captures/" + encodeURIComponent(asset.asset_id) + "/download";
        if (asset.asset_type !== "satdump_job") { label.target = "_blank"; label.rel = "noopener noreferrer"; }
        row.appendChild(label);
        const remove = document.createElement("button"); remove.className = "tiny-button secondary"; remove.textContent = "Remove";
        remove.addEventListener("click", async () => { try { await api("/api/observations/" + item.id + "/assets/" + asset.id, {method:"DELETE"}); await loadObservations(); } catch (error) { $("obs-message").textContent = error.message; } });
        row.appendChild(remove); assetPanel.appendChild(row);
      }
    } else {
      const empty = document.createElement("small"); empty.className = "muted"; empty.textContent = "No recordings or decoder products linked."; assetPanel.appendChild(empty);
    }
    const attachRow = document.createElement("div"); attachRow.className = "asset-attach-row";
    const assetSelect = document.createElement("select"); assetSelect.setAttribute("aria-label", "Choose a capture or SatDump product to attach");
    const emptyOption = document.createElement("option"); emptyOption.value = ""; emptyOption.textContent = "Attach a recording or product…"; assetSelect.appendChild(emptyOption);
    for (const capture of sdrCaptureRecords.filter((record) => ["completed","stopped"].includes(record.status))) {
      const option = document.createElement("option"); option.value = JSON.stringify({asset_type:"capture",asset_id:capture.id});
      option.textContent = "Capture · " + capture.id + " · " + (capture.frequency_hz / 1e6).toFixed(3) + " MHz" + (capture.backend === "simulated" ? " · SIMULATED" : ""); assetSelect.appendChild(option);
    }
    for (const job of satdumpJobRecords.filter((record) => ["completed","failed"].includes(record.status))) {
      const option = document.createElement("option"); option.value = JSON.stringify({asset_type:"satdump_job",asset_id:job.id});
      option.textContent = "SatDump job · " + job.id + " · " + (job.profile_name || job.pipeline_id); assetSelect.appendChild(option);
    }
    for (const product of satdumpProductRecords) {
      const option = document.createElement("option"); option.value = JSON.stringify({asset_type:"product",asset_id:product.job_id,relative_path:product.relative_path});
      option.textContent = "Product · " + product.job_id + " · " + product.relative_path; assetSelect.appendChild(option);
    }
    const attach = document.createElement("button"); attach.className = "tiny-button"; attach.textContent = "Attach"; attach.disabled = assetSelect.options.length === 1;
    attach.addEventListener("click", async () => { if (!assetSelect.value) return; try { await api("/api/observations/" + item.id + "/assets", {method:"POST",headers:{"Content-Type":"application/json"},body:assetSelect.value}); await loadObservations(); } catch (error) { $("obs-message").textContent = error.message; } });
    attachRow.append(assetSelect,attach); assetPanel.appendChild(attachRow);
    card.appendChild(assetPanel);
    host.appendChild(card);
  }
}

async function updateObservation(id, payload) {
  try { await api(`/api/observations/${id}`,{method:"PATCH",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)}); await loadObservations(); }
  catch (error) { $("obs-message").textContent = error.message; }
}

$("refresh-button").addEventListener("click", async () => {
  const button = $("refresh-button"); button.disabled = true; message("Downloading catalogue from CelesTrak…");
  try { const data = await api("/api/catalogue/refresh",{method:"POST"}); $("catalogue-updated").textContent = `Updated ${fmt(data.updated_at)}`; $("satellite-search").value = ""; await loadSatellites(); await loadPositions(); message(`Catalogue refreshed: ${data.count} records received.`); }
  catch (error) { message(error.message,true); } finally { button.disabled = false; }
});
$("satellite-search").addEventListener("input",(event) => { clearTimeout(searchTimer); searchTimer = setTimeout(() => loadSatellites(event.target.value.trim()).catch((error) => message(error.message,true)),250); });
$("positions-button").addEventListener("click",loadPositions);
$("schedule-selected-passes").addEventListener("click", scheduleSelectedPasses);
$("passes-button").addEventListener("click",async () => {
  const body = $("pass-rows"); body.innerHTML = '<tr><td colspan="5">Calculating…</td></tr>';
  try { const data = await api("/api/passes?hours=24&minimum_elevation=10"); renderPasses(data.passes); }
  catch (error) { body.innerHTML = ""; const tr = document.createElement("tr"); const td = document.createElement("td"); td.colSpan=5; td.textContent=error.message; tr.appendChild(td); body.appendChild(tr); }
});
$("observation-form").addEventListener("submit",async (event) => {
  event.preventDefault(); const button = $("schedule-button"); button.disabled = true;
  try {
    await api("/api/observations",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({satellite_name:$("obs-name").value,satellite_norad_id:$("obs-norad").value,scheduled_start:toIso($("obs-start").value),scheduled_end:toIso($("obs-end").value),notes:$("obs-notes").value,data_source:"CelesTrak GP/OMM",orbital_epoch:selectedOrbitalEpoch})});
    $("observation-form").reset(); selectedOrbitalEpoch=null; $("obs-message").textContent="Observation session saved to the local database."; await loadObservations();
  } catch (error) { $("obs-message").textContent=error.message; } finally { button.disabled=false; }
});
$("status-filter").addEventListener("change",() => loadObservations().catch((error) => { $("obs-message").textContent=error.message; }));
$("mission-calendar-prev").addEventListener("click", () => { missionCalendarMonth = new Date(missionCalendarMonth.getFullYear(), missionCalendarMonth.getMonth() - 1, 1); selectedMissionDate = null; renderMissionCalendar(); renderMissionTimeline(); });
$("mission-calendar-next").addEventListener("click", () => { missionCalendarMonth = new Date(missionCalendarMonth.getFullYear(), missionCalendarMonth.getMonth() + 1, 1); selectedMissionDate = null; renderMissionCalendar(); renderMissionTimeline(); });
$("mission-calendar-clear").addEventListener("click", () => { selectedMissionDate = null; renderMissionCalendar(); renderMissionTimeline(); });
initGlobe(); loadStatus();


async function scanSdrDevices() {
  const button = $("sdr-scan-button"); button.disabled = true;
  try {
    const data = await api("/api/sdr/devices");
    $("sdr-device-count").textContent = `${data.count} device(s) detected`;
    const tools = $("sdr-tools"); tools.replaceChildren();
    const summary = document.createElement("p");
    summary.textContent = `RTL-SDR CLI: ${data.tools.rtl_sdr ? "available" : "not installed"} · rtl_test: ${data.tools.rtl_test ? "available" : "not installed"} · SatDump: ${data.tools.satdump ? "available" : "not installed"}`;
    tools.appendChild(summary);
    for (const device of data.devices) { const line = document.createElement("p"); line.textContent = `${device.label} · ${device.driver} · ${device.backend}`; tools.appendChild(line); }
    for (const warning of data.warnings) { const line = document.createElement("small"); line.textContent = warning; tools.appendChild(line); }
    if (!data.devices.length) { const line = document.createElement("p"); line.textContent = "No supported SDR device detected. You can still use the simulator."; tools.appendChild(line); }
  } catch (error) { $("sdr-message").textContent = error.message; }
  finally { button.disabled = false; }
}

async function loadSdrCaptures() {
  const data = await api("/api/sdr/captures");
  sdrCaptureRecords = data.captures || [];
  const host = $("sdr-captures"); host.replaceChildren();
  const eligible = data.captures.filter((capture) => capture.backend === "rtl_sdr" && ["completed","stopped"].includes(capture.status));
  const captureSelect = $("satdump-capture");
  if (captureSelect) {
    captureSelect.replaceChildren();
    const placeholder = document.createElement("option"); placeholder.value = ""; placeholder.textContent = eligible.length ? "Choose a real RTL-SDR recording" : "No eligible real recordings"; captureSelect.appendChild(placeholder);
    for (const capture of eligible) { const option = document.createElement("option"); option.value = capture.id; option.textContent = capture.id + " · " + (capture.frequency_hz / 1e6).toFixed(3) + " MHz"; captureSelect.appendChild(option); }
  }
  if (!data.captures.length) { const p = document.createElement("p"); p.className = "muted"; p.textContent = "No captures recorded."; host.appendChild(p); return; }
  for (const capture of data.captures) {
    const card = document.createElement("article"); card.className = "observation-card";
    const title = document.createElement("div"); title.className = "observation-title";
    const name = document.createElement("strong"); name.textContent = `${capture.backend === "simulated" ? "SIMULATED" : "RTL-SDR"} · ${(capture.frequency_hz / 1e6).toFixed(3)} MHz`;
    const state = document.createElement("span"); state.className = `state state-${capture.status === "completed" ? "completed" : "planned"}`; state.textContent = capture.status;
    title.append(name,state); card.appendChild(title);
    const details = document.createElement("p"); details.className = "muted"; details.textContent = `${capture.sample_rate.toLocaleString()} samples/s · ${capture.duration_seconds}s requested · ${(capture.actual_bytes / 1048576).toFixed(2)} MiB written`; card.appendChild(details);
    const description = document.createElement("p"); description.className = "observation-notes"; description.textContent = capture.description || ""; card.appendChild(description);
    if (capture.status === "completed" || capture.status === "stopped") {
      const analyse = document.createElement("button"); analyse.className = "tiny-button secondary"; analyse.textContent = "Analyse signal";
      analyse.addEventListener("click", () => analyseSdrCapture(capture.id)); card.appendChild(analyse);
    }
    if (capture.error) { const error = document.createElement("small"); error.className = "error"; error.textContent = capture.error; card.appendChild(error); }
    if (["completed","stopped"].includes(capture.status)) { const link = document.createElement("a"); link.className = "button-link"; link.href = `/api/sdr/captures/${encodeURIComponent(capture.id)}/download`; link.textContent = "Download raw I/Q"; card.appendChild(link); }
    host.appendChild(card);
  }
  loadObservations().catch((error) => { $("obs-message").textContent = error.message; });
}

async function pollSdrCapture(id) {
  try {
    const data = await api(`/api/sdr/captures/${encodeURIComponent(id)}`);
    $("sdr-message").textContent = `Capture ${data.capture.status} · ${(data.capture.actual_bytes / 1048576).toFixed(2)} MiB recorded.`;
    await loadSdrCaptures();
    if (["queued","capturing"].includes(data.capture.status)) window.setTimeout(() => pollSdrCapture(id), 600);
  } catch (error) { $("sdr-message").textContent = error.message; }
}

$("sdr-scan-button").addEventListener("click", scanSdrDevices);
$("sdr-form").addEventListener("submit", async (event) => {
  event.preventDefault(); const button = $("sdr-start-button"); button.disabled = true;
  const payload = {
    backend: $("sdr-backend").value,
    frequency_hz: Number($("sdr-frequency").value),
    sample_rate: Number($("sdr-rate").value),
    duration_seconds: Number($("sdr-duration").value),
    gain_db: $("sdr-gain").value === "" ? null : Number($("sdr-gain").value)
  };
  try {
    const data = await api("/api/sdr/captures", {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
    $("sdr-message").textContent = "Capture started. Waiting for the receiver…";
    await loadSdrCaptures(); pollSdrCapture(data.capture.id);
  } catch (error) { $("sdr-message").textContent = error.message; }
  finally { button.disabled = false; }
});
scanSdrDevices(); loadSdrCaptures().catch((error) => { $("sdr-message").textContent = error.message; });


function drawSpectrum(data) {
  const canvas = $("sdr-spectrum"); const ctx = canvas.getContext("2d");
  const values = data.spectrum_db; const min = Math.min(...values); const max = Math.max(...values);
  ctx.clearRect(0,0,canvas.width,canvas.height); ctx.fillStyle = "#091321"; ctx.fillRect(0,0,canvas.width,canvas.height);
  ctx.strokeStyle = "#243a52"; ctx.lineWidth = 1;
  for (let i=1;i<4;i++){const y=i*canvas.height/4;ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(canvas.width,y);ctx.stroke();}
  ctx.beginPath(); ctx.strokeStyle = "#62d9e8"; ctx.lineWidth = 2;
  values.forEach((value,index)=>{const x=index/(values.length-1)*canvas.width;const y=canvas.height-12-((value-min)/Math.max(max-min,1))*(canvas.height-28);if(index===0)ctx.moveTo(x,y);else ctx.lineTo(x,y);}); ctx.stroke();
  ctx.fillStyle = "#8ea1ba"; ctx.font = "11px monospace";
  ctx.fillText("-Fs/2",8,canvas.height-5); ctx.fillText("0 Hz offset",canvas.width/2-32,canvas.height-5); ctx.fillText("+Fs/2",canvas.width-52,canvas.height-5);
}

function drawWaterfall(data) {
  const canvas = $("sdr-waterfall"); const ctx = canvas.getContext("2d");
  const rows = data.waterfall_db; const width = canvas.width / 256; const height = canvas.height / Math.max(rows.length,1);
  const flat = rows.flat(); const min = Math.min(...flat); const max = Math.max(...flat);
  ctx.clearRect(0,0,canvas.width,canvas.height); ctx.fillStyle = "#091321"; ctx.fillRect(0,0,canvas.width,canvas.height);
  rows.forEach((row,y)=>row.forEach((value,x)=>{const intensity=(value-min)/Math.max(max-min,1);const hue=240-intensity*205;ctx.fillStyle="hsl("+hue+",85%,"+(18+intensity*48)+"%)";ctx.fillRect(x*width,y*height,Math.ceil(width),Math.ceil(height)+1);}));
}

async function analyseSdrCapture(id) {
  $("sdr-message").textContent = "Analysing recorded I/Q samples…";
  try {
    const data = await api("/api/sdr/captures/"+encodeURIComponent(id)+"/spectrum");
    drawSpectrum(data); drawWaterfall(data);
    $("sdr-analysis-note").textContent = data.note+" Centre: "+(data.centre_frequency_hz/1e6).toFixed(3)+" MHz · Sample rate: "+data.sample_rate.toLocaleString()+" S/s · FFT frames: "+data.frames+".";
    $("sdr-message").textContent = "Signal analysis complete.";
    $("sdr-spectrum").scrollIntoView({behavior:"smooth",block:"center"});
  } catch(error) { $("sdr-message").textContent = error.message; }
}



async function loadSatdumpProfiles() {
  const data = await api("/api/satdump/profiles");
  satdumpProfiles = data.profiles;
  const select = $("satdump-profile"); select.replaceChildren();
  const placeholder = document.createElement("option"); placeholder.value = ""; placeholder.textContent = "Choose a decoder profile"; select.appendChild(placeholder);
  for (const profile of satdumpProfiles) {
    const option = document.createElement("option"); option.value = profile.id; option.textContent = profile.name + " · " + profile.pipeline_id; select.appendChild(option);
  }
  renderSatdumpProfileDetails();
}

function renderSatdumpProfileDetails() {
  const host = $("satdump-profile-details"); host.replaceChildren();
  const parameterHost = $("satdump-parameter-fields"); parameterHost.replaceChildren();
  const profile = satdumpProfiles.find((item) => item.id === $("satdump-profile").value);
  if (!profile) { host.textContent = "Choose a profile to see its signal and recording requirements."; return; }
  for (const value of [
    "Satellite family: " + profile.satellite_family,
    "Signal: " + profile.signal_type,
    "Band: " + profile.band,
    "Frequency guidance: " + profile.frequency_guidance,
    "Sample-rate guidance: " + profile.sample_rate_guidance,
    "Input format: " + profile.input_format,
    "Availability: " + profile.availability,
    "Pipeline: " + profile.pipeline_id,
    "Notes: " + profile.notes
  ]) { const line = document.createElement("p"); line.textContent = value; host.appendChild(line); }
  const link = document.createElement("a"); link.href = profile.docs_url; link.target = "_blank"; link.rel = "noopener noreferrer"; link.textContent = "SatDump pipeline documentation"; host.appendChild(link);
  for (const parameter of (profile.parameter_schema || [])) {
    const label = document.createElement("label"); label.textContent = parameter.label;
    let control;
    if (parameter.type === "select") {
      control = document.createElement("select");
      const empty = document.createElement("option"); empty.value = ""; empty.textContent = "Use pipeline default / auto-detect"; control.appendChild(empty);
      for (const choice of parameter.choices || []) { const option = document.createElement("option"); option.value = choice; option.textContent = choice; control.appendChild(option); }
    } else if (parameter.type === "boolean") {
      control = document.createElement("input"); control.type = "checkbox"; control.checked = Boolean(parameter.default);
    } else {
      control = document.createElement("input"); control.type = "number"; control.step = "1";
      if (parameter.min !== undefined) control.min = parameter.min;
      if (parameter.max !== undefined) control.max = parameter.max;
      if (parameter.default !== undefined) control.value = parameter.default;
    }
    control.id = "satdump-param-" + parameter.key; control.dataset.parameterKey = parameter.key; control.dataset.parameterType = parameter.type;
    label.appendChild(control); parameterHost.appendChild(label);
    if (parameter.help) { const hint = document.createElement("small"); hint.className = "parameter-help"; hint.textContent = parameter.help; parameterHost.appendChild(hint); }
  }
}

function collectSatdumpParameters() {
  const parameters = {};
  for (const control of $("satdump-parameter-fields").querySelectorAll("[data-parameter-key]")) {
    const key = control.dataset.parameterKey;
    if (control.dataset.parameterType === "boolean") parameters[key] = control.checked;
    else if (control.value !== "") parameters[key] = control.dataset.parameterType === "integer" ? Number(control.value) : control.value;
  }
  return parameters;
}

$("satdump-profile").addEventListener("change", renderSatdumpProfileDetails);

async function loadSatdumpStatus() {
  const host = $("satdump-status");
  try {
    const data = await api("/api/satdump"); host.replaceChildren();
    const line = document.createElement("p");
    line.textContent = data.available ? "SatDump available · " + (data.version || "version unknown") : "SatDump not installed or not on PATH.";
    host.appendChild(line);
    const note = document.createElement("small"); note.textContent = data.note || data.message || "Offline processing only."; host.appendChild(note);
    if (data.message) { const detail = document.createElement("small"); detail.textContent = data.message; host.appendChild(detail); }
    $("satdump-start-button").disabled = !data.available;
  } catch (error) { host.textContent = error.message; $("satdump-start-button").disabled = true; }
}

async function loadSatdumpJobs() {
  const data = await api("/api/satdump/jobs");
  satdumpJobRecords = data.jobs || [];
  satdumpProductRecords = [];
  for (const job of satdumpJobRecords.filter((item) => ["completed","failed"].includes(item.status))) {
    try { const productData = await api("/api/satdump/jobs/" + encodeURIComponent(job.id) + "/products"); for (const product of productData.products || []) satdumpProductRecords.push({...product,job_id:job.id}); }
    catch (_) { /* Failed jobs may not have an output directory. */ }
  }
  const host = $("satdump-jobs"); host.replaceChildren();
  if (!data.jobs.length) { const p = document.createElement("p"); p.className = "muted"; p.textContent = "No decoder jobs yet."; host.appendChild(p); return; }
  for (const job of data.jobs) {
    const card = document.createElement("article"); card.className = "observation-card";
    const heading = document.createElement("div"); heading.className = "observation-title";
    const name = document.createElement("strong"); name.textContent = (job.profile_name || job.pipeline_id) + " · capture " + job.capture_id;
    const state = document.createElement("span"); state.className = "state state-" + (job.status === "completed" ? "completed" : "planned"); state.textContent = job.status;
    heading.append(name,state); card.appendChild(heading);
    const note = document.createElement("p"); note.className = "muted"; note.textContent = job.error || job.note || ""; card.appendChild(note);
    if (job.parameters && Object.keys(job.parameters).length) { const params = document.createElement("small"); params.className = "provenance"; params.textContent = "Parameters: " + Object.entries(job.parameters).map(([key,value]) => key + "=" + value).join(", "); card.appendChild(params); }
    if (job.stderr) { const stderr = document.createElement("small"); stderr.className = "error"; stderr.textContent = job.stderr.slice(-1200); card.appendChild(stderr); }
    if (job.stdout) { const stdout = document.createElement("small"); stdout.textContent = job.stdout.slice(-1200); card.appendChild(stdout); }
    host.appendChild(card);
    if (["completed","failed"].includes(job.status)) await renderSatdumpProducts(job);
    if (["queued","processing"].includes(job.status) && !satdumpPolling.has(job.id)) { satdumpPolling.add(job.id); window.setTimeout(() => pollSatdumpJob(job.id), 1000); }
  }
  loadObservations().catch((error) => { $("obs-message").textContent = error.message; });
}

async function pollSatdumpJob(id) {
  try { const data = await api("/api/satdump/jobs/" + encodeURIComponent(id)); await loadSatdumpJobs(); if (["queued","processing"].includes(data.job.status)) window.setTimeout(() => pollSatdumpJob(id), 1200); }
  catch (error) { $("satdump-message").textContent = error.message; }
}

$("satdump-refresh-button").addEventListener("click", loadSatdumpStatus);
$("satdump-form").addEventListener("submit", async (event) => {
  event.preventDefault(); const button = $("satdump-start-button"); button.disabled = true;
  try {
    const data = await api("/api/satdump/jobs", {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({capture_id:$("satdump-capture").value,profile_id:$("satdump-profile").value,parameters:collectSatdumpParameters()})});
    $("satdump-message").textContent = "SatDump job queued. Processing runs locally on the ORBIT host.";
    await loadSatdumpJobs(); pollSatdumpJob(data.job.id);
  } catch (error) { $("satdump-message").textContent = error.message; }
  finally { button.disabled = false; loadSatdumpStatus(); }
});
initMountControls();
loadSatdumpProfiles().catch((error) => { $("satdump-message").textContent = error.message; }); loadSatdumpStatus(); loadSatdumpJobs().catch((error) => { $("satdump-message").textContent = error.message; });


async function renderSatdumpProducts(job) {
  const host = $("satdump-products");
  try {
    const data = await api("/api/satdump/jobs/" + encodeURIComponent(job.id) + "/products");
    let section = host.querySelector('[data-job-products="' + job.id + '"]');
    if (!section) { section = document.createElement("section"); section.className = "product-results"; section.dataset.jobProducts = job.id; host.appendChild(section); }
    section.replaceChildren();
    const heading = document.createElement("h3"); heading.textContent = "Products · " + (job.profile_name || job.pipeline_id); section.appendChild(heading);
    const summary = document.createElement("p"); summary.className = "muted"; summary.textContent = data.count + " supported product(s) · source capture " + data.capture_id; section.appendChild(summary);
    if (!data.products.length) { const empty = document.createElement("p"); empty.className = "muted"; empty.textContent = "No supported image or metadata files were found in this job output."; section.appendChild(empty); return; }
    for (const product of data.products) {
      const item = document.createElement("article"); item.className = "product-card";
      const name = document.createElement("strong"); name.textContent = product.name; item.appendChild(name);
      const meta = document.createElement("small"); meta.textContent = product.kind.toUpperCase() + " · " + (product.size_bytes / 1024).toFixed(1) + " KB · " + product.relative_path; item.appendChild(meta);
      if (product.kind === "image" && product.preview_url) {
        const image = document.createElement("img"); image.src = product.preview_url; image.alt = "SatDump product " + product.name; image.loading = "lazy"; item.appendChild(image);
      }
      section.appendChild(item);
    }
  } catch (error) {
    const section = document.createElement("section"); section.className = "product-results";
    const note = document.createElement("p"); note.className = "muted"; note.textContent = "Product listing unavailable: " + error.message; section.appendChild(note); host.appendChild(section);
  }
}


async function loadAutonomyProfile() {
  try {
    const [profile, signals, receiver] = await Promise.all([api("/api/autonomy/profile"), api("/api/autonomy/signals"), api("/api/autonomy/receiver")]);
    $("autonomy-profile-name").value = profile.profile_name || "";
    $("autonomy-min-elevation").value = profile.minimum_elevation_deg ?? 10;
    const ant = profile.antenna_bands_hz?.[0] || {};
    const rx = profile.receiver_bands_hz?.[0] || {};
    $("autonomy-ant-min").value = ant.min ?? "";
    $("autonomy-ant-max").value = ant.max ?? "";
    $("autonomy-rx-min").value = rx.min ?? "";
    $("autonomy-rx-max").value = rx.max ?? "";
    $("autonomy-modulations").value = (profile.modulations || []).join(", ");
    $("autonomy-polarizations").value = (profile.polarizations || []).join(", ");
    $("autonomy-enabled").checked = !!profile.enabled;
    $("autonomy-signals-json").value = JSON.stringify(signals, null, 2);
    $("receiver-backend").value = receiver.backend || "rtl_sdr";
    $("receiver-sample-rate").value = String(receiver.sample_rate || 250000);
    $("receiver-max-duration").value = receiver.maximum_duration_seconds ?? 480;
    $("receiver-gain").value = receiver.gain_db ?? "";
    $("receiver-ppm").value = receiver.frequency_correction_ppm ?? 0;
    $("receiver-enabled").checked = !!receiver.enabled;
    $("receiver-message").textContent = receiver.configured
      ? (receiver.enabled ? "Receiver profile saved · automatic real-hardware capture enabled." : "Receiver profile saved · automatic capture disabled.")
      : "No receiver profile saved. Automatic capture is disabled.";
    $("autonomy-message").textContent = profile.configured
      ? (profile.enabled ? "Profile configured · autonomous scheduling enabled." : "Profile configured · autonomy remains disabled.")
      : "No equipment profile configured. Planning is safely blocked until real capabilities are entered.";
  } catch (error) { $("autonomy-message").textContent = error.message; }
}

$("autonomy-save-button").addEventListener("click", async () => {
  const number = (id) => $(id).value === "" ? null : Number($(id).value);
  const antMin = number("autonomy-ant-min"), antMax = number("autonomy-ant-max");
  const rxMin = number("autonomy-rx-min"), rxMax = number("autonomy-rx-max");
  const bands = (low, high) => low === null || high === null ? [] : [{min:low,max:high}];
  try {
    const profile = await api("/api/autonomy/profile", {method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify({
      profile_name:$("autonomy-profile-name").value,
      minimum_elevation_deg:number("autonomy-min-elevation"),
      antenna_bands_hz:bands(antMin,antMax), receiver_bands_hz:bands(rxMin,rxMax),
      modulations:$("autonomy-modulations").value.split(",").map(v=>v.trim()).filter(Boolean),
      polarizations:$("autonomy-polarizations").value.split(",").map(v=>v.trim()).filter(Boolean),
      enabled:$("autonomy-enabled").checked
    })});
    $("autonomy-message").textContent = profile.configured
      ? "Equipment profile saved. " + (profile.enabled ? "Autonomous scheduling is enabled." : "Autonomous scheduling is disabled.")
      : "Saved, but missing antenna or receiver bands. Mission selection remains blocked.";
  } catch (error) { $("autonomy-message").textContent = error.message; }
});

$("receiver-save-button").addEventListener("click", async () => {
  try {
    const gainText = $("receiver-gain").value;
    const result = await api("/api/autonomy/receiver", {method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify({
      backend:$("receiver-backend").value,
      sample_rate:Number($("receiver-sample-rate").value),
      maximum_duration_seconds:Number($("receiver-max-duration").value),
      gain_db:gainText === "" ? null : Number(gainText),
      frequency_correction_ppm:Number($("receiver-ppm").value),
      enabled:$("receiver-enabled").checked
    })});
    $("receiver-message").textContent = result.enabled
      ? "Saved. Real SDR capture is enabled, but it will only run when compatible hardware is detected."
      : "Receiver profile saved. Automatic capture remains disabled.";
  } catch (error) { $("receiver-message").textContent = error.message; }
});

$("autonomy-signals-save-button").addEventListener("click", async () => {
  try {
    const data = JSON.parse($("autonomy-signals-json").value);
    const saved = await api("/api/autonomy/signals", {method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
    $("autonomy-signals-json").value = JSON.stringify(saved, null, 2);
    $("autonomy-message").textContent = "Signal catalogue saved · " + Object.keys(saved.satellites).length + " satellite entries.";
  } catch (error) { $("autonomy-message").textContent = "Signal catalogue error: " + error.message; }
});

$("autonomy-evaluate-button").addEventListener("click", async () => {
  const host = $("autonomy-candidates");
  host.textContent = "Evaluating visible passes and station compatibility…";
  try {
    const data = await api("/api/autonomy/evaluate?hours=48");
    host.replaceChildren();
    const summary = document.createElement("p");
    summary.textContent = data.eligible_count + " compatible opportunity(s) · " + data.rejected_count + " incompatible pass(es) rejected.";
    host.appendChild(summary);
    if (data.blocked_reason) { const note = document.createElement("p"); note.className="muted"; note.textContent=data.blocked_reason; host.appendChild(note); }
    for (const item of data.candidates || []) {
      const card = document.createElement("article"); card.className="observation-card";
      const title = document.createElement("strong"); title.textContent=item.satellite_name + " · NORAD " + item.norad_id; card.appendChild(title);
      const detail = document.createElement("p"); detail.className="muted";
      detail.textContent="Rise " + fmt(item.rise) + " · culmination " + fmt(item.culmination) + " · set " + fmt(item.set) + " · peak " + item.maximum_elevation_deg.toFixed(1) + "° · score " + item.score;
      card.appendChild(detail);
      const signals = document.createElement("small"); signals.textContent=item.compatible_signals.map(s=>Math.round(s.frequency_hz/1000)+" kHz "+s.modulation+" "+s.polarization).join(" · "); card.appendChild(signals);
      host.appendChild(card);
    }
    $("autonomy-schedule-button").disabled = !data.eligible_count || !$("autonomy-enabled").checked;
    $("autonomy-message").textContent = "Evaluation complete. Only compatible receive opportunities are shown.";
  } catch (error) { host.textContent=error.message; $("autonomy-message").textContent=error.message; }
});

$("autonomy-schedule-button").addEventListener("click", async () => {
  try {
    const result = await api("/api/autonomy/schedule", {method:"POST"});
    $("autonomy-message").textContent = result.created_count + " mission(s) scheduled · " + result.duplicate_count + " duplicate(s) skipped.";
    await loadObservations();
  } catch (error) { $("autonomy-message").textContent=error.message; }
});

loadAutonomyProfile();

function renderReceiverSegments(receiver) {
  const host = $("receiver-segments");
  host.replaceChildren();
  const segments = Array.isArray(receiver.segments) ? receiver.segments : [];
  const queue = Array.isArray(receiver.decoder_queue) ? receiver.decoder_queue : [];
  const worker = receiver.decoder_worker || {};
  const summary = document.createElement("div");
  summary.className = "segment-summary";
  summary.textContent = segments.length
    ? segments.length + " segment(s) · " + queue.length + " decode job(s) · decoder " + (worker.state || "idle")
    : "No segmented pass recorded yet.";
  host.appendChild(summary);
  if (!segments.length) {
    const note = document.createElement("p");
    note.className = "muted";
    note.textContent = "Segment windows, capture gaps and decoder results will appear here during and after a pass.";
    host.appendChild(note);
    return;
  }
  const list = document.createElement("div");
  list.className = "segment-list";
  for (const segment of segments) {
    const card = document.createElement("article");
    card.className = "segment-item";
    const heading = document.createElement("div");
    heading.className = "segment-heading";
    const title = document.createElement("strong");
    title.textContent = "Segment " + (Number(segment.index) + 1);
    const state = document.createElement("span");
    state.className = "segment-state";
    state.textContent = String(segment.status || "unknown").replaceAll("_", " ");
    heading.append(title, state);
    card.appendChild(heading);

    const window = document.createElement("p");
    window.className = "segment-window";
    window.textContent = (segment.start_at ? fmt(segment.start_at) : "Start pending")
      + " → " + (segment.end_at ? fmt(segment.end_at) : "End pending");
    card.appendChild(window);

    const details = [];
    if (segment.duration_seconds !== undefined) details.push(segment.duration_seconds + " s planned");
    if (segment.actual_bytes !== undefined) details.push(Number(segment.actual_bytes).toLocaleString() + " bytes");
    if (segment.corrected_frequency_hz !== undefined) details.push((Number(segment.corrected_frequency_hz) / 1e6).toFixed(5) + " MHz");
    if (segment.gap_before_seconds) details.push(segment.gap_before_seconds + " s inter-segment gap");
    if (segment.decoder_status) details.push("decode " + segment.decoder_status);
    if (Array.isArray(segment.products) && segment.products.length) details.push(segment.products.length + " product(s)");
    const meta = document.createElement("small");
    meta.textContent = details.join(" · ") || "Waiting for capture metadata";
    card.appendChild(meta);
    if (segment.error) {
      const error = document.createElement("p");
      error.className = "segment-error";
      error.textContent = segment.error;
      card.appendChild(error);
    }
    list.appendChild(card);
  }
  host.appendChild(list);
}

async function loadAutonomyStatus() {
  try {
    const status = await api("/api/autonomy/status");
    const time = status.last_run_at ? " · last check " + fmt(status.last_run_at) : "";
    const details = status.created_count !== undefined
      ? " · " + status.created_count + " new / " + (status.duplicate_count || 0) + " duplicate missions"
      : "";
    const tracking = status.tracking || {};
    const trackingText = tracking.state && tracking.state !== "idle" ? " · mount " + tracking.state + (tracking.satellite_name ? " · " + tracking.satellite_name : "") : "";
    const receiver = status.receiver || {};
    $("receiver-status").textContent = "Receiver: " + (receiver.state || "idle") + " · " + (receiver.message || "No receiver activity.");
    renderReceiverSegments(receiver);
    $("autonomy-message").textContent = "Scheduler: " + status.state + " · " + (status.message || "") + details + trackingText + time;
  } catch (error) { $("autonomy-message").textContent = "Scheduler status unavailable: " + error.message; }
}
loadAutonomyStatus();
window.setInterval(loadAutonomyStatus, 30000);

$("autonomy-satnogs-refresh-button").addEventListener("click", async () => {
  const button = $("autonomy-satnogs-refresh-button");
  button.disabled = true;
  $("autonomy-message").textContent = "Refreshing public SatNOGS DB downlink metadata…";
  try {
    const result = await api("/api/autonomy/signals/refresh", {method:"POST"});
    $("autonomy-message").textContent = "SatNOGS data refreshed · " + result.satellite_count + " satellites · " + result.transmitter_count + " active downlinks · " + result.license + ".";
    await loadAutonomyStatus();
  } catch (error) { $("autonomy-message").textContent = error.message; }
  finally { button.disabled = false; }
});
