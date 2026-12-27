import React, { useEffect, useState } from 'react';
import { DiffViewer } from '../components/DiffViewer';
import { RiskBadge } from '../components/RiskBadge';
import { api } from '../services/api';
import type { CommitDetailResponse, RepoAnalysisResponse } from '../types/api';

export function CommitsPage({
  analysis,
  selectedSha,
  onSelectSha,
}: {
  analysis: RepoAnalysisResponse | null;
  selectedSha: string | null;
  onSelectSha: (sha: string) => void;
}) {
  const [filterLevel, setFilterLevel] = useState<'all' | 'high' | 'medium' | 'low'>('all');
  const [search, setSearch] = useState('');
  const [detail, setDetail] = useState<CommitDetailResponse | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  useEffect(() => {
    if (!analysis || !selectedSha) {
      setDetail(null);
      return;
    }
    let cancelled = false;
    setLoadingDetail(true);
    setDetailError(null);
    api
      .commitDetail(selectedSha, analysis.repo_root, analysis.branch_or_ref)
      .then((res) => {
        if (!cancelled) setDetail(res);
      })
      .catch((e) => {
        if (!cancelled) setDetailError(e instanceof Error ? e.message : 'Failed to load commit');
      })
      .finally(() => {
        if (!cancelled) setLoadingDetail(false);
      });
    return () => {
      cancelled = true;
    };
  }, [analysis, selectedSha]);

  if (!analysis) {
    return (
      <div className="card empty">
        <h3>No commits loaded</h3>
        <p>Analyze a local Git repository first to inspect commit risk scores and diffs.</p>
      </div>
    );
  }

  const filtered = analysis.commits.filter((c) => {
    if (filterLevel !== 'all' && c.risk?.risk_level !== filterLevel) return false;
    if (search.trim()) {
      const q = search.toLowerCase();
      return (
        c.sha.toLowerCase().includes(q) ||
        c.message_subject.toLowerCase().includes(q) ||
        c.author_name.toLowerCase().includes(q) ||
        c.author_email.toLowerCase().includes(q)
      );
    }
    return true;
  });

  return (
    <div className="grid-split">
      <div className="card">
        <div className="card-header">
          <div>
            <h3 className="card-title">Commits ({filtered.length})</h3>
            <p className="card-sub">Model {analysis.model_version} · Threshold {Math.round(analysis.threshold * 100)}%</p>
          </div>
          <div className="row">
            <select className="select" value={filterLevel} onChange={(e) => setFilterLevel(e.target.value as typeof filterLevel)}>
              <option value="all">All levels</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </select>
            <input className="input" placeholder="Search SHA, msg, author..." value={search} onChange={(e) => setSearch(e.target.value)} />
          </div>
        </div>
        <div className="table-wrap" style={{ maxHeight: 680, overflowY: 'auto' }}>
          <table>
            <thead><tr><th>Commit</th><th>Author</th><th>Size</th><th>Risk</th></tr></thead>
            <tbody>
              {filtered.map((c) => (
                <tr
                  key={c.sha}
                  className={`clickable ${selectedSha === c.sha ? 'selected' : ''}`}
                  onClick={() => onSelectSha(c.sha)}
                >
                  <td>
                    <div className="mono">{c.short_sha} {c.is_merge && <span className="badge badge-info">merge</span>}</div>
                    <div className="small">{c.message_subject}</div>
                    <div className="small muted">{c.commit_date.slice(0, 10)}</div>
                  </td>
                  <td className="small">{c.author_name}</td>
                  <td className="mono small">+{c.lines_added}/-{c.lines_deleted}</td>
                  <td><RiskBadge level={c.risk?.risk_level} score={c.risk?.risk_score} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        {!selectedSha && <div className="empty"><h3>Select a commit</h3><p>Click any commit row to view risk explanation, 12 metrics, changed files, and diff.</p></div>}
        {loadingDetail && <div className="empty"><p>Loading commit diff and details...</p></div>}
        {detailError && <div className="alert alert-error">{detailError}</div>}

        {detail && !loadingDetail && (
          <div>
            <div className="row" style={{ justifyContent: 'space-between', marginBottom: 8 }}>
              <span className="mono" style={{ fontWeight: 700 }}>{detail.sha}</span>
              <RiskBadge level={detail.risk?.risk_level} score={detail.risk?.risk_score} />
            </div>
            <h3 style={{ margin: '4px 0 6px', fontSize: 15 }}>{detail.message_subject}</h3>
            {detail.message_body && <p className="small muted" style={{ whiteSpace: 'pre-wrap' }}>{detail.message_body}</p>}
            <p className="small muted">
              {detail.author_name} &lt;{detail.author_email}&gt; · {detail.commit_date} ·{' '}
              Parent: <span className="mono">{detail.parent_compared?.slice(0, 10) || 'root'}</span>
            </p>

            {detail.risk && (
              <div style={{ marginTop: 12 }}>
                <h4 style={{ fontSize: 12.5, margin: '8px 0 6px' }}>Risk Indicators (heuristic evidence)</h4>
                {detail.risk.risk_indicators.length === 0 ? (
                  <p className="small muted">No elevated heuristic risk indicators triggered.</p>
                ) : (
                  <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
                    {detail.risk.risk_indicators.map((ind) => (
                      <li key={ind.code}>
                        <span className={`badge badge-${ind.severity === 'high' ? 'high' : ind.severity === 'medium' ? 'medium' : 'info'}`} style={{ marginRight: 6 }}>
                          {ind.severity}
                        </span>
                        {ind.message}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}

            {detail.metrics && (
              <div style={{ marginTop: 12 }}>
                <h4 style={{ fontSize: 12.5, margin: '8px 0 4px' }}>12 Model Input Metrics</h4>
                <div className="metrics-grid">
                  {Object.entries(detail.metrics).map(([k, v]) => (
                    <div key={k} className="metric-tile">
                      <div className="k">{k}</div>
                      <div className="v">{typeof v === 'number' ? Number(v.toFixed(2)) : v}</div>
                    </div>
                  ))}
                </div>
                {detail.metrics_note && <p className="small muted" style={{ marginTop: 6 }}>{detail.metrics_note}</p>}
              </div>
            )}

            <div style={{ marginTop: 14 }}>
              <h4 style={{ fontSize: 12.5, margin: '8px 0 6px' }}>Changed Files ({detail.files_changed.length})</h4>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>File</th><th>Status</th><th>Lines</th></tr></thead>
                  <tbody>
                    {detail.files_changed.map((f) => (
                      <tr key={`${f.status}-${f.path}`}>
                        <td className="mono small">
                          {f.old_path ? `${f.old_path} → ${f.path}` : f.path}
                          {f.is_binary && <span className="badge badge-info" style={{ marginLeft: 6 }}>BIN</span>}
                        </td>
                        <td><span className={`status-tag st-${f.status}`}>{f.status}</span></td>
                        <td className="mono small">+{f.added}/-{f.deleted}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div style={{ marginTop: 14 }}>
              <h4 style={{ fontSize: 12.5, margin: '8px 0 6px' }}>Diff</h4>
              <DiffViewer diff={detail.diff} truncated={detail.diff_truncated} totalBytes={detail.diff_total_bytes} />
            </div>

            {detail.risk && (
              <div className="alert alert-info" style={{ marginTop: 14, marginBottom: 0 }}>
                <strong>Model Limitations:</strong> {detail.risk.model_limitations[0]} {detail.risk.model_limitations[1]}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
