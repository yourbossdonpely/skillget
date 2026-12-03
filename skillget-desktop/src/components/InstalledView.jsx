import { useEffect, useState } from "react";
import { api, compact, timeAgo } from "../api.js";

export default function InstalledView({ onOpen }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [categories, setCategories] = useState([]);
  const [bulkCategory, setBulkCategory] = useState("software-development");
  const [bulk, setBulk] = useState(null);
  const [bulkError, setBulkError] = useState("");

  useEffect(() => {
    api.installed().then(setData).catch((err) => setError(err.message));
    api.categories().then((res) => setCategories(res.categories ?? [])).catch(() => {});
    api.installAllStatus().then(setBulk).catch(() => {});
  }, []);

  useEffect(() => {
    if (!bulk?.running) return undefined;
    const timer = setInterval(() => {
      api.installAllStatus().then(setBulk).catch(() => {});
    }, 2000);
    return () => clearInterval(timer);
  }, [bulk?.running]);

  function startBulkInstall() {
    setBulkError("");
    api
      .installAll(bulkCategory)
      .then(() => api.installAllStatus().then(setBulk))
      .catch((err) => setBulkError(err.message));
  }

  if (error) return <div className="banner error">{error}</div>;
  if (!data) return <div className="skeleton block" />;
  const bulkPct = bulk && bulk.total > 0 ? Math.round((bulk.done / bulk.total) * 100) : 0;

  return (
    <div className="installed">
      <div className="banner">
        <div>
          <p>
            <strong>Install a whole category.</strong> Downloads every skill in the category into{" "}
            <code>{data.dest}</code> in the background — already-installed skills are skipped.
          </p>
          <p className="muted small">Large categories take a long time; progress survives a refresh.</p>
        </div>
        <div className="bulk-row">
          <select className="select" value={bulkCategory} onChange={(e) => setBulkCategory(e.target.value)} aria-label="Category">
            {categories.map((c) => (
              <option key={c.slug} value={c.slug}>
                {c.label} ({c.count == null ? "…" : c.count.toLocaleString()})
              </option>
            ))}
          </select>
          <button className="btn" onClick={startBulkInstall} disabled={bulk?.running}>
            {bulk?.running ? "Installing…" : "Install all"}
          </button>
        </div>
        {bulkError && <p className="error-text">{bulkError}</p>}
        {bulk && (bulk.total > 0 || bulk.running) && (
          <div className="bulk-progress">
            <div className="progress-track">
              <div className="progress-fill" style={{ width: `${bulkPct}%` }} />
            </div>
            <p className="muted small">
              {bulk.category}: {bulk.done.toLocaleString()} / {bulk.total.toLocaleString()} ({bulkPct}%)
              {" · "}ok {bulk.ok.toLocaleString()}, skipped {bulk.skipped.toLocaleString()}, errors {bulk.errorCount}
              {bulk.running ? "" : ` · finished ${timeAgo(bulk.finishedAt)}`}
            </p>
            {bulk.errors.length > 0 && (
              <details>
                <summary>Errors ({bulk.errors.length} shown)</summary>
                <ul>
                  {bulk.errors.map((e, i) => (
                    <li key={i}>
                      <code>{e}</code>
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </div>
        )}
      </div>

      <div className="stats">
        <div className="stat">
          <p className="stat-label">Destination</p>
          <code className="stat-value small-value" title={data.dest}>
            {data.dest}
          </code>
        </div>
        <div className="stat">
          <p className="stat-label">Installed by this app</p>
          <p className="stat-value">{data.tracked}</p>
        </div>
        <div className="stat">
          <p className="stat-label">Healthy on disk</p>
          <p className="stat-value">{data.healthy}</p>
        </div>
        <div className="stat">
          <p className="stat-label">Quiet</p>
          <p className="stat-value">
            {data.quiet}
            <span className="muted"> / {data.tracked}</span>
          </p>
        </div>
        <div className="stat">
          <p className="stat-label">Folders in library</p>
          <p className="stat-value">{data.libraryFolders.toLocaleString()}</p>
        </div>
      </div>

      {data.rows.length === 0 ? (
        <div className="empty">
          <p>Nothing installed from this app yet.</p>
          <p className="muted small">
            Browse a category, open a skill and press install — it lands in <code>{data.dest}</code>.
          </p>
        </div>
      ) : (
        <table className="table">
          <thead>
            <tr>
              <th>Skill</th>
              <th>Folder</th>
              <th>Installed</th>
              <th>SKILL.md</th>
              <th>Mode</th>
              <th>State</th>
            </tr>
          </thead>
          <tbody>
            {data.rows.map((row) => (
              <tr key={row.slug}>
                <td>
                  <button className="link" onClick={() => onOpen(row.slug)}>
                    {row.name}
                  </button>
                  <p className="slug">{row.slug}</p>
                </td>
                <td>
                  <code>{row.folder}</code>
                  {row.files > 0 && <p className="muted small">{row.files} files</p>}
                </td>
                <td title={row.installedAt}>{timeAgo(row.installedAt)}</td>
                <td>{row.skillMd === "raw" ? "upstream" : "synthesized"}</td>
                <td>{row.quiet ? <span className="chip ok-chip">quiet</span> : <span className="chip">injected</span>}</td>
                <td>
                  {row.onDisk ? (
                    <>
                      <span className="dot ok" /> {compact(row.skillMdBytes)} B
                    </>
                  ) : (
                    <>
                      <span className="dot bad" /> missing
                    </>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
