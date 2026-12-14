const $ = (id) => document.getElementById(id);
const message = (text, error = false) => {
  $("message").textContent = text;
  $("message").className = error ? "message error" : "message";
};
const fmt = (value) => value ? new Date(value).toLocaleString() : "—";

async function api(path, options = {}) {
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || response.statusText);
  return data;
}

async function loadStatus() {
  try {
    const [health, station] = await Promise.all([api("/api/health"), api("/api/station")]);
    $("service-status").textContent = "SYSTEM ONLINE";
    $("station-name").textContent = station.name;
    $("station-coords").textContent = station.configured
      ? `${station.latitude.toFixed(4)}, ${station.longitude.toFixed(4)} · ${station.elevation_m} m`
      : "Set coordinates in .env";
    $("sat-count").textContent = health.catalogue_count;
    $("catalogue-updated").textContent = health.catalogue_updated_at
      ? `Updated ${fmt(health.catalogue_updated_at)}` : "No catalogue loaded";
    if (!health.catalogue_count) message("Service ready. Refresh the satellite catalogue to begin.");
    await loadSatellites();
  } catch (error) {
    $("service-status").textContent = "SERVICE OFFLINE";
    message(error.message, true);
  }
}

async function loadSatellites() {
  const data = await api("/api/satellites");
  const rows = $("satellite-rows");
  rows.replaceChildren();
  for (const sat of data.satellites.slice(0, 100)) {
    const tr = document.createElement("tr");
    for (const value of [sat.OBJECT_NAME || "Unknown", sat.NORAD_CAT_ID || "—", sat.EPOCH || "—"]) {
      const td = document.createElement("td");
      td.textContent = value;
      tr.appendChild(td);
    }
    rows.appendChild(tr);
  }
  if (!data.satellites.length) rows.innerHTML = '<tr><td colspan="3">No catalogue loaded yet.</td></tr>';
}

$("refresh-button").addEventListener("click", async () => {
  const button = $("refresh-button");
  button.disabled = true;
  message("Downloading catalogue from CelesTrak…");
  try {
    const data = await api("/api/catalogue/refresh", {method: "POST"});
    $("sat-count").textContent = data.count;
    $("catalogue-updated").textContent = `Updated ${fmt(data.updated_at)}`;
    await loadSatellites();
    message(`Catalogue refreshed: ${data.count} records received.`);
  } catch (error) {
    message(error.message, true);
  } finally {
    button.disabled = false;
  }
});

$("passes-button").addEventListener("click", async () => {
  const body = $("pass-rows");
  body.innerHTML = '<tr><td colspan="4">Calculating…</td></tr>';
  try {
    const data = await api("/api/passes?hours=24&minimum_elevation=10");
    body.replaceChildren();
    for (const item of data.passes.slice(0, 50)) {
      const tr = document.createElement("tr");
      for (const value of [item.name, fmt(item.rise), fmt(item.culmination), fmt(item.set)]) {
        const td = document.createElement("td");
        td.textContent = value;
        tr.appendChild(td);
      }
      body.appendChild(tr);
    }
    if (!data.passes.length) body.innerHTML = '<tr><td colspan="4">No qualifying passes found in this window.</td></tr>';
  } catch (error) {
    body.innerHTML = "";
    const td = document.createElement("td");
    td.colSpan = 4;
    td.textContent = error.message;
    const tr = document.createElement("tr");
    tr.appendChild(td);
    body.appendChild(tr);
  }
});

loadStatus();
