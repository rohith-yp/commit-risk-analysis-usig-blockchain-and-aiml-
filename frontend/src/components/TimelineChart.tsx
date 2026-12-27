import React, { useState } from 'react';
import type { TimelinePoint } from '../types/api';

export function TimelineChart({
  points,
  threshold,
  onSelectCommit,
}: {
  points: TimelinePoint[];
  threshold: number;
  onSelectCommit?: (sha: string) => void;
}) {
  const [hovered, setHovered] = useState<TimelinePoint | null>(null);
  const scored = points.filter((p) => p.risk_score !== null);

  if (scored.length === 0) {
    return <div className="empty"><h3>No scored commits yet</h3><p>Analyze a repository to plot risk probability over time.</p></div>;
  }

  const width = 880;
  const height = 240;
  const padL = 44;
  const padR = 20;
  const padT = 18;
  const padB = 34;
  const innerW = width - padL - padR;
  const innerH = height - padT - padB;

  const xAt = (idx: number) =>
    scored.length === 1 ? padL + innerW / 2 : padL + (idx / (scored.length - 1)) * innerW;
  const yAt = (score: number) => padT + (1 - Math.max(0, Math.min(1, score))) * innerH;

  const pathD = scored
    .map((p, i) => `${i === 0 ? 'M' : 'L'} ${xAt(i).toFixed(1)} ${yAt(p.risk_score!).toFixed(1)}`)
    .join(' ');
  const threshY = yAt(threshold);

  return (
    <div>
      <svg viewBox={`0 0 ${width} ${height}`} width="100%" style={{ display: 'block' }}>
        {[0, 0.25, 0.5, 0.75, 1].map((tick) => {
          const y = yAt(tick);
          return (
            <g key={tick}>
              <line x1={padL} y1={y} x2={width - padR} y2={y} stroke="#e2e8f0" strokeWidth="1" />
              <text x={padL - 8} y={y + 4} textAnchor="end" fontSize="10.5" fill="#64748b">
                {Math.round(tick * 100)}%
              </text>
            </g>
          );
        })}

        <line x1={padL} y1={threshY} x2={width - padR} y2={threshY} stroke="#b91c1c" strokeWidth="1.2" strokeDasharray="5 4" />
        <text x={width - padR} y={threshY - 5} textAnchor="end" fontSize="10" fill="#b91c1c" fontWeight="600">
          Threshold {Math.round(threshold * 100)}%
        </text>

        <path d={pathD} fill="none" stroke="#1d4ed8" strokeWidth="2" />

        {scored.map((p, i) => {
          const cx = xAt(i);
          const cy = yAt(p.risk_score!);
          const fill = p.risk_level === 'high' ? '#b91c1c' : p.risk_level === 'medium' ? '#b45309' : '#047857';
          return (
            <circle
              key={p.sha}
              cx={cx}
              cy={cy}
              r={hovered?.sha === p.sha ? 6 : 4}
              fill={fill}
              stroke="#fff"
              strokeWidth="1.5"
              style={{ cursor: onSelectCommit ? 'pointer' : 'default' }}
              onMouseEnter={() => setHovered(p)}
              onMouseLeave={() => setHovered(null)}
              onClick={() => onSelectCommit?.(p.sha)}
            />
          );
        })}

        <text x={padL} y={height - 10} fontSize="10" fill="#64748b">
          {scored[0].commit_date.slice(0, 10)}
        </text>
        <text x={width - padR} y={height - 10} textAnchor="end" fontSize="10" fill="#64748b">
          {scored[scored.length - 1].commit_date.slice(0, 10)}
        </text>
      </svg>

      {hovered && (
        <div className="alert alert-info" style={{ marginTop: 8, marginBottom: 0 }}>
          <strong className="mono">{hovered.short_sha}</strong> — {hovered.message_subject} ·{' '}
          <strong>{((hovered.risk_score ?? 0) * 100).toFixed(1)}%</strong> ({hovered.risk_level}) ·{' '}
          {hovered.author_name} · {hovered.commit_date.slice(0, 10)}
        </div>
      )}
    </div>
  );
}
