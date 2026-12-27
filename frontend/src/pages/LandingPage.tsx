import React, { useState } from 'react';
import {
  Activity,
  ArrowRight,
  CheckCircle2,
  Cpu,
  Download,
  FileWarning,
  GitBranch,
  GitCommit,
  Lock,
  ShieldCheck,
  Sparkles,
  Terminal,
  Users,
  X,
} from 'lucide-react';
import type { HealthResponse } from '../types/api';

const PREVIEW_SCENARIOS = [
  {
    id: 'safe',
    label: 'Config Tweak',
    sha: '9cc1fa6',
    msg: 'chore(api): update default endpoint URL',
    author: 'alex@example.org',
    score: 10.3,
    level: 'low' as const,
    churn: '+1 / -1',
    files: '1 file · 1 subsystem',
    ent: '0.00',
    aexp: '42',
    hash: '58fe2d81b4105d7d1a35aaab83b14b0437e63fa21eef4168144be396d1f26f7a',
    indicators: ['Low churn & single-file scope', 'Experienced author in subsystem'],
    diff: [
      { t: 'm', v: 'diff --git a/vscode-extension/package.json b/vscode-extension/package.json' },
      { t: 'h', v: '@@ -48,3 +48,3 @@' },
      { t: 'd', v: '-  "default": "https://old-host.example.io"' },
      { t: 'a', v: '+  "default": "https://new-host.example.io"' },
    ],
  },
  {
    id: 'medium',
    label: 'Feature PR',
    sha: '4e7df50',
    msg: 'feat(metrics): adjust entropy and history window',
    author: 'sam@example.org',
    score: 58.4,
    level: 'medium' as const,
    churn: '+148 / -36',
    files: '5 files · 2 subsystems',
    ent: '1.84',
    aexp: '14',
    hash: 'bf9d841f7722fd8e7126973198c6140d3bbca5f327f0b69555692d261a6af881',
    indicators: ['Elevated change entropy (1.84)', 'Spans 2 top-level subsystems'],
    diff: [
      { t: 'm', v: 'diff --git a/app/services/risk.py b/app/services/risk.py' },
      { t: 'h', v: '@@ -22,4 +22,7 @@' },
      { t: 'd', v: '-  window_days = 14' },
      { t: 'a', v: '+  window_days = 30' },
      { t: 'a', v: '+  include_subsystem_spread = True' },
    ],
  },
  {
    id: 'high',
    label: 'Cross-Subsystem Spike',
    sha: 'c8f29a1',
    msg: 'refactor: rewrite billing, auth & storage layers',
    author: 'newbie@example.org',
    score: 90.6,
    level: 'high' as const,
    churn: '+1,240 / -412',
    files: '24 files · 4 subsystems',
    ent: '3.52',
    aexp: '2',
    hash: '8129f873c1c516fd5b0f651a9ac9b5db032581328cb464735964cbfdfbe929c0',
    indicators: ['Very large churn (1,652 lines)', '4 subsystems · high entropy (3.52)', 'Anomaly: unfamiliar hotspot edits'],
    diff: [
      { t: 'm', v: 'diff --git a/auth/session.py b/auth/session.py' },
      { t: 'h', v: '@@ -10,5 +10,9 @@' },
      { t: 'd', v: '-  verify_token_strict(tok)' },
      { t: 'a', v: '+  verify_token_legacy_fallback(tok)' },
      { t: 'a', v: '+  sync_billing_ledger(user_id)' },
    ],
  },
];

const PIPELINE = [
  {
    id: 'git',
    num: '01',
    title: 'Git Inspection',
    icon: GitBranch,
    tech: 'subprocess · --no-checkout · hooks disabled',
    desc: 'Safely inspects local paths or fast-clones public GitHub/GitLab/Bitbucket repos into data/cloned_repos/. Extracts commits, merges, renames, binary flags, and diffs with zero script execution.',
    endpoint: 'POST /api/repositories/clone · /analyze',
  },
  {
    id: 'ml',
    num: '02',
    title: 'ONNX Risk Scoring',
    icon: Cpu,
    tech: 'PyTorch DeepMLP → ONNX Runtime (CPU)',
    desc: 'Computes 12 ApacheJIT-calibrated structural metrics, engineers 17 features, and runs local ONNX inference verified by SHA-256 startup digest. Flags risky commits as review hints (~0.34 precision).',
    endpoint: 'POST /predict · GET /api/commits',
  },
  {
    id: 'contrib',
    num: '03',
    title: 'Anomaly Engine',
    icon: Users,
    tech: '.mailmap · Robust Z-Score (MAD) · IQR',
    desc: 'Unifies contributor aliases, builds historical churn/subsystem baselines, and surfaces statistical deviations (large commits, new subsystems, cadence spikes, unfamiliar hotspot edits).',
    endpoint: 'GET /api/contributors · /anomalies',
  },
  {
    id: 'ai',
    num: '04',
    title: 'Groq AI Explainer',
    icon: Sparkles,
    tech: 'Server .env · Regex Secret Redaction · Cache',
    desc: 'Reads GROQ_API_KEY silently from server .env. Requires explicit consent, scrubs detected tokens/passwords before sending, caches summaries in SQLite, and suggests clear commit messages.',
    endpoint: 'POST /api/ai/explain',
  },
  {
    id: 'chain',
    num: '05',
    title: 'Hardhat + SHA-256',
    icon: ShieldCheck,
    tech: 'Solidity 0.8.28 · ethers v6 · Chain 31337',
    desc: 'Canonicalizes reports into deterministic JSON bytes, generates a 64-char SHA-256 digest, registers it on a real local Ethereum node, lets you decode/inspect the report, and catches 1-char tampering.',
    endpoint: 'POST /api/blockchain/register · /verify',
  },
  {
    id: 'pdf',
    num: '06',
    title: 'Audit PDF Export',
    icon: Download,
    tech: 'Headless Chromium · Real %PDF Output',
    desc: 'Exports a structured PDF audit containing risk distribution, ranked hotspots, contributor anomalies, actionable "What Needs to Change" recommendations, and blockchain integrity hashes.',
    endpoint: 'GET /api/reports/audit-pdf',
  },
];

const PROBLEMS = [
  {
    num: '01',
    icon: FileWarning,
    title: 'Silent regressions slip past review',
    body: 'Massive multi-subsystem commits bury risky edits under formatting noise, causing review fatigue and post-deploy failures.',
  },
  {
    num: '02',
    icon: Activity,
    title: 'No ownership or churn visibility',
    body: 'Raw git log hides which files repeatedly churn, which contributors deviate from their norm, and where hotspots concentrate.',
  },
  {
    num: '03',
    icon: Terminal,
    title: 'Cryptic diffs & vague messages',
    body: 'Messages like "quick fix" force teams to reverse-engineer patches months later without risk context or clear summaries.',
  },
  {
    num: '04',
    icon: Lock,
    title: 'No tamper-evident audit trail',
    body: 'Static spreadsheets and screenshots can be edited anytime — leaving zero cryptographic proof that a report stayed intact.',
  },
];

export function LandingPage({
  health,
  onLogin,
}: {
  health: HealthResponse | null;
  onLogin: (user: { name: string; email: string }) => void;
}) {
  const [scenarioId, setScenarioId] = useState<string>('high');
  const [pipeId, setPipeId] = useState('ml');
  const [loginOpen, setLoginOpen] = useState(false);
  const [demoName, setDemoName] = useState('Demo Engineer');
  const [demoEmail, setDemoEmail] = useState('demo@commithub.local');

  const scenario = PREVIEW_SCENARIOS.find((s) => s.id === scenarioId) || PREVIEW_SCENARIOS[2];
  const pipe = PIPELINE.find((p) => p.id === pipeId) || PIPELINE[1];
  const PipeIcon = pipe.icon;

  const enterDemo = (e?: React.FormEvent) => {
    e?.preventDefault();
    onLogin({
      name: demoName.trim() || 'Demo Engineer',
      email: demoEmail.trim() || 'demo@commithub.local',
    });
  };

  return (
    <div className="ch-page">
      {/* Sticky Top Navbar */}
      <header className="ch-nav">
        <div className="ch-nav-inner">
          <div className="brand-row">
            <span className="ch-logo">CH</span>
            <div>
              <div className="ch-brand-name">CommitHub</div>
              <div className="ch-brand-tag">Commit Risk · Attribution · Integrity</div>
            </div>
          </div>

          <nav className="ch-nav-links">
            <a href="#problem">Problem</a>
            <a href="#pipeline">How It Works</a>
            <a href="#demo">Demo Access</a>
          </nav>

          <div className="row" style={{ gap: 10 }}>
            <span className={`ch-status-pill ${health ? 'ok' : 'off'}`}>
              <span className={`ch-pulse ${health ? 'ok' : 'off'}`} />
              {health ? `Model ${health.model_version}` : 'API Offline'}
            </span>
            <button type="button" className="ch-btn ch-btn-outline" onClick={() => setLoginOpen(true)}>
              Demo Login
            </button>
          </div>
        </div>
      </header>

      {/* Hero Section */}
      <section className="ch-hero">
        <div className="ch-hero-grid" />
        <div className="ch-hero-inner">
          <div className="ch-hero-copy">
            <div className="ch-eyebrow">
              <GitCommit size={13} /> Local-First Git Repository Intelligence
            </div>
            <h1 className="ch-h1">
              Know which commit breaks production — <span className="ch-accent-text">before it merges.</span>
            </h1>
            <p className="ch-lead">
              CommitHub turns any local Git repository or public GitHub URL into calibrated defect-risk scores,
              file hotspot maps, contributor anomaly signals, redacted AI diff explanations, Hardhat-backed SHA-256
              integrity proofs, and downloadable Audit PDFs.
            </p>

            <div className="ch-hero-actions">
              <button type="button" className="ch-btn ch-btn-primary" onClick={() => enterDemo()}>
                Launch Demo Workspace <ArrowRight size={15} />
              </button>
              <button type="button" className="ch-btn ch-btn-ghost" onClick={() => setLoginOpen(true)}>
                Customize Demo User
              </button>
            </div>

            <div className="ch-trust-row">
              <span><CheckCircle2 size={13} /> 100% local ONNX inference</span>
              <span><CheckCircle2 size={13} /> Real Hardhat 3 blockchain</span>
              <span><CheckCircle2 size={13} /> No source code sent without consent</span>
            </div>
          </div>

          {/* Interactive Live Preview Workbench */}
          <div className="ch-preview">
            <div className="ch-preview-top">
              <div className="ch-dots">
                <span /><span /><span />
              </div>
              <span className="ch-preview-title">commithub · interactive example preview</span>
              <span className="ch-preview-tag">SIMULATED</span>
            </div>

            <div className="ch-scenario-tabs">
              {PREVIEW_SCENARIOS.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  className={`ch-scen-btn ${scenarioId === s.id ? `active ${s.level}` : ''}`}
                  onClick={() => setScenarioId(s.id)}
                >
                  {s.label}
                </button>
              ))}
            </div>

            <div className="ch-preview-body">
              <div className="ch-score-row">
                <div>
                  <div className="ch-mono-sm">
                    <span className="ch-sha">{scenario.sha}</span> · {scenario.author}
                  </div>
                  <div className="ch-commit-msg">{scenario.msg}</div>
                </div>
                <div className={`ch-score-box ${scenario.level}`}>
                  <div className="ch-score-num">{scenario.score.toFixed(1)}%</div>
                  <div className="ch-score-lvl">{scenario.level.toUpperCase()} RISK</div>
                </div>
              </div>

              <div className="ch-meter">
                <div
                  className={`ch-meter-fill ${scenario.level}`}
                  style={{ width: `${Math.min(100, scenario.score)}%` }}
                />
                <div className="ch-meter-thresh" style={{ left: '50%' }} title="Threshold 50%" />
              </div>

              <div className="ch-stat-strip">
                <div><span>Churn</span><strong>{scenario.churn}</strong></div>
                <div><span>Scope</span><strong>{scenario.files}</strong></div>
                <div><span>Entropy</span><strong>{scenario.ent}</strong></div>
                <div><span>Author Exp</span><strong>{scenario.aexp} commits</strong></div>
              </div>

              <div className="ch-diff-mini">
                {scenario.diff.map((ln, idx) => (
                  <div key={idx} className={`ch-dline ch-d-${ln.t}`}>{ln.v}</div>
                ))}
              </div>

              <ul className="ch-ind-list">
                {scenario.indicators.map((ind) => (
                  <li key={ind}>{ind}</li>
                ))}
              </ul>

              <div className="ch-hash-bar">
                <ShieldCheck size={13} />
                <span className="ch-hash-label">SHA-256</span>
                <span className="ch-hash-val">{scenario.hash.slice(0, 32)}...</span>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Problem Section */}
      <section id="problem" className="ch-section">
        <div className="ch-section-inner">
          <div className="ch-section-head">
            <span className="ch-kicker">THE PROBLEM</span>
            <h2>Why raw Git history isn&apos;t enough for safe releases</h2>
          </div>
          <div className="ch-problem-grid">
            {PROBLEMS.map((p) => {
              const Icon = p.icon;
              return (
                <div key={p.num} className="ch-pcard">
                  <div className="ch-pcard-top">
                    <span className="ch-picon"><Icon size={17} /></span>
                    <span className="ch-pnum">{p.num}</span>
                  </div>
                  <h3>{p.title}</h3>
                  <p>{p.body}</p>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* Interactive Pipeline Section */}
      <section id="pipeline" className="ch-section ch-section-alt">
        <div className="ch-section-inner">
          <div className="ch-section-head">
            <span className="ch-kicker">HOW COMMITHUB WORKS</span>
            <h2>Six integrated modules — zero guesswork, zero fake claims</h2>
          </div>

          <div className="ch-pipe-grid">
            {PIPELINE.map((item) => {
              const Icon = item.icon;
              return (
                <button
                  key={item.id}
                  type="button"
                  className={`ch-pipe-step ${pipeId === item.id ? 'active' : ''}`}
                  onClick={() => setPipeId(item.id)}
                >
                  <div className="ch-pipe-top">
                    <span className="ch-pipe-num">{item.num}</span>
                    <Icon size={15} />
                  </div>
                  <div className="ch-pipe-title">{item.title}</div>
                </button>
              );
            })}
          </div>

          <div className="ch-pipe-detail">
            <div className="ch-pipe-detail-icon"><PipeIcon size={22} /></div>
            <div style={{ minWidth: 0, flex: 1 }}>
              <div className="row" style={{ justifyContent: 'space-between', marginBottom: 6 }}>
                <h3 style={{ margin: 0, fontSize: 16, color: '#f8fafc' }}>
                  {pipe.num} · {pipe.title}
                </h3>
                <span className="ch-tech-pill">{pipe.tech}</span>
              </div>
              <p style={{ margin: '0 0 8px', color: '#cbd5e1', lineHeight: 1.55, fontSize: 13.3 }}>
                {pipe.desc}
              </p>
              <code className="ch-endpoint">{pipe.endpoint}</code>
            </div>
          </div>
        </div>
      </section>

      {/* Bottom Demo Login Band */}
      <section id="demo" className="ch-section">
        <div className="ch-cta-band">
          <div>
            <span className="ch-kicker">READY TO INSPECT A REPO</span>
            <h2 style={{ margin: '6px 0 6px', fontSize: 22, color: '#f8fafc' }}>
              Enter the CommitHub workspace
            </h2>
            <p style={{ margin: 0, color: '#94a3b8', fontSize: 13.5, maxWidth: 540 }}>
              Sign in with the local demo profile to analyze repositories, inspect diffs &amp; anomalies,
              verify SHA-256 records on Hardhat, and export full Audit PDFs.
            </p>
          </div>
          <button type="button" className="ch-btn ch-btn-primary" onClick={() => enterDemo()}>
            Enter as {demoName} <ArrowRight size={15} />
          </button>
        </div>
      </section>

      <footer className="ch-footer">
        <div className="ch-footer-inner">
          <span><strong>CommitHub</strong> · FastAPI · PyTorch/ONNX · SQLite · React/Vite · Hardhat 3 · Groq</span>
          <span>Local-first workbench — risk scores are review hints, not confirmed bugs.</span>
        </div>
      </footer>

      {/* Demo Login Modal */}
      {loginOpen && (
        <div className="ch-modal-backdrop" onClick={() => setLoginOpen(false)}>
          <form className="ch-modal" onSubmit={enterDemo} onClick={(e) => e.stopPropagation()}>
            <div className="row" style={{ justifyContent: 'space-between', marginBottom: 6 }}>
              <h3 style={{ margin: 0, fontSize: 16.5, color: '#f8fafc' }}>Demo Workspace Sign In</h3>
              <button
                type="button"
                className="ch-icon-close"
                onClick={() => setLoginOpen(false)}
                aria-label="Close"
              >
                <X size={16} />
              </button>
            </div>
            <p style={{ margin: '0 0 16px', fontSize: 12.4, color: '#94a3b8' }}>
              Local demo access — no password, signup, or external auth required.
            </p>

            <label className="ch-label">Display Name</label>
            <input
              className="ch-input"
              value={demoName}
              onChange={(e) => setDemoName(e.target.value)}
            />

            <label className="ch-label" style={{ marginTop: 12 }}>Demo Email</label>
            <input
              type="email"
              className="ch-input"
              value={demoEmail}
              onChange={(e) => setDemoEmail(e.target.value)}
            />

            <button
              type="submit"
              className="ch-btn ch-btn-primary"
              style={{ width: '100%', justifyContent: 'center', marginTop: 18 }}
            >
              Enter CommitHub Dashboard <ArrowRight size={15} />
            </button>
          </form>
        </div>
      )}
    </div>
  );
}
