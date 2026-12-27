import React, { useEffect, useState } from 'react';
import { api } from '../services/api';
import type { PageId, RepoAnalysisResponse } from '../types/api';

interface AiStatus {
  configured: boolean;
  provider: string;
  model: string;
  max_diff_bytes: number;
  consent_required: boolean;
}

interface AiExplanation {
  commit_sha: string;
  model_name: string;
  cached: boolean;
  redacted_secrets_count: number;
  diff_truncated: boolean;
  diff_bytes_sent: number;
  commit_summary: string;
  main_changes: string[];
  potential_impact: string;
  risk_indicators: string[];
  files_requiring_review: string[];
  suggested_commit_message: string;
  limitations_and_uncertainty: string;
}

export function AiExplanationPage({
  analysis,
  selectedSha,
  onNavigate,
}: {
  analysis: RepoAnalysisResponse | null;
  selectedSha: string | null;
  onNavigate: (page: PageId) => void;
}) {
  const [status, setStatus] = useState<AiStatus | null>(null);
  const [sha, setSha] = useState(selectedSha || '');
  const [consent, setConsent] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<AiExplanation | null>(null);

  useEffect(() => {
    api.rawGet<AiStatus>('/api/ai/status').then(setStatus).catch(() => setStatus(null));
  }, []);

  useEffect(() => {
    if (selectedSha) setSha(selectedSha);
    else if (analysis?.commits[0]?.sha) setSha(analysis.commits[0].sha);
  }, [selectedSha, analysis]);

  const handleExplain = async () => {
    if (!analysis || !sha) return;
    setLoading(true);
    setError(null);
    setResult(null);
    try {
      const res = await api.rawPost<AiExplanation>('/api/ai/explain', {
        path: analysis.repo_root,
        sha,
        branch: analysis.branch_or_ref,
        consent_external_processing: consent,
      });
      setResult(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Explanation failed');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div>
      {!analysis ? (
        <div className="card empty">
          <h3>No repository loaded</h3>
          <p>Analyze a local Git repository or clone a public GitHub URL first.</p>
          <button className="btn btn-primary" onClick={() => onNavigate('repository')}>
            Go to Repository Analysis
          </button>
        </div>
      ) : (
        <div className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">AI Commit Explanation (Groq)</h3>
              <p className="card-sub">
                Model: <code>{status?.model || 'openai/gpt-oss-120b'}</code> · Max diff:{' '}
                {Math.round((status?.max_diff_bytes || 24000) / 1024)} KB · Reads <code>GROQ_API_KEY</code> automatically from server <code>.env</code> · Secrets auto-redacted
              </p>
            </div>
            <span className={`badge ${status?.configured ? 'badge-low' : 'badge-info'}`}>
              {status?.configured ? 'SERVER .ENV READY' : 'WAITING FOR .ENV'}
            </span>
          </div>

          <div className="row" style={{ marginBottom: 12 }}>
            <select className="select" style={{ flex: 1, minWidth: 220 }} value={sha} onChange={(e) => setSha(e.target.value)}>
              {analysis.commits.map((c) => (
                <option key={c.sha} value={c.sha}>
                  {c.short_sha} — {c.message_subject.slice(0, 68)}
                </option>
              ))}
            </select>
            <button
              className="btn btn-primary"
              disabled={!consent || !sha || loading}
              onClick={handleExplain}
            >
              {loading ? 'Explaining...' : 'Explain Commit'}
            </button>
          </div>

          <label className="small" style={{ display: 'flex', gap: 8, alignItems: 'center', cursor: 'pointer' }}>
            <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
            <span>
              I consent to sending this commit&apos;s metadata and secret-redacted diff over HTTPS to Groq using the server&apos;s <code>.env</code> credentials.
            </span>
          </label>
        </div>
      )}

      {error && <div className="alert alert-error">{error}</div>}

      {result && (
        <div className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">Explanation for <span className="mono">{result.commit_sha.slice(0, 10)}</span></h3>
              <p className="card-sub">
                Model: {result.model_name} · Sent: {result.diff_bytes_sent} bytes · Redacted secrets:{' '}
                {result.redacted_secrets_count} {result.diff_truncated ? '· diff truncated' : ''}
              </p>
            </div>
            {result.cached && <span className="badge badge-info">cached</span>}
          </div>

          <h4 style={{ fontSize: 13, margin: '8px 0 4px' }}>Commit Summary</h4>
          <p>{result.commit_summary}</p>

          <h4 style={{ fontSize: 13, margin: '10px 0 4px' }}>Suggested Commit Message</h4>
          <pre style={{ background: '#f8fafc', border: '1px solid #e2e8f0', padding: 10, borderRadius: 6, fontFamily: 'var(--mono)', fontSize: 12, overflowX: 'auto' }}>
            {result.suggested_commit_message}
          </pre>

          <div className="grid-2">
            <div>
              <h4 style={{ fontSize: 13, margin: '10px 0 4px' }}>Main Changes</h4>
              <ul className="small">{result.main_changes.map((x, i) => <li key={i}>{x}</li>)}</ul>
            </div>
            <div>
              <h4 style={{ fontSize: 13, margin: '10px 0 4px' }}>Files Requiring Review</h4>
              <ul className="small mono wrap-anywhere">{result.files_requiring_review.map((x, i) => <li key={i}>{x}</li>)}</ul>
            </div>
          </div>

          <h4 style={{ fontSize: 13, margin: '10px 0 4px' }}>Potential Impact</h4>
          <p className="small">{result.potential_impact}</p>

          <h4 style={{ fontSize: 13, margin: '10px 0 4px' }}>Risk Indicators</h4>
          <ul className="small">{result.risk_indicators.map((x, i) => <li key={i}>{x}</li>)}</ul>

          <div className="alert alert-info" style={{ marginTop: 10, marginBottom: 0 }}>
            <strong>Limitations &amp; Uncertainty:</strong> {result.limitations_and_uncertainty}
          </div>
        </div>
      )}
    </div>
  );
}
