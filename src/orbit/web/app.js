const $ = (id) => document.getElementById(id);
const message = (text, error = false) => {
  $("message").textContent = text;
  $("message").className = error ? "message error" : "message";
};
const fmt = (value) => value ? new Date(value).toLocaleString() : "—";
let viewer = null;
let searchTimer = null;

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
    if (health.catalogue_count) await loadPositions();
  } catch (error) {
    $("service-status").textContent = "SERVICE OFFLINE";
    message(error.message, true);
  }
}

async function loadSatellites(query = "") {
  const data = await api(`/api/satellites?limit=500&q=${encodeURIComponent(query)}`);
  const rows = $("satellite-rows");
  rows.replaceChildren();
  for (const sat of data.satellites) {
    const tr = document.createElement("tr");
    for (const value of [sat.OBJECT_NAME || "Unknown", sat.NORAD_CAT_ID || "—", sat.EPOCH || "—"]) {
      const td = document.createElement("td");
      td.textContent = value;
      tr.appendChild(td);
    }
    rows.appendChild(tr);
  }
  if (!data.satellites.length) rows.innerHTML = '<tr><td colspan="3">No matching satellites.</td></tr>';
  $("sat-count").textContent = data.count;
}

function initGlobe() {
  const host = $("globe");
  if (!window.Cesium) {
    $("globe-message").textContent = "3D globe library could not be loaded. Check your internet connection.";
    return;
  }
  try {
    viewer = new Cesium.Viewer("globe", {
      animation: false, timeline: false, baseLayerPicker: false, geocoder: false,
      homeButton: true, sceneModePicker: false, navigationHelpButton: false,
      fullscreenButton: true, infoBox: true, selectionIndicator: true,
      terrainProvider: new Cesium.EllipsoidTerrainProvider(),
      imageryProvider: new Cesium.UrlTemplateImageryProvider({
        url: "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        credit: "© OpenStreetMap contributors"
      })
    });
    viewer.scene.globe.enableLighting = true;
    viewer.camera.flyHome(0);
    $("globe-message").remove();
  } catch (error) {
    host.textContent = `Unable to initialise globe: ${error.message}`;
  }
}

async function loadPositions() {
  const button = $("positions-button");
  button.disabled = true;
  try {
    const data = await api("/api/positions?limit=150");
    $("position-count").textContent = data.count;
    $("position-updated").textContent = data.timestamp ? `Calculated ${fmt(data.timestamp)}` : "No valid positions";
    if (viewer) {
      viewer.entities.removeAll();
      for (const sat of data.positions) {
        viewer.entities.add({
          name: `${sat.name} · NORAD ${sat.norad_id}`,
          position: Cesium.Cartesian3.fromDegrees(sat.longitude, sat.latitude, sat.altitude_km * 1000),
          point: { pixelSize: 7, color: Cesium.Color.fromCssColorString("#62d9e8"), outlineColor: Cesium.Color.WHITE, outlineWidth: 1 },
          label: { text: sat.name, font: "11px sans-serif", fillColor: Cesium.Color.WHITE, outlineColor: Cesium.Color.BLACK, outlineWidth: 2, style: Cesium.LabelStyle.FILL_AND_OUTLINE, pixelOffset: new Cesium.Cartesian2(0, -13), show: false }
        });
      }
    }
  } catch (error) {
    $("position-count").textContent = "—";
    $("position-updated").textContent = error.message;
  } finally {
    button.disabled = false;
  }
}

$("refresh-button").addEventListener("click", async () => {
  const button = $("refresh-button");
  button.disabled = true;
  message("Downloading catalogue from CelesTrak…");
  try {
    const data = await api("/api/catalogue/refresh", {method: "POST"});
    $("sat-count").textContent = data.count;
    $("catalogue-updated").textContent = `Updated ${fmt(data.updated_at)}`;
    $("satellite-search").value = "";
    await loadSatellites();
    await loadPositions();
    message(`Catalogue refreshed: ${data.count} records received.`);
  } catch (error) {
    message(error.message, true);
  } finally {
    button.disabled = false;
  }
});

$("satellite-search").addEventListener("input", (event) => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => loadSatellites(event.target.value.trim()).catch((error) => message(error.message, true)), 250);
});
$("positions-button").addEventListener("click", loadPositions);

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

initGlobe();
loadStatus();
