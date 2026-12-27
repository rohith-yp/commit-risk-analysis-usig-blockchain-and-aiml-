import React from 'react';

export function RiskBadge({ level, score }: { level?: string | null; score?: number | null }) {
  if (score === null || score === undefined || !level) {
    return <span className="badge badge-info">Unscored</span>;
  }
  const cls = level === 'high' ? 'badge-high' : level === 'medium' ? 'badge-medium' : 'badge-low';
  return (
    <span className={`badge ${cls}`}>
      {level.toUpperCase()} {(score * 100).toFixed(1)}%
    </span>
  );
}
