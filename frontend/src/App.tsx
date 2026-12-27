import React, { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  Clock,
  Download,
  Flame,
  FolderGit2,
  GitCommit,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  Settings,
  ShieldCheck,
  Sparkles,
  Users,
  type LucideIcon,
} from 'lucide-react';
import { api } from './services/api';
import type { AnalysisRunSummary, HealthResponse, PageId, RepoAnalysisResponse } from './types/api';
import { LandingPage } from './pages/LandingPage';
import { OverviewPage } from './pages/OverviewPage';
import { RepositoryPage } from './pages/RepositoryPage';
import { CommitsPage } from './pages/CommitsPage';
import { HotspotsPage } from './pages/HotspotsPage';
import { ContributorsPage } from './pages/ContributorsPage';
import { AiExplanationPage } from './pages/AiExplanationPage';
import { TimelinePage } from './pages/TimelinePage';
import { BlockchainPage } from './pages/BlockchainPage';
import { HistoryPage } from './pages/HistoryPage';
import { SettingsPage } from './pages/SettingsPage';

const NAV_ITEMS: Array<{ id: PageId; label: string; icon: LucideIcon }> = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'repository', label: 'Repository Analysis', icon: FolderGit2 },
  { id: 'commits', label: 'Commit Risk Analysis', icon: GitCommit },
  { id: 'hotspots', label: 'File Hotspots', icon: Flame },
  { id: 'contributors', label: 'Contributor Intelligence', icon: Users },
  { id: 'ai', label: 'AI Commit Explanation', icon: Sparkles },
  { id: 'timeline', label: 'Risk Timeline', icon: Activity },
  { id: 'blockchain', label: 'Blockchain Verification', icon: ShieldCheck },
  { id: 'history', label: 'Analysis History', icon: History },
  { id: 'settings', label: 'Settings', icon: Settings },
];

const LAST_REPO_KEY = 'jit_intel_last_repo';
const DEMO_USER_KEY = 'commithub_demo_user';

interface DemoUser {
  name: string;
  email: string;
}

function readLastRepo(): { path: string; branch?: string } | null {
  try {
    const raw = localStorage.getItem(LAST_REPO_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    return parsed?.path ? { path: String(parsed.path), branch: parsed.branch ? String(parsed.branch) : undefined } : null;
  } catch {
    return null;
  }
}

function saveLastRepo(path: string, branch?: string): void {
  try {
    localStorage.setItem(LAST_REPO_KEY, JSON.stringify({ path, branch }));
  } catch {
    // ignore storage errors
  }
}

function readDemoUser(): DemoUser | null {
  try {
    const raw = sessionStorage.getItem(DEMO_USER_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    return parsed?.name ? { name: String(parsed.name), email: String(parsed.email || '') } : null;
  } catch {
    return null;
  }
}

export function App() {
  const [demoUser, setDemoUser] = useState<DemoUser | null>(() => readDemoUser());
  const [page, setPage] = useState<PageId>('overview');
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [repoPath, setRepoPath] = useState(() => readLastRepo()?.path || '');
  const [analysis, setAnalysis] = useState<RepoAnalysisResponse | null>(null);
  const [restoring, setRestoring] = useState(false);
  const [selectedSha, setSelectedSha] = useState<string | null>(null);
  const [historyRuns, setHistoryRuns] = useState<AnalysisRunSummary[]>([]);
  const [exportingPdf, setExportingPdf] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);

  const loadHistory = useCallback(async () => {
    try {
      const runs = await api.historyRuns(50);
      setHistoryRuns(runs);
      return runs;
    } catch {
      return [];
    }
  }, []);

  const restoreRepository = useCallback(async (runs: AnalysisRunSummary[]) => {
    const saved = readLastRepo();
    const targetPath = saved?.path || runs[0]?.repo_root || '';
    if (!targetPath) return;
    setRepoPath(targetPath);
    setRestoring(true);
    try {
      const res = await api.analyzeRepo({
        path: targetPath,
        branch: saved?.branch || undefined,
        max_commits: 200,
        refresh: false,
      });
      setAnalysis(res);
      setSelectedSha(res.commits[0]?.sha || null);
      saveLastRepo(res.repo_root, res.branch_or_ref);
    } catch {
      // repo may have been moved/deleted
    } finally {
      setRestoring(false);
    }
  }, []);

  useEffect(() => {
    api
      .health()
      .then(async (h) => {
        setHealth(h);
        const runs = await loadHistory();
        await restoreRepository(runs);
      })
      .catch(() => setHealth(null));
  }, [loadHistory, restoreRepository]);

  const handleLogin = (user: DemoUser) => {
    setDemoUser(user);
    try {
      sessionStorage.setItem(DEMO_USER_KEY, JSON.stringify(user));
    } catch {
      // ignore
    }
  };

  const handleLogout = () => {
    setDemoUser(null);
    try {
      sessionStorage.removeItem(DEMO_USER_KEY);
    } catch {
      // ignore
    }
  };

  const handleAnalyzed = (res: RepoAnalysisResponse) => {
    setAnalysis(res);
    setRepoPath(res.repo_root);
    setSelectedSha(res.commits[0]?.sha || null);
    saveLastRepo(res.repo_root, res.branch_or_ref);
    void loadHistory();
  };

  const handleLoadFromHistory = async (path: string, branch?: string) => {
    setRepoPath(path);
    setRestoring(true);
    try {
      const res = await api.analyzeRepo({ path, branch, max_commits: 200, refresh: false });
      handleAnalyzed(res);
      setPage('overview');
    } finally {
      setRestoring(false);
    }
  };

  const handleExportPdf = async () => {
    if (!analysis) return;
    setExportingPdf(true);
    setExportError(null);
    try {
      const { blob, filename } = await api.downloadAuditPdf(
        analysis.repo_root,
        analysis.branch_or_ref,
        Math.min(analysis.commits_analyzed || 100, 200),
      );
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (e) {
      setExportError(e instanceof Error ? e.message : 'PDF export failed');
    } finally {
      setExportingPdf(false);
    }
  };

  const handleSelectCommit = (sha: string) => {
    setSelectedSha(sha);
    setPage('commits');
  };

  const navigate = (next: PageId) => {
    setPage(next);
    setSidebarOpen(false);
  };

  if (!demoUser) {
    return <LandingPage health={health} onLogin={handleLogin} />;
  }

  const activeTitle = NAV_ITEMS.find((n) => n.id === page)?.label || 'Overview';

  return (
    <div className="layout">
      <aside className={`sidebar ${sidebarOpen ? 'open' : ''}`}>
        <div className="brand">
          <div className="brand-row">
            <span className="brand-mark">CH</span>
            <div className="brand-title">CommitHub</div>
          </div>
          <div className="brand-sub">Risk, Attribution &amp; Integrity</div>
        </div>
        <nav>
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                className={`nav-item ${page === item.id ? 'active' : ''}`}
                onClick={() => navigate(item.id)}
              >
                <Icon size={16} />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>
        <div className="sidebar-footer">
          <div style={{ color: '#e2e8f0', fontWeight: 600, marginBottom: 4 }}>{demoUser.name}</div>
          <div>
            <span className={`status-dot ${health ? 'dot-ok' : 'dot-off'}`} />
            {health ? 'API Connected' : 'API Disconnected'}
          </div>
          {health && <div className="mono" style={{ fontSize: 10.5, marginTop: 2 }}>Model: {health.model_version}</div>}
          <div style={{ marginTop: 6, display: 'flex', alignItems: 'center', gap: 5 }}>
            <Clock size={12} /> Local-first platform
          </div>
          <button className="btn btn-sm btn-ghost-dark" onClick={handleLogout}>
            <LogOut size={13} /> Sign out
          </button>
        </div>
      </aside>

      <div className="main">
        <header className="topbar">
          <div className="row">
            <button
              className="btn btn-secondary btn-sm mobile-toggle"
              onClick={() => setSidebarOpen((v) => !v)}
              aria-label="Toggle menu"
            >
              <Menu size={16} />
            </button>
            <span className="topbar-title">{activeTitle}</span>
          </div>
          <div className="topbar-meta">
            {analysis && (
              <>
                <span className="badge badge-info repo-pill" title={analysis.repo_name}>
                  {analysis.repo_name}
                </span>
                <span className="mono small">{analysis.branch_or_ref}</span>
                <button
                  className="btn btn-secondary btn-sm"
                  disabled={exportingPdf}
                  onClick={handleExportPdf}
                  title="Download complete CommitHub Audit PDF"
                >
                  <Download size={13} /> {exportingPdf ? 'Generating...' : 'Export Audit PDF'}
                </button>
              </>
            )}
            <span className={`badge ${health ? 'badge-low' : 'badge-high'}`}>
              {health ? `Model ${health.model_version}` : 'Offline'}
            </span>
          </div>
        </header>

        <main className="content">
          {exportError && <div className="alert alert-error">{exportError}</div>}
          {restoring && (
            <div className="alert alert-info">Loading last analyzed repository into CommitHub...</div>
          )}
          {page === 'overview' && (
            <OverviewPage
              analysis={analysis}
              health={health}
              historyRuns={historyRuns}
              onNavigate={navigate}
              onSelectCommit={handleSelectCommit}
            />
          )}
          {page === 'repository' && (
            <RepositoryPage
              repoPath={repoPath}
              setRepoPath={setRepoPath}
              onAnalyzed={handleAnalyzed}
            />
          )}
          {page === 'commits' && (
            <CommitsPage
              analysis={analysis}
              selectedSha={selectedSha}
              onSelectSha={setSelectedSha}
            />
          )}
          {page === 'hotspots' && <HotspotsPage analysis={analysis} />}
          {page === 'contributors' && (
            <ContributorsPage analysis={analysis} onSelectCommit={handleSelectCommit} />
          )}
          {page === 'ai' && (
            <AiExplanationPage
              analysis={analysis}
              selectedSha={selectedSha}
              onNavigate={navigate}
            />
          )}
          {page === 'timeline' && (
            <TimelinePage analysis={analysis} onSelectCommit={handleSelectCommit} />
          )}
          {page === 'blockchain' && (
            <BlockchainPage
              analysis={analysis}
              selectedSha={selectedSha}
              onExportPdf={handleExportPdf}
            />
          )}
          {page === 'history' && (
            <HistoryPage
              runs={historyRuns}
              onRefresh={loadHistory}
              onLoadRun={handleLoadFromHistory}
            />
          )}
          {page === 'settings' && <SettingsPage onHealthChange={setHealth} />}
        </main>
      </div>
    </div>
  );
}
