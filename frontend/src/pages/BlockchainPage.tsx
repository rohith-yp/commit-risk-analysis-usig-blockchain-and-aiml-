import React, { useCallback, useEffect, useState } from 'react';
import { api } from '../services/api';
import type { RepoAnalysisResponse } from '../types/api';

interface BlockchainStatus {
  connected: boolean;
  status: string;
  network_name: string;
  rpc_url: string;
  chain_id: number | null;
  latest_block_number: number | null;
  contract_address: string | null;
  deploy_tx_hash: string | null;
  record_count: number | null;
  note: string;
}

interface IntegrityReport {
  analysis_id: string;
  commit_sha: string;
  report_sha256: string;
  model_version: string;
  created_at: string;
  canonical_report: Record<string, unknown>;
  blockchain_tx_hash: string | null;
  block_number: number | null;
}

interface VerifyResult {
  analysis_id: string;
  commit_sha: string;
  status: string;
  recalculated_sha256: string;
  stored_sha256: string | null;
  onchain_sha256: string | null;
  commit_sha_matches: boolean | null;
  db_matches: boolean | null;
  onchain_matches: boolean | null;
  blockchain_tx_hash: string | null;
  block_number: number | null;
  explanation: string;
}

interface InspectResult {
  analysis_id: string;
  commit_sha: string;
  status: string;
  hash_algorithm: string;
  report_sha256: string;
  recalculated_sha256: string;
  db_matches: boolean;
  blockchain_tx_hash: string | null;
  block_number: number | null;
  plain_english_meaning: string;
  field_explanations: Record<string, string>;
  onchain: {
    connected: boolean;
    exists: boolean;
    commit_matches: boolean | null;
    digest_matches: boolean | null;
    stored_sha256: string | null;
    timestamp: number | null;
    contract_address: string | null;
  };
  decoded_report: Record<string, unknown>;
}

export function BlockchainPage({
  analysis,
  selectedSha,
  onExportPdf,
}: {
  analysis: RepoAnalysisResponse | null;
  selectedSha: string | null;
  onExportPdf?: () => void;
}) {
  const [status, setStatus] = useState<BlockchainStatus | null>(null);
  const [reports, setReports] = useState<IntegrityReport[]>([]);
  const [sha, setSha] = useState(selectedSha || '');
  const [verifyResult, setVerifyResult] = useState<VerifyResult | null>(null);
  const [inspectResult, setInspectResult] = useState<InspectResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const [st, reps] = await Promise.all([
        api.rawGet<BlockchainStatus>('/api/blockchain/status'),
        api.rawGet<IntegrityReport[]>('/api/integrity/reports'),
      ]);
      setStatus(st);
      setReports(reps);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load blockchain status');
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    if (selectedSha) setSha(selectedSha);
    else if (analysis?.commits[0]?.sha) setSha(analysis.commits[0].sha);
  }, [selectedSha, analysis]);

  const createReport = async () => {
    if (!analysis || !sha) return;
    setBusy(true);
    setError(null);
    setVerifyResult(null);
    try {
      const created = await api.rawPost<IntegrityReport>('/api/integrity/reports', {
        path: analysis.repo_root,
        sha,
        branch: analysis.branch_or_ref,
      });
      await refresh();
      const inspected = await api.rawGet<InspectResult>(`/api/integrity/reports/${encodeURIComponent(created.analysis_id)}/inspect`);
      setInspectResult(inspected);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to create report');
    } finally {
      setBusy(false);
    }
  };

  const registerOnChain = async (analysisId: string) => {
    setBusy(true);
    setError(null);
    try {
      await api.rawPost('/api/blockchain/register', { analysis_id: analysisId });
      await refresh();
      const inspected = await api.rawGet<InspectResult>(`/api/integrity/reports/${encodeURIComponent(analysisId)}/inspect`);
      setInspectResult(inspected);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Registration failed');
    } finally {
      setBusy(false);
    }
  };

  const verify = async (analysisId: string, tamper = false) => {
    setBusy(true);
    setError(null);
    try {
      let override: Record<string, unknown> | undefined;
      if (tamper) {
        const rep = reports.find((r) => r.analysis_id === analysisId);
        if (rep) {
          override = { ...rep.canonical_report, lines_added: Number(rep.canonical_report.lines_added || 0) + 1 };
        }
      }
      const res = await api.rawPost<VerifyResult>('/api/integrity/verify', {
        analysis_id: analysisId,
        report_override: override,
      });
      setVerifyResult(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Verification failed');
    } finally {
      setBusy(false);
    }
  };

  const inspectRecord = async (analysisId: string) => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.rawGet<InspectResult>(`/api/integrity/reports/${encodeURIComponent(analysisId)}/inspect`);
      setInspectResult(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to decode record');
    } finally {
      setBusy(false);
    }
  };

  const statusBadge = (s: string) => {
    if (s === 'VERIFIED') return 'badge-low';
    if (s === 'MISMATCH') return 'badge-high';
    return 'badge-medium';
  };

  return (
    <div>
      {error && <div className="alert alert-error">{error}</div>}

      <div className="card">
        <div className="card-header">
          <div>
            <h3 className="card-title">Local Hardhat Blockchain Node</h3>
            <p className="card-sub mono">{status?.rpc_url || 'http://127.0.0.1:8545'}</p>
          </div>
          <div className="row">
            <span className={`badge ${status?.connected ? 'badge-low' : 'badge-high'}`}>
              {status?.status || 'DISCONNECTED'}
            </span>
            <button className="btn btn-secondary btn-sm" onClick={refresh}>Refresh</button>
            {analysis && onExportPdf && (
              <button className="btn btn-primary btn-sm" onClick={onExportPdf}>Export Audit PDF</button>
            )}
          </div>
        </div>

        <div className="metrics-grid" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(175px, 1fr))' }}>
          <div className="metric-tile"><div className="k">Network</div><div className="v" style={{ fontSize: 13 }}>{status?.network_name || 'Local Hardhat Network'}</div></div>
          <div className="metric-tile"><div className="k">Chain ID</div><div className="v mono">{status?.chain_id ?? '—'}</div></div>
          <div className="metric-tile"><div className="k">Latest Block</div><div className="v mono">{status?.latest_block_number ?? '—'}</div></div>
          <div className="metric-tile"><div className="k">On-Chain Records</div><div className="v mono">{status?.record_count ?? '—'}</div></div>
          <div className="metric-tile" style={{ gridColumn: '1 / -1' }}>
            <div className="k">Deployed Contract Address</div>
            <div className="v mono wrap-anywhere" style={{ fontSize: 12 }}>{status?.contract_address || 'Not deployed / node stopped'}</div>
          </div>
        </div>

        {status?.deploy_tx_hash && (
          <p className="small muted mono wrap-anywhere" style={{ marginTop: 8 }}>Deploy Tx: {status.deploy_tx_hash}</p>
        )}
        <p className="small muted" style={{ marginTop: 6, marginBottom: 0 }}>{status?.note}</p>
      </div>

      {analysis && (
        <div className="card">
          <h3 className="card-title">Generate Canonical SHA-256 Integrity Report</h3>
          <p className="card-sub" style={{ marginBottom: 10 }}>
            Produces a deterministic canonical JSON report and 64-char SHA-256 fingerprint (no raw code or diffs are stored on-chain).
          </p>
          <div className="row">
            <select className="select" style={{ flex: 1, minWidth: 220 }} value={sha} onChange={(e) => setSha(e.target.value)}>
              {analysis.commits.map((c) => (
                <option key={c.sha} value={c.sha}>
                  {c.short_sha} — {c.message_subject.slice(0, 62)}
                </option>
              ))}
            </select>
            <button className="btn btn-primary" disabled={!sha || busy} onClick={createReport}>
              Generate SHA-256 Report
            </button>
          </div>
        </div>
      )}

      {verifyResult && (
        <div className={`alert ${verifyResult.status === 'VERIFIED' ? 'alert-ok' : verifyResult.status === 'MISMATCH' ? 'alert-error' : 'alert-warn'}`}>
          <div className="row" style={{ justifyContent: 'space-between', marginBottom: 4 }}>
            <strong>Integrity Result: <span className={`badge ${statusBadge(verifyResult.status)}`}>{verifyResult.status}</span></strong>
            <span className="mono small">{verifyResult.analysis_id}</span>
          </div>
          <div className="small">{verifyResult.explanation}</div>
          <div className="mono small wrap-anywhere" style={{ marginTop: 6 }}>
            <div>Recalculated SHA-256: {verifyResult.recalculated_sha256 || '—'}</div>
            <div>Stored DB SHA-256: {verifyResult.stored_sha256 || '—'}</div>
            <div>On-Chain SHA-256: {verifyResult.onchain_sha256 || '—'}</div>
          </div>
        </div>
      )}

      {inspectResult && (
        <div className="card" style={{ borderColor: '#93c5fd' }}>
          <div className="card-header">
            <div>
              <h3 className="card-title">Decoded Record Inspector — <span className="mono">{inspectResult.analysis_id}</span></h3>
              <p className="card-sub">{inspectResult.hash_algorithm}</p>
            </div>
            <div className="row">
              <span className={`badge ${statusBadge(inspectResult.status)}`}>{inspectResult.status}</span>
              <button className="btn btn-secondary btn-sm" onClick={() => setInspectResult(null)}>Close</button>
            </div>
          </div>

          <div className="alert alert-info" style={{ marginBottom: 12 }}>
            <strong>What this record means in plain English:</strong><br />
            {inspectResult.plain_english_meaning}
          </div>

          <div className="grid-2" style={{ marginBottom: 12 }}>
            <div className="metric-tile">
              <div className="k">SHA-256 Digest (what&apos;s stored on-chain)</div>
              <div className="v mono wrap-anywhere" style={{ fontSize: 11.5 }}>{inspectResult.report_sha256}</div>
              <div className="small muted" style={{ marginTop: 4 }}>{inspectResult.field_explanations.report_sha256}</div>
            </div>
            <div className="metric-tile">
              <div className="k">Git Commit SHA &amp; Chain Proof</div>
              <div className="v mono wrap-anywhere" style={{ fontSize: 11.5 }}>{inspectResult.commit_sha}</div>
              <div className="small muted" style={{ marginTop: 4 }}>
                Tx: <span className="mono wrap-anywhere">{inspectResult.blockchain_tx_hash || 'Not registered yet'}</span>
                {inspectResult.block_number !== null && ` · Block ${inspectResult.block_number}`}
              </div>
              <div className="small muted" style={{ marginTop: 2 }}>
                {inspectResult.onchain.timestamp
                  ? `Mined at: ${new Date(inspectResult.onchain.timestamp * 1000).toISOString()}`
                  : 'Register on-chain to anchor a block timestamp.'}
              </div>
            </div>
          </div>

          <h4 style={{ fontSize: 12.8, margin: '8px 0 6px' }}>Decoded Canonical Report Contents (Protected by SHA-256)</h4>
          <pre
            style={{
              background: '#0f172a',
              color: '#e2e8f0',
              padding: 12,
              borderRadius: 6,
              overflowX: 'auto',
              maxHeight: 320,
              overflowY: 'auto',
              fontFamily: 'var(--mono)',
              fontSize: 11.5,
              margin: 0,
            }}
          >
            {JSON.stringify(inspectResult.decoded_report, null, 2)}
          </pre>
        </div>
      )}

      <div className="card">
        <div className="card-header">
          <h3 className="card-title">Integrity Reports &amp; On-Chain Verification ({reports.length})</h3>
        </div>
        {reports.length === 0 ? (
          <div className="empty"><p>No canonical SHA-256 integrity reports generated yet.</p></div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Analysis ID</th>
                  <th>Commit SHA</th>
                  <th>SHA-256 Digest</th>
                  <th>Tx Hash / Block</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {reports.map((r) => (
                  <tr key={r.analysis_id}>
                    <td className="mono small">{r.analysis_id}</td>
                    <td className="mono small">{r.commit_sha.slice(0, 10)}</td>
                    <td className="mono small">{r.report_sha256.slice(0, 16)}...</td>
                    <td className="mono small">
                      {r.blockchain_tx_hash
                        ? `${r.blockchain_tx_hash.slice(0, 12)}... (blk ${r.block_number ?? '?'})`
                        : <span className="muted">Not registered</span>}
                    </td>
                    <td>
                      <div className="row" style={{ gap: 6 }}>
                        {!r.blockchain_tx_hash && (
                          <button className="btn btn-primary btn-sm" disabled={busy || !status?.connected} onClick={() => registerOnChain(r.analysis_id)}>
                            Register
                          </button>
                        )}
                        <button className="btn btn-secondary btn-sm" disabled={busy} onClick={() => inspectRecord(r.analysis_id)}>
                          Decode &amp; Inspect
                        </button>
                        <button className="btn btn-secondary btn-sm" disabled={busy} onClick={() => verify(r.analysis_id, false)}>
                          Verify
                        </button>
                        <button className="btn btn-danger btn-sm" disabled={busy} onClick={() => verify(r.analysis_id, true)} title="Test tamper detection by altering +1 line in memory">
                          Simulate Tamper
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
