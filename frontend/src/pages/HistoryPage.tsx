import React, { useState } from 'react';
import { RiskBadge } from '../components/RiskBadge';
import { api } from '../services/api';
import type { AnalysisRunDetail, AnalysisRunSummary } from '../types/api';

export function HistoryPage({
  runs,
  onRefresh,
  onLoadRun,
}: {
  runs: AnalysisRunSummary[];
  onRefresh: () => void;
  onLoadRun?: (path: string, branch?: string) => void;
}) {
  const [selected, setSelected] = useState<AnalysisRunDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  const openRun = async (id: string) => {
    setError(null);
    try {
      setSelected(await api.historyRunDetail(id));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load run');
    }
  };

  const removeRun = async (id: string) => {
    setError(null);
    try {
      await api.deleteRun(id);
      if (selected?.analysis_id === id) setSelected(null);
      onRefresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to delete run');
    }
  };

  return (
    <div>
      {error && <div className="alert alert-error">{error}</div>}
      <div className="card">
        <div className="card-header">
          <div>
            <h3 className="card-title">Saved Analysis Runs ({runs.length})</h3>
            <p className="card-sub">Persisted in local SQLite database</p>
          </div>
          <button className="btn btn-secondary btn-sm" onClick={onRefresh}>Refresh</button>
        </div>

        {runs.length === 0 ? (
          <div className="empty"><p>No persisted analysis runs yet.</p></div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Analysis ID</th>
                  <th>Repository</th>
                  <th>Ref</th>
                  <th>Commits</th>
                  <th>H / M / L</th>
                  <th>SHA-256 Digest</th>
                  <th>Blockchain Tx</th>
                  <th>Date</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {runs.map((r) => (
                  <tr key={r.analysis_id}>
                    <td className="mono small">{r.analysis_id}</td>
                    <td className="small">{r.repo_name}</td>
                    <td className="mono small">{r.branch_or_ref}</td>
                    <td>{r.commits_analyzed}</td>
                    <td className="small">{r.high_risk_count} / {r.medium_risk_count} / {r.low_risk_count}</td>
                    <td className="mono small muted">{r.report_sha256 ? `${r.report_sha256.slice(0, 12)}...` : '—'}</td>
                    <td className="mono small muted">{r.blockchain_tx_hash ? `${r.blockchain_tx_hash.slice(0, 10)}...` : '—'}</td>
                    <td className="small muted">{r.analyzed_at.slice(0, 19).replace('T', ' ')}</td>
                    <td className="row" style={{ gap: 6 }}>
                      {onLoadRun && (
                        <button className="btn btn-primary btn-sm" onClick={() => onLoadRun(r.repo_root, r.branch_or_ref)}>
                          Load
                        </button>
                      )}
                      <button className="btn btn-secondary btn-sm" onClick={() => openRun(r.analysis_id)}>View</button>
                      <button className="btn btn-danger btn-sm" onClick={() => removeRun(r.analysis_id)}>Delete</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {selected && (
        <div className="card">
          <div className="card-header">
            <h3 className="card-title">Run Detail: <span className="mono">{selected.analysis_id}</span></h3>
            <span className="small muted">{selected.repo_root}</span>
          </div>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Commit</th><th>Author</th><th>Size</th><th>Risk</th></tr></thead>
              <tbody>
                {selected.commits.slice(0, 25).map((c) => (
                  <tr key={c.commit_sha}>
                    <td><span className="mono">{c.short_sha}</span> {c.message_subject}</td>
                    <td className="small">{c.author_name}</td>
                    <td className="mono small">+{c.lines_added}/-{c.lines_deleted}</td>
                    <td><RiskBadge level={c.risk_level} score={c.risk_score} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
