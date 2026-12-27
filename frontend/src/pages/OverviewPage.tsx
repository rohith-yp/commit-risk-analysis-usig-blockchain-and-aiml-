import React from 'react';
import { RiskBadge } from '../components/RiskBadge';
import type { AnalysisRunSummary, HealthResponse, PageId, RepoAnalysisResponse } from '../types/api';

export function OverviewPage({
  analysis,
  health,
  historyRuns,
  onNavigate,
  onSelectCommit,
}: {
  analysis: RepoAnalysisResponse | null;
  health: HealthResponse | null;
  historyRuns: AnalysisRunSummary[];
  onNavigate: (page: PageId) => void;
  onSelectCommit: (sha: string) => void;
}) {
  const anomaliesCount = analysis
    ? analysis.commits.filter((c) => c.unusual_flags.length > 0).length
    : 0;

  return (
    <div>
      {!health && (
        <div className="alert alert-error">
          Backend API is disconnected. Start FastAPI on port 8000 or update the URL in Settings.
        </div>
      )}

      <div className="kpi-grid">
        <div className="kpi">
          <div className="kpi-label">Repository</div>
          <div className="kpi-value" style={{ fontSize: 18 }}>
            {analysis ? analysis.repo_name : '—'}
          </div>
          <div className="kpi-hint">
            {analysis ? `Branch/Ref: ${analysis.branch_or_ref}` : 'Select a local repo to analyze'}
          </div>
        </div>
        <div className="kpi">
          <div className="kpi-label">Commits Analyzed</div>
          <div className="kpi-value">{analysis ? analysis.commits_analyzed : 0}</div>
          <div className="kpi-hint">
            {analysis ? `of ${analysis.total_commits_in_history} in history` : 'No run loaded'}
          </div>
        </div>
        <div className="kpi">
          <div className="kpi-label">High Risk</div>
          <div className="kpi-value" style={{ color: '#b91c1c' }}>
            {analysis ? analysis.high_risk_count : 0}
          </div>
          <div className="kpi-hint">Score &ge; 70%</div>
        </div>
        <div className="kpi">
          <div className="kpi-label">Medium / Low</div>
          <div className="kpi-value" style={{ fontSize: 20 }}>
            {analysis ? `${analysis.medium_risk_count} / ${analysis.low_risk_count}` : '0 / 0'}
          </div>
          <div className="kpi-hint">40–69% / &lt; 40%</div>
        </div>
        <div className="kpi">
          <div className="kpi-label">Contributors</div>
          <div className="kpi-value">{analysis ? analysis.contributors_count : 0}</div>
          <div className="kpi-hint">{anomaliesCount} flagged commits</div>
        </div>
        <div className="kpi">
          <div className="kpi-label">File Hotspots</div>
          <div className="kpi-value">{analysis ? analysis.file_hotspots.length : 0}</div>
          <div className="kpi-hint">Historical correlation</div>
        </div>
      </div>

      {!analysis && (
        <div className="card empty">
          <h3>No repository analyzed yet</h3>
          <p className="muted">Open Repository Analysis to validate and score a real local Git repository.</p>
          <button className="btn btn-primary" onClick={() => onNavigate('repository')}>
            Go to Repository Analysis
          </button>
        </div>
      )}

      {analysis && (
        <div className="grid-2">
          <div className="card">
            <div className="card-header">
              <div>
                <h3 className="card-title">Recent High-Attention Commits</h3>
                <p className="card-sub">Sorted by model risk score (defect risk hint, not confirmed bugs)</p>
              </div>
              <button className="btn btn-secondary btn-sm" onClick={() => onNavigate('commits')}>
                View all
              </button>
            </div>
            <div className="table-wrap">
              <table>
                <thead><tr><th>Commit</th><th>Author</th><th>Risk</th></tr></thead>
                <tbody>
                  {[...analysis.commits]
                    .sort((a, b) => (b.risk?.risk_score ?? -1) - (a.risk?.risk_score ?? -1))
                    .slice(0, 6)
                    .map((c) => (
                      <tr key={c.sha} className="clickable" onClick={() => onSelectCommit(c.sha)}>
                        <td>
                          <div className="mono">{c.short_sha}</div>
                          <div className="small muted">{c.message_subject.slice(0, 48)}</div>
                        </td>
                        <td className="small">{c.author_name}</td>
                        <td><RiskBadge level={c.risk?.risk_level} score={c.risk?.risk_score} /></td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <div>
                <h3 className="card-title">Top File Hotspots</h3>
                <p className="card-sub">Frequent or high-churn files in analyzed history</p>
              </div>
              <button className="btn btn-secondary btn-sm" onClick={() => onNavigate('hotspots')}>
                View all
              </button>
            </div>
            <div className="table-wrap">
              <table>
                <thead><tr><th>File</th><th>Changes</th><th>Score</th></tr></thead>
                <tbody>
                  {analysis.file_hotspots.slice(0, 6).map((h) => (
                    <tr key={h.path}>
                      <td className="mono small">{h.path}</td>
                      <td>{h.change_frequency}</td>
                      <td><strong>{h.hotspot_score.toFixed(1)}</strong></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <h3 className="card-title">System Status</h3>
          </div>
          <div className="small" style={{ lineHeight: 1.9 }}>
            <div>
              <span className={`status-dot ${health ? 'dot-ok' : 'dot-off'}`} />
              <strong>Prediction API:</strong>{' '}
              {health ? `Connected (model ${health.model_version})` : 'Disconnected'}
            </div>
            <div>
              <span className="status-dot dot-ok" />
              <strong>Audit Export:</strong> PDF report available in the top bar once a repo is loaded
            </div>
            <div>
              <span className="status-dot dot-ok" />
              <strong>Storage:</strong> SQLite persistence ({historyRuns.length} saved runs)
            </div>
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <h3 className="card-title">Recent Analysis History</h3>
            <button className="btn btn-secondary btn-sm" onClick={() => onNavigate('history')}>
              Open history
            </button>
          </div>
          {historyRuns.length === 0 ? (
            <p className="muted small">No saved analysis runs in SQLite yet.</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead><tr><th>Run</th><th>Repo</th><th>Commits</th><th>Date</th></tr></thead>
                <tbody>
                  {historyRuns.slice(0, 5).map((r) => (
                    <tr key={r.analysis_id}>
                      <td className="mono small">{r.analysis_id}</td>
                      <td className="small">{r.repo_name}</td>
                      <td>{r.commits_analyzed}</td>
                      <td className="small muted">{r.analyzed_at.slice(0, 19).replace('T', ' ')}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
