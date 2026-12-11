"use client";

import { useState, type FormEvent, type ReactNode } from "react";

type Role = "owner" | "admin" | "operator" | "viewer";
type Organization = { tenant_id: string; name: string; role: Role };
type Store = { store_id: string; name: string; timezone: string };
type Camera = { camera_id: string; name: string; enabled: boolean };
type Metrics = {
  start: string; end: string; observed_entries: number; sales_count: number;
  refund_count: number; net_sales_minor: number; transaction_to_visit_ratio: number | null;
  conversion_rate: null; coverage_verified: boolean; currency: "INR";
};
type ImportResult = { accepted: number; duplicates: number };
type RecordedCoverage = {
  start: string; end: string; coverage_verified: boolean;
  cameras: { camera_id: string; enabled: boolean; processed_span_seconds: number;
    successful_clips: number; unknown_duration_clips: number }[];
};
type Calibration = {
  calibration_id: string; entry_line_y: number; inbound_direction: "up" | "down"; created_at?: string;
};
type VideoJob = {
  job_id: string; camera_id: string; status: "queued" | "running" | "succeeded" | "failed";
  attempts: number; clip_start: string; created_at: string; finished_at: string | null;
  frames_processed: number | null; events_emitted: number | null; error_code: string | null;
};

const currency = new Intl.NumberFormat("en-IN", {
  style: "currency", currency: "INR", maximumFractionDigits: 2,
});
const count = new Intl.NumberFormat("en-IN");
const day = (offset: number) => {
  const d = new Date();
  d.setUTCDate(d.getUTCDate() + offset);
  return d.toISOString().slice(0, 10);
};

async function api<T>(path: string, token: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  headers.set("Authorization", "Bearer " + token);
  const response = await fetch("/backend/api/v1" + path, {
    ...init, headers, cache: "no-store", redirect: "error",
  });
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    const detail = body && typeof body === "object" && "detail" in body
      ? body.detail : undefined;
    throw new Error(typeof detail === "string" ? detail : "Request failed (" + response.status + ")");
  }
  return response.json() as Promise<T>;
}
const json = (body: object): RequestInit => ({
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
});

function Metric({ label, value, note }: { label: string; value: ReactNode; note: string }) {
  return <article className="metric"><span>{label}</span><strong>{value}</strong><small>{note}</small></article>;
}

export default function Dashboard() {
  const [draft, setDraft] = useState("");
  const [token, setToken] = useState("");
  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [tenant, setTenant] = useState("");
  const [stores, setStores] = useState<Store[]>([]);
  const [store, setStore] = useState("");
  const [cameras, setCameras] = useState<Camera[]>([]);
  const [jobs, setJobs] = useState<VideoJob[]>([]);
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [coverage, setCoverage] = useState<RecordedCoverage | null>(null);
  const [start, setStart] = useState(() => day(-7));
  const [end, setEnd] = useState(() => day(1));
  const [storeName, setStoreName] = useState("");
  const [timezone, setTimezone] = useState("Asia/Kolkata");
  const [cameraName, setCameraName] = useState("");
  const [calCamera, setCalCamera] = useState("");
  const [calibrations, setCalibrations] = useState<Calibration[]>([]);
  const [line, setLine] = useState(0.5);
  const [direction, setDirection] = useState<"up" | "down">("up");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const org = organizations.find(o => o.tenant_id === tenant);
  const admin = org?.role === "owner" || org?.role === "admin";
  const path = "/organizations/" + encodeURIComponent(tenant) + "/stores";
  const storePath = path + "/" + encodeURIComponent(store);

  async function run(action: () => Promise<void>) {
    if (busy) return;
    setBusy(true); setError(""); setNotice("");
    try { await action(); }
    catch (e) { setError(e instanceof Error ? e.message : "Unexpected request failure"); }
    finally { setBusy(false); }
  }
  async function connect(e: FormEvent) {
    e.preventDefault();
    await run(async () => {
      const value = draft.trim();
      const items = await api<Organization[]>("/organizations", value);
      setToken(value); setDraft(""); setOrganizations(items);
      setTenant(""); setStore(""); setStores([]); setCameras([]); setJobs([]); setCalCamera(""); setCalibrations([]); setMetrics(null); setCoverage(null);
      if (!items.length) setNotice("No organization membership. Ask your administrator to bootstrap access.");
    });
  }
  function signOut() {
    setToken(""); setDraft(""); setOrganizations([]); setTenant(""); setStore("");
    setStores([]); setCameras([]); setJobs([]); setCalCamera(""); setCalibrations([]); setMetrics(null); setCoverage(null); setFile(null); setError(""); setNotice("");
  }
  async function chooseTenant(value: string) {
    setTenant(value); setStore(""); setStores([]); setCameras([]); setJobs([]); setCalCamera(""); setCalibrations([]); setMetrics(null); setCoverage(null); setFile(null);
    if (!value) return;
    await run(async () => {
      setStores(await api<Store[]>("/organizations/" + encodeURIComponent(value) + "/stores", token));
    });
  }
  async function chooseStore(value: string) {
    setStore(value); setCameras([]); setJobs([]); setCalCamera(""); setCalibrations([]); setMetrics(null); setCoverage(null); setFile(null);
    if (!value) return;
    await run(async () => {
      const base = path + "/" + encodeURIComponent(value);
      const [registered, processing] = await Promise.all([
        api<Camera[]>(base + "/cameras", token), api<VideoJob[]>(base + "/video-jobs", token),
      ]);
      setCameras(registered); setJobs(processing);
    });
  }
  async function refresh() {
    await run(async () => {
      if (!start || !end || start >= end) throw new Error("Choose a positive UTC date interval.");
      const query = new URLSearchParams({
        start: start + "T00:00:00Z", end: end + "T00:00:00Z",
      });
      setMetrics(null); setCoverage(null);
      const [nextMetrics, nextCoverage] = await Promise.all([
        api<Metrics>(storePath + "/metrics?" + query, token),
        api<RecordedCoverage>(storePath + "/recorded-coverage?" + query, token),
      ]);
      setMetrics(nextMetrics); setCoverage(nextCoverage);
    });
  }
  async function refreshJobs() {
    await run(async () => setJobs(await api<VideoJob[]>(storePath + "/video-jobs", token)));
  }
  async function addStore(e: FormEvent) {
    e.preventDefault();
    await run(async () => {
      await api<Store>(path, token, json({ name: storeName.trim(), timezone }));
      setStoreName("");
      setStores(await api<Store[]>(path, token));
      setNotice("Store created.");
    });
  }
  async function addCamera(e: FormEvent) {
    e.preventDefault();
    await run(async () => {
      await api<Camera>(storePath + "/cameras", token, json({ name: cameraName.trim() }));
      setCameraName("");
      setCameras(await api<Camera[]>(storePath + "/cameras", token));
      setNotice("Camera registered. Configure its entrance line before processing footage.");
    });
  }
  async function chooseCalibrationCamera(value: string) {
    setCalCamera(value); setCalibrations([]);
    if (!value) return;
    await run(async () => {
      setCalibrations(await api<Calibration[]>(storePath + "/cameras/" + encodeURIComponent(value) + "/calibrations", token));
    });
  }
  async function saveCalibration(e: FormEvent) {
    e.preventDefault();
    await run(async () => {
      const endpoint = storePath + "/cameras/" + encodeURIComponent(calCamera) + "/calibrations";
      await api<Calibration>(endpoint, token, json({ entry_line_y: line, inbound_direction: direction }));
      setCalibrations(await api<Calibration[]>(endpoint, token));
      setNotice("Calibration version saved. Use its ID when registering an authorized clip.");
    });
  }
  async function importCsv(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    await run(async () => {
      if (!file) throw new Error("Choose a POS CSV file.");
      if (file.size > 256 * 1024) throw new Error("CSV exceeds 256 KiB.");
      const result = await api<ImportResult>(storePath + "/sales/csv", token, {
        method: "POST", headers: { "Content-Type": "text/csv" }, body: file,
      });
      setNotice("Imported " + result.accepted + " records; " + result.duplicates + " duplicates.");
      form.reset(); setFile(null); setMetrics(null); setCoverage(null);
    });
  }

  return (
    <main>
      <header className="top"><div className="brand"><div className="mark">SI</div><div>
        <span className="eyebrow">STORE INTELLIGENCE</span><h1>Retail overview</h1>
      </div></div>{token && <button className="secondary" disabled={busy} onClick={signOut}>Disconnect</button>}</header>
      <p className="banner">Development console · uses real authorized API data. Access tokens stay in memory; production sign-in remains pending.</p>
      {error && <p role="alert" className="error">{error}</p>}
      {notice && <p role="status" className="notice">{notice}</p>}
      {!token ? (
        <section className="panel connect"><h2>Connect to the central API</h2>
          <p>Use an access token issued for the configured API audience. No token is stored in browser storage.</p>
          <form onSubmit={connect}><label htmlFor="access">Access token</label>
            <input id="access" type="password" autoComplete="off" required value={draft} onChange={e => setDraft(e.target.value)} />
            <button disabled={busy || !draft.trim()}>{busy ? "Connecting…" : "Connect"}</button>
          </form>
        </section>
      ) : (
        <>
          <section className="panel filters">
            <label>Organization<select disabled={busy} value={tenant} onChange={e => void chooseTenant(e.target.value)}>
              <option value="">Select organization</option>
              {organizations.map(o => <option key={o.tenant_id} value={o.tenant_id}>{o.name} · {o.role}</option>)}
            </select></label>
            <label>Store<select disabled={busy || !tenant} value={store} onChange={e => void chooseStore(e.target.value)}>
              <option value="">Select store</option>
              {stores.map(s => <option key={s.store_id} value={s.store_id}>{s.name}</option>)}
            </select></label>
            <label>Start (UTC)<input type="date" disabled={busy} value={start} onChange={e => { setStart(e.target.value); setMetrics(null); setCoverage(null); }} /></label>
            <label>End, exclusive (UTC)<input type="date" disabled={busy} value={end} onChange={e => { setEnd(e.target.value); setMetrics(null); setCoverage(null); }} /></label>
            <button disabled={!store || busy} onClick={() => void refresh()}>Load metrics</button>
          </section>
          <section className="metric-grid" aria-label="Retail metrics">
            <Metric label="Observed entries" value={metrics ? count.format(metrics.observed_entries) : "—"} note="Recorded crossings only" />
            <Metric label="Net sales" value={metrics && Number.isSafeInteger(metrics.net_sales_minor) ? currency.format(metrics.net_sales_minor / 100) : "—"} note="Sales less refund records" />
            <Metric label="Transactions" value={metrics ? count.format(metrics.sales_count) : "—"} note={metrics ? count.format(metrics.refund_count) + " refunds" : "POS sale records"} />
            <Metric label="Transaction / visit" value={metrics?.transaction_to_visit_ratio != null ? (metrics.transaction_to_visit_ratio * 100).toFixed(1) + "%" : "—"} note="Not individual shopper conversion" />
          </section>
          <p className="coverage">{metrics ? (metrics.coverage_verified ? "Coverage verified" : "Coverage unverified. Missing observations may undercount actual traffic.") : "Select a store and interval, then load metrics. No sample values are substituted."}</p>
          {coverage && <section className="panel"><h2>Recorded clip coverage</h2>
            <p className="coverage">Processed video span in the selected UTC interval. Overlapping clips count once for time; observations may still overlap. This is not live uptime or verified counting coverage.</p>
            {coverage.cameras.length ? <div className="table-scroll"><table><thead><tr><th>Camera</th><th>Processed minutes</th><th>Successful clips</th><th>Unknown duration</th></tr></thead>
              <tbody>{coverage.cameras.map(c => <tr key={c.camera_id}><td>{cameras.find(camera => camera.camera_id === c.camera_id)?.name ?? c.camera_id}{!c.enabled && " (disabled)"}</td>
                <td>{(c.processed_span_seconds / 60).toFixed(2)}</td><td>{c.successful_clips}</td><td>{c.unknown_duration_clips}</td></tr>)}</tbody></table></div> : <p>No registered cameras.</p>}
          </section>}
          <div className="columns">
            <section className="panel"><h2>Camera registry</h2>
              {!store ? <p>Select a store to view its cameras.</p> : cameras.length ? (
                <ul className="camera-list">{cameras.map(c => <li key={c.camera_id}><div><strong>{c.name}</strong><small>{c.camera_id}</small></div><span>{c.enabled ? "Enabled" : "Disabled"}</span></li>)}</ul>
              ) : <p>No registered cameras.</p>}
              {admin && store && <form onSubmit={addCamera}><label>Camera name<input required maxLength={200} value={cameraName} onChange={e => setCameraName(e.target.value)} /></label><button disabled={busy || !cameraName.trim()}>Register camera</button></form>}
            </section>
            <section className="panel"><h2>POS data</h2><p>CSV header: <code>external_id,occurred_at,amount_inr,kind</code></p>
              {admin && store ? <form onSubmit={importCsv}><label>Transaction CSV<input type="file" accept=".csv,text/csv" onChange={e => setFile(e.target.files?.[0] ?? null)} /></label><button disabled={busy || !file}>Import CSV</button></form> : <p>Store administrator access is required to import transactions.</p>}
            </section>
          </div>
          {store && <section className="panel"><h2>Camera calibration</h2>
            <p className="coverage">Horizontal entrance line in normalized image coordinates. Confirm against an authorized camera view before use.</p>
            <label>Calibration camera<select disabled={busy} value={calCamera} onChange={e => void chooseCalibrationCamera(e.target.value)}>
              <option value="">Select camera</option>{cameras.map(c => <option key={c.camera_id} value={c.camera_id}>{c.name}</option>)}
            </select></label>
            {calCamera && <><div className="cal-preview" role="img" aria-label="Illustrative normalized horizontal line position">
              <span className="cal-line" style={{ top: (line * 100) + "%" }}>{direction === "up" ? "↑ inbound" : "↓ inbound"}</span>
            </div><form className="inline-form" onSubmit={saveCalibration}>
              <label>Line position ({line.toFixed(2)})<input type="range" min="0.05" max="0.95" step="0.01" value={line} disabled={busy || !admin} onChange={e => setLine(Number(e.target.value))} /></label>
              <label>Inbound direction<select disabled={busy || !admin} value={direction} onChange={e => setDirection(e.target.value === "down" ? "down" : "up")}>
                <option value="up">Up</option><option value="down">Down</option></select></label>
              {admin && <button disabled={busy}>Save version</button>}
            </form><ul className="camera-list">{calibrations.map(c => <li key={c.calibration_id}><div><strong>Line {c.entry_line_y.toFixed(2)} · {c.inbound_direction}</strong><small>{c.calibration_id}</small></div></li>)}</ul>
            {!calibrations.length && <p>No saved calibrations.</p>}</>}
          </section>}
          {store && <section className="panel"><div className="top"><div><h2>Video processing</h2>
            <p className="coverage">Local worker jobs · no raw-video upload through this console.</p></div>
            <button className="secondary" disabled={busy} onClick={() => void refreshJobs()}>Refresh jobs</button></div>
            {jobs.length ? <div className="table-scroll"><table><thead><tr><th>Clip start</th><th>Camera</th><th>Status</th><th>Attempts</th><th>Frames</th><th>Events</th></tr></thead>
            <tbody>{jobs.map(job => <tr key={job.job_id}><td>{new Date(job.clip_start).toISOString()}</td>
              <td>{cameras.find(camera => camera.camera_id === job.camera_id)?.name ?? job.camera_id}</td>
              <td>{job.status}{job.error_code && <small className="job-error">{job.error_code}</small>}</td>
              <td>{job.attempts}</td><td>{job.frames_processed ?? "—"}</td><td>{job.events_emitted ?? "—"}</td></tr>)}</tbody></table></div>
            : <p>No registered video jobs.</p>}
          </section>}
          {admin && <section className="panel"><h2>Add a store</h2><form className="inline-form" onSubmit={addStore}>
            <label>Store name<input required maxLength={200} value={storeName} onChange={e => setStoreName(e.target.value)} /></label>
            <label>IANA timezone<input required value={timezone} onChange={e => setTimezone(e.target.value)} /></label>
            <button disabled={busy || !storeName.trim()}>Create store</button>
          </form></section>}
        </>
      )}
      <footer>Store Intelligence · development build · no raw CCTV footage is uploaded through this console.</footer>
    </main>
  );
}
