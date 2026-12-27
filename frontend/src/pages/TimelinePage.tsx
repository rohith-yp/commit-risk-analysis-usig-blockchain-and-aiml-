import React from 'react';
import { TimelineChart } from '../components/TimelineChart';
import type { RepoAnalysisResponse } from '../types/api';

export function TimelinePage({
  analysis,
  onSelectCommit,
}: {
  analysis: RepoAnalysisResponse | null;
  onSelectCommit: (sha: string) => void;
}) {
  if (!analysis) {
    return (
      <div className="card empty">
        <h3>No timeline available</h3>
        <p>Analyze a local repository to plot defect-risk scores across commit history.</p>
      </div>
    );
  }

  return (
    <div className="card">
      <div className="card-header">
        <div>
          <h3 className="card-title">Commit Defect-Risk Timeline</h3>
          <p className="card-sub">
            {analysis.repo_name} ({analysis.branch_or_ref}) · Click any commit dot to open its diff &amp; details
          </p>
        </div>
      </div>
      <TimelineChart
        points={analysis.timeline}
        threshold={analysis.threshold}
        onSelectCommit={onSelectCommit}
      />
    </div>
  );
}
