import React, { useEffect, useState } from 'react';
import { api } from '../services/api';
import type { RepoAnalysisResponse, RepoValidationResponse } from '../types/api';

function isRemoteGitUrl(input: string): boolean {
  return /^(https?|git|ssh):\/\/|^git@[^:]+:/i.test(input.trim());
}

export function RepositoryPage({
  repoPath,
  setRepoPath,
  onAnalyzed,
}: {
  repoPath: string;
  setRepoPath: (p: string) => void;
  onAnalyzed: (res: RepoAnalysisResponse) => void;
}) {
  const [validation, setValidation] = useState<RepoValidationResponse | null>(null);
  const [clonedList, setClonedList] = useState<Array<{ name: string; local_path: string; current_branch: string | null }>>([]);
  const [branch, setBranch] = useState('');
  const [maxCommits, setMaxCommits] = useState(200);
  const [cloneDepth, setCloneDepth] = useState<string>('500');
  const [loading, setLoading] = useState<'validate' | 'clone' | 'analyze' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const remoteInput = isRemoteGitUrl(repoPath);

  const refreshCloned = () => {
    api.clonedRepos().then(setClonedList).catch(() => setClonedList([]));
  };

  useEffect(() => {
    refreshCloned();
  }, []);

  const handleValidate = async () => {
    setError(null);
    setSuccess(null);
    if (remoteInput) {
      setValidation(null);
      setError('Remote HTTPS URL detected. Click "Clone & Analyze" to explicitly clone it into data/cloned_repos/.');
      return;
    }
    setLoading('validate');
    try {
      const res = await api.validateRepo(repoPath);
      setValidation(res);
      setBranch(res.current_branch && res.current_branch !== 'DETACHED' ? res.current_branch : '');
      setSuccess(`Valid Git repository: ${res.name} (${res.total_commit_count} commits).`);
    } catch (e) {
      setValidation(null);
      setError(e instanceof Error ? e.message : 'Validation failed');
    } finally {
      setLoading(null);
    }
  };

  const handleCloneAndAnalyze = async () => {
    setError(null);
    setSuccess(null);
    setLoading('clone');
    try {
      const depthVal = cloneDepth === 'full' ? null : Number(cloneDepth);
      const cloned = await api.cloneRepo(repoPath.trim(), false, depthVal);
      setRepoPath(cloned.local_path);
      refreshCloned();
      setLoading('analyze');
      const res = await api.analyzeRepo({
        path: cloned.local_path,
        max_commits: maxCommits,
        refresh: false,
      });
      onAnalyzed(res);
      const sec = res.scan_time_ms != null ? ` in ${(res.scan_time_ms / 1000).toFixed(2)}s` : '';
      setSuccess(
        `${cloned.already_existed ? 'Reused local clone' : 'Fast-cloned'} ${cloned.name} → analyzed ${res.commits_analyzed} commits${sec}` +
          ` (${res.high_risk_count} high, ${res.medium_risk_count} medium, ${res.low_risk_count} low)` +
          (res.analysis_id ? ` · Saved run ${res.analysis_id}` : '') +
          (res.analysis_cached ? ' · cache hit' : ''),
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Clone or analysis failed');
    } finally {
      setLoading(null);
    }
  };

  const handleAnalyze = async (refresh = false) => {
    if (remoteInput) {
      await handleCloneAndAnalyze();
      return;
    }
    setError(null);
    setSuccess(null);
    setLoading('analyze');
    try {
      const res = await api.analyzeRepo({
        path: repoPath,
        branch: branch || undefined,
        max_commits: maxCommits,
        refresh,
      });
      onAnalyzed(res);
      const sec = res.scan_time_ms != null ? ` in ${(res.scan_time_ms / 1000).toFixed(2)}s` : '';
      setSuccess(
        `Analyzed ${res.commits_analyzed} commits${sec} (${res.high_risk_count} high, ${res.medium_risk_count} medium, ${res.low_risk_count} low)` +
          (res.analysis_id ? ` · Saved run ${res.analysis_id}` : '') +
          (res.analysis_cached ? ' · cache hit' : ''),
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Analysis failed');
    } finally {
      setLoading(null);
    }
  };

  return (
    <div>
      <div className="card">
        <h3 className="card-title">Select Local Repository or Clone Public HTTPS Repo</h3>
        <p className="card-sub" style={{ marginBottom: 12 }}>
          Enter a local Git path (e.g. <code>C:\path\to\repo</code>) <strong>or</strong> a public GitHub/GitLab/Bitbucket
          HTTPS URL (explicitly cloned into <code>data/cloned_repos/</code> only when you click <strong>Clone &amp; Analyze</strong>).
          Hooks and scripts are always disabled.
        </p>

        <div className="row" style={{ marginBottom: 12 }}>
          <input
            className="input input-wide"
            value={repoPath}
            onChange={(e) => setRepoPath(e.target.value)}
            placeholder="C:\path\to\git-repo  or  https://github.com/owner/repo.git"
          />
          {!remoteInput && (
            <button
              className="btn btn-secondary"
              disabled={!repoPath.trim() || loading !== null}
              onClick={handleValidate}
            >
              {loading === 'validate' ? 'Validating...' : 'Validate'}
            </button>
          )}
          <button
            className="btn btn-primary"
            disabled={!repoPath.trim() || loading !== null}
            onClick={() => handleAnalyze(false)}
          >
            {loading === 'clone'
              ? 'Cloning...'
              : loading === 'analyze'
                ? 'Analyzing...'
                : remoteInput
                  ? 'Clone & Analyze'
                  : 'Analyze Repository'}
          </button>
          {!remoteInput && (
            <button
              className="btn btn-secondary"
              disabled={!repoPath.trim() || loading !== null}
              onClick={() => handleAnalyze(true)}
              title="Bypass cached history index"
            >
              Refresh
            </button>
          )}
        </div>

        <div className="row">
          <label className="small muted">
            Branch / Ref:{' '}
            <select
              className="select"
              value={branch}
              onChange={(e) => setBranch(e.target.value)}
              disabled={!validation || validation.branches.length === 0}
            >
              <option value="">HEAD (current)</option>
              {validation?.branches.map((b) => (
                <option key={`${b.is_remote}-${b.name}`} value={b.name}>
                  {b.name} {b.is_current ? '(current)' : ''}
                </option>
              ))}
            </select>
          </label>
          <label className="small muted">
            Max commits:{' '}
            <select
              className="select"
              value={maxCommits}
              onChange={(e) => setMaxCommits(Number(e.target.value))}
            >
              {[25, 50, 100, 200, 500, 1000].map((n) => (
                <option key={n} value={n}>{n}</option>
              ))}
            </select>
          </label>
          {remoteInput && (
            <label className="small muted">
              Clone depth:{' '}
              <select
                className="select"
                value={cloneDepth}
                onChange={(e) => setCloneDepth(e.target.value)}
                title="Shallow + blobless + no-checkout clone keeps even huge repos fast"
              >
                <option value="200">200 (fastest)</option>
                <option value="500">500 (recommended)</option>
                <option value="1000">1000</option>
                <option value="full">Full history (slow for huge repos)</option>
              </select>
            </label>
          )}
        </div>

        {remoteInput && !error && !success && (
          <div className="alert alert-info" style={{ marginTop: 12, marginBottom: 0 }}>
            Remote HTTPS URL detected. Nothing is cloned automatically — click <strong>Clone &amp; Analyze</strong> to clone it locally and inspect its commits.
          </div>
        )}
      </div>

      {clonedList.length > 0 && (
        <div className="card">
          <h3 className="card-title" style={{ marginBottom: 8 }}>Previously Cloned Repositories</h3>
          <div className="row">
            {clonedList.map((item) => (
              <button
                key={item.local_path}
                className="btn btn-secondary btn-sm"
                onClick={() => setRepoPath(item.local_path)}
              >
                {item.name} ({item.current_branch || 'HEAD'})
              </button>
            ))}
          </div>
        </div>
      )}

      {error && <div className="alert alert-error">{error}</div>}
      {success && <div className="alert alert-ok">{success}</div>}

      {validation && (
        <div className="card">
          <h3 className="card-title">Repository Metadata</h3>
          <div className="metrics-grid" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(190px, 1fr))' }}>
            <div className="metric-tile"><div className="k">Name</div><div className="v">{validation.name}</div></div>
            <div className="metric-tile"><div className="k">Current Branch</div><div className="v">{validation.current_branch || 'Empty'}</div></div>
            <div className="metric-tile"><div className="k">Total Commits</div><div className="v">{validation.total_commit_count}</div></div>
            <div className="metric-tile"><div className="k">Branches</div><div className="v">{validation.branch_count}</div></div>
            <div className="metric-tile"><div className="k">HEAD SHA</div><div className="v mono">{validation.head_sha?.slice(0, 10) || '—'}</div></div>
          </div>

          <h4 style={{ margin: '16px 0 8px', fontSize: 13 }}>Branches</h4>
          {validation.branches.length === 0 ? (
            <p className="muted small">Empty repository (no branches yet).</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead><tr><th>Name</th><th>Type</th><th>Commit</th></tr></thead>
                <tbody>
                  {validation.branches.map((b) => (
                    <tr key={`${b.is_remote}-${b.name}`}>
                      <td className="mono small">
                        {b.name} {b.is_current && <span className="badge badge-low">current</span>}
                      </td>
                      <td className="small">{b.is_remote ? 'remote' : 'local'}</td>
                      <td className="mono small muted">{b.commit_sha?.slice(0, 10) || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
