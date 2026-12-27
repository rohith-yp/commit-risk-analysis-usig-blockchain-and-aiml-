import React, { useEffect, useState } from 'react';
import { api } from '../services/api';
import type { RepoAnalysisResponse } from '../types/api';

interface ContributorProfile {
  canonical_email: string;
  display_name: string;
  aliases: string[];
  commit_count: number;
  files_modified: number;
  total_added: number;
  total_deleted: number;
  avg_commit_size: number;
  median_commit_size: number;
  frequent_subsystems: Record<string, number>;
  active_span_days: number;
  commits_per_week: number;
  collaborators: string[];
  anomaly_count: number;
  baseline_note: string;
}

interface AnomalyRecord {
  contributor_email: string;
  contributor_name: string;
  commit_sha: string;
  short_sha: string;
  commit_date: string;
  message_subject: string;
  anomaly_type: string;
  severity: string;
  anomaly_score: number;
  method: string;
  baseline_summary: string;
  deviation_summary: string;
  explanation: string;
  confidence_note: string;
}

interface ContributorsData {
  mailmap_applied: boolean;
  commits_analyzed: number;
  contributors: ContributorProfile[];
  anomalies: AnomalyRecord[];
  identity_disclaimer: string;
  anomaly_disclaimer: string;
}

export function ContributorsPage({
  analysis,
  onSelectCommit,
}: {
  analysis: RepoAnalysisResponse | null;
  onSelectCommit?: (sha: string) => void;
}) {
  const [data, setData] = useState<ContributorsData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!analysis) {
      setData(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    const q = new URLSearchParams({ path: analysis.repo_root, branch: analysis.branch_or_ref });
    api
      .rawGet<ContributorsData>(`/api/contributors?${q.toString()}`)
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .catch((e) => {
        if (!cancelled) setError(e instanceof Error ? e.message : 'Failed to load contributors');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [analysis]);

  if (!analysis) {
    return (
      <div className="card empty">
        <h3>No contributor data loaded</h3>
        <p>Analyze a local Git repository first to inspect contributor baselines and anomalies.</p>
      </div>
    );
  }

  return (
    <div>
      {error && <div className="alert alert-error">{error}</div>}
      {loading && <div className="card empty"><p>Analyzing contributor history and statistical baselines...</p></div>}

      {data && !loading && (
        <>
          <div className="alert alert-info">
            {data.identity_disclaimer} {data.anomaly_disclaimer}{' '}
            <strong>.mailmap:</strong> {data.mailmap_applied ? 'applied' : 'not present'}.
          </div>

          <div className="card">
            <div className="card-header">
              <div>
                <h3 className="card-title">Contributors ({data.contributors.length})</h3>
                <p className="card-sub">Across {data.commits_analyzed} commits in {analysis.repo_name}</p>
              </div>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Contributor</th>
                    <th>Commits</th>
                    <th>Files</th>
                    <th>Churn (+/-)</th>
                    <th>Median / Avg Size</th>
                    <th>Top Subsystems</th>
                    <th>Cadence</th>
                    <th>Anomalies</th>
                  </tr>
                </thead>
                <tbody>
                  {data.contributors.map((p) => (
                    <tr key={p.canonical_email}>
                      <td>
                        <div style={{ fontWeight: 600 }}>{p.display_name}</div>
                        <div className="mono small muted">{p.canonical_email}</div>
                        {p.aliases.length > 1 && (
                          <div className="small muted">{p.aliases.length} aliases merged</div>
                        )}
                      </td>
                      <td>{p.commit_count}</td>
                      <td>{p.files_modified}</td>
                      <td className="mono small">+{p.total_added}/-{p.total_deleted}</td>
                      <td className="mono small">{p.median_commit_size.toFixed(0)} / {p.avg_commit_size.toFixed(0)}</td>
                      <td className="small">
                        {Object.entries(p.frequent_subsystems)
                          .slice(0, 3)
                          .map(([s, n]) => `${s} (${n})`)
                          .join(', ')}
                      </td>
                      <td className="small">{p.commits_per_week.toFixed(1)}/wk</td>
                      <td>
                        {p.anomaly_count > 0 ? (
                          <span className="badge badge-medium">{p.anomaly_count}</span>
                        ) : (
                          <span className="badge badge-low">0</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <div>
                <h3 className="card-title">Detected Behavioural Anomalies ({data.anomalies.length})</h3>
                <p className="card-sub">Statistical deviations using robust Z-score (MAD), IQR, subsystem baselines &amp; cadence</p>
              </div>
            </div>
            {data.anomalies.length === 0 ? (
              <p className="muted small">No notable statistical anomalies detected in this commit window.</p>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Commit</th>
                      <th>Contributor</th>
                      <th>Type &amp; Method</th>
                      <th>Score</th>
                      <th>Baseline vs Deviation</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.anomalies.map((a, idx) => (
                      <tr
                        key={`${a.commit_sha}-${a.anomaly_type}-${idx}`}
                        className={onSelectCommit ? 'clickable' : ''}
                        onClick={() => onSelectCommit?.(a.commit_sha)}
                      >
                        <td>
                          <div className="mono small">{a.short_sha}</div>
                          <div className="small muted">{a.message_subject.slice(0, 40)}</div>
                        </td>
                        <td className="small">{a.contributor_name}</td>
                        <td>
                          <div>
                            <span className={`badge badge-${a.severity === 'high' ? 'high' : a.severity === 'medium' ? 'medium' : 'info'}`}>
                              {a.anomaly_type.replace(/_/g, ' ')}
                            </span>
                          </div>
                          <div className="small muted mono" style={{ marginTop: 3 }}>{a.method}</div>
                        </td>
                        <td><strong>{a.anomaly_score.toFixed(0)}</strong>/100</td>
                        <td className="small">
                          <div><strong>Baseline:</strong> {a.baseline_summary}</div>
                          <div><strong>Observed:</strong> {a.deviation_summary}</div>
                          <div className="muted">{a.confidence_note}</div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
