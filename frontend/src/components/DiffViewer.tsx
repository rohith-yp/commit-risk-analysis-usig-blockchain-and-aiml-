import React from 'react';

export function DiffViewer({
  diff,
  truncated,
  totalBytes,
}: {
  diff: string;
  truncated?: boolean;
  totalBytes?: number;
}) {
  if (!diff.trim()) {
    return <div className="muted small">No textual diff content available for this commit.</div>;
  }
  const lines = diff.split(/\r?\n/);
  return (
    <div>
      {truncated && (
        <div className="alert alert-warn">
          Diff truncated for safety/performance ({Math.round((totalBytes || 0) / 1024)} KB total).
        </div>
      )}
      <div className="diff-box">
        {lines.map((line, i) => {
          let cls = 'diff-line';
          if (line.startsWith('+++') || line.startsWith('---') || line.startsWith('diff --git') || line.startsWith('index ')) {
            cls += ' diff-meta';
          } else if (line.startsWith('@@')) {
            cls += ' diff-hunk';
          } else if (line.startsWith('+')) {
            cls += ' diff-add';
          } else if (line.startsWith('-')) {
            cls += ' diff-del';
          }
          return (
            <div key={i} className={cls}>
              {line || ' '}
            </div>
          );
        })}
      </div>
    </div>
  );
}
