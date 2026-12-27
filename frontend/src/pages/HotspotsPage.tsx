import React from 'react';
import type { RepoAnalysisResponse } from '../types/api';

export function HotspotsPage({ analysis }: { analysis: RepoAnalysisResponse | null }) {
  if (!analysis) {
    return (
      <div className="card empty">
        <h3>No file hotspot data</h3>
        <p>Analyze a repository first to see ranked file hotspots and co-change patterns.</p>
      </div>
    );
  }

  return (
    <div>
      <div className="alert alert-info">
        Historical correlation only: frequent modifications or association with high-risk commits do{' '}
        <strong>not</strong> confirm defects in a file.
      </div>
      <div className="card">
        <div className="card-header">
          <div>
            <h3 className="card-title">Ranked File Hotspots ({analysis.file_hotspots.length})</h3>
            <p className="card-sub">Based on {analysis.commits_analyzed} analyzed commits in {analysis.repo_name}</p>
          </div>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>#</th>
                <th>File</th>
                <th>Subsystem</th>
                <th>Changes</th>
                <th>Churn (+/-)</th>
                <th>Contributors</th>
                <th>Avg Risk</th>
                <th>Hotspot Score</th>
                <th>Indicators &amp; Co-Changes</th>
              </tr>
            </thead>
            <tbody>
              {analysis.file_hotspots.map((h, i) => (
                <tr key={h.path}>
                  <td className="muted">{i + 1}</td>
                  <td className="mono small">{h.path}</td>
                  <td className="small">{h.subsystem}</td>
                  <td>{h.change_frequency}</td>
                  <td className="mono small">+{h.total_added}/-{h.total_deleted}</td>
                  <td>{h.contributor_count}</td>
                  <td>{h.avg_risk_score !== null ? `${(h.avg_risk_score * 100).toFixed(1)}%` : '—'}</td>
                  <td><strong>{h.hotspot_score.toFixed(1)}</strong></td>
                  <td className="small">
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                      {h.risk_indicators.map((ind) => (
                        <span key={ind} className="badge badge-medium">{ind.replace(/_/g, ' ')}</span>
                      ))}
                    </div>
                    {h.co_changed_files.length > 0 && (
                      <div className="muted" style={{ marginTop: 4 }}>
                        Co-changes: {h.co_changed_files.slice(0, 2).map((cf) => `${cf.path} (${cf.co_change_count})`).join(', ')}
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
