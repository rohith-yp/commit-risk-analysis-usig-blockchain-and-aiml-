<p align="center">
  <img src="docs/images/banner.svg" alt="CommitHub — Git Repository Intelligence, Defect-Risk Scoring, Contributor Anomalies &amp; SHA-256 Chain Verification" width="100%" />
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.11" />
  <img src="https://img.shields.io/badge/FastAPI-Backend-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/ONNX_Runtime-DeepMLP_v2-005CED?style=flat-square&logo=onnx&logoColor=white" alt="ONNX Runtime" />
  <img src="https://img.shields.io/badge/React_18-TypeScript_+_Vite-61DAFB?style=flat-square&logo=react&logoColor=0b1220" alt="React + Vite" />
  <img src="https://img.shields.io/badge/Hardhat_3-Solidity_0.8.28-F59E0B?style=flat-square&logo=ethereum&logoColor=white" alt="Hardhat 3" />
  <img src="https://img.shields.io/badge/Groq-AI_Explanations-10B981?style=flat-square" alt="Groq AI" />
  <img src="https://img.shields.io/badge/License-MIT-94A3B8?style=flat-square" alt="MIT License" />
</p>

<p align="center">
  <strong>A local-first Git Repository Intelligence Platform</strong> that scores every commit for defect risk, highlights churning file hotspots, detects unusual contributor behavior, explains diffs in plain English (with consent), and anchors tamper-evident SHA-256 report fingerprints on a local Ethereum blockchain.
</p>

<p align="center">
  <a href="#-the-problem-we-solved">The Problem</a> •
  <a href="#-how-commithub-works">Pipeline</a> •
  <a href="#-system-architecture">Architecture</a> •
  <a href="#-quick-start">Quick Start</a> •
  <a href="#-deploy-on-render">Render Deploy</a> •
  <a href="#-how-to-contribute">Contributing</a>
</p>

---

## 🎯 The Problem We Solved

When teams ship code fast, raw `git log` only shows **what** changed—not **where the risk is hiding**. Human reviewers burn out scanning huge diffs, subtle bugs slip into production, ownership gaps stay invisible until something breaks, and exported audit screenshots can be quietly edited later.

**CommitHub** brings commit risk scoring, file hotspots, contributor baselines, plain-English diff explanations, cryptographic integrity checks, and exportable Audit PDFs into **one local-first engineering workbench**.

<p align="center">
  <img src="docs/images/problem-to-solution.svg" alt="Before CommitHub vs After CommitHub comparison" width="100%" />
</p>

### What problem each module solves

| Problem | How CommitHub solves it | Module |
| :--- | :--- | :--- |
| **Manual review fatigue** — huge commits hide regressions | Extracts 12 ApacheJIT commit metrics and scores every commit locally with an ONNX DeepMLP model (`0d356bcb083e`) | `jit/`, `app/services/git_service.py` |
| **Blind spots in churning files** — teams forget which files break repeatedly | Tracks historical churn, contributor count, co-changes, and unfamiliar-author edits in a ranked hotspot list | `app/routers/files.py` |
| **Unusual change patterns** — hard to spot sudden scope or size spikes | Builds per-author baselines (with `.mailmap` support) and runs 6 statistical detectors (robust Z-score/MAD, IQR, subsystem shift, cadence bursts) | `app/services/anomaly_service.py` |
| **Cryptic diffs & vague messages** — `"fix stuff"` wastes hours later | Optional server-side **Groq AI** summaries, risk notes, and improved commit messages — **strictly opt-in**, with secret redaction & diff limits | `app/services/groq_service.py` |
| **Tamperable audit reports** — PDFs/CSVs can be silently altered after review | Canonicalizes JSON reports, computes a 64-char **SHA-256** digest, anchors it on a local **Hardhat 3** contract, and lets you inspect & verify any record | `app/services/hashing_service.py`, `blockchain/` |
| **No shareable audit trail** — stakeholders want a readable summary | Generates a downloadable Audit PDF report summarizing repo stats, risk levels, hotspots, and recommended review actions | `app/routers/reports.py` |

> **Built on upstream research:** CommitHub extends [`Jana1805/jit-commit-risk`](https://github.com/Jana1805/jit-commit-risk) while **100% preserving** its original `GET /health`, `POST /predict`, `jit/` package, ONNX model artifact, dataset, notebooks, and VS Code extension.

---

## ⚙️ How CommitHub Works

Every analysis follows a clear, reproducible pipeline—from reading a local Git repository (or explicitly cloned public HTTPS repo) to producing a verifiable Audit PDF:

<p align="center">
  <img src="docs/images/pipeline.svg" alt="CommitHub 6-step Commit-to-Verified-Audit pipeline" width="100%" />
</p>

1. **Ingest Git History** — Validates the repository path, disables hooks/scripts during inspection, and runs a fast single-pass `git log` (with `--single-branch --no-checkout --depth` for explicit HTTPS clones).
2. **Compute 12 → 17 Features** — Calculates the 12 raw ApacheJIT metrics (`la`, `ld`, `nf`, `nd`, `ns`, `ent`, `ndev`, `age`, `nuc`, `aexp`, `arexp`, `asexp`) and derives 5 engineered features (`total_churn`, `churn_per_file`, `files_per_dir`, `add_delete_ratio`, `exp_ratio`).
3. **Run Local ONNX Scoring** — Executes `artifacts/model.onnx` locally via ONNX Runtime (no GPU, no PyTorch needed at runtime, no code leaves your machine).
4. **Analyze Hotspots & Contributors** — Ranks files by churn and co-change frequency, builds contributor profiles, and flags statistical deviations from each author's own history.
5. **Explain Changes (Optional Consent Gate)** — Only when you explicitly consent, CommitHub redacts detected secrets/tokens, truncates large diffs, calls Groq (`openai/gpt-oss-120b`) from the backend, and caches the explanation in SQLite.
6. **Hash, Anchor & Export** — Generates a deterministic canonical JSON report + **SHA-256** digest, optionally registers it on the local Hardhat contract (`CommitIntegrityRegistry.sol`), verifies against tampering, and exports a downloadable **Audit PDF**.

---

## 🏗️ System Architecture

<p align="center">
  <img src="docs/images/architecture.svg" alt="CommitHub full-stack architecture diagram" width="100%" />
</p>

### Key components

- **Frontend (`frontend/`)** — React 18 + TypeScript + Vite dashboard (**CommitHub**) with an interactive problem-statement landing page, demo workspace login, 10 navigation views, `Decode & Inspect` integrity viewer, Audit PDF download button, and responsive layout.
- **Backend (`app/`)** — FastAPI server hosting both the original `/health` + `/predict` API and 9 modular `/api/*` routers. In production (Docker/Render), FastAPI also serves the compiled React SPA directly on a single port.
- **Database (`data/jit_intelligence.db`)** — Local SQLite (WAL mode) storing repositories, analysis runs, commits, file hotspots, contributor profiles, anomalies, cached AI explanations, canonical integrity reports, and blockchain tx references.
- **ML Inference (`jit/`, `artifacts/`)** — Shared feature engineering + SHA-256 verified ONNX artifact (`0d356bcb083e`).
- **Blockchain (`blockchain/`)** — Isolated Hardhat 3 + Solidity `0.8.28` + Ethers.js v6 project running on local Chain ID `31337`.
- **Editor Extension (`vscode-extension/`)** — Inherited VS Code extension for scoring staged commits directly from the editor against `POST /predict`.

---

## 🤖 ML Model, ONNX Role & Dataset

### Dataset: ApacheJIT (MSR 2022)
- Source: Keshavarz & Nagappan, *ApacheJIT: A Large Dataset for Just-In-Time Defect Prediction* (CC BY 4.0).
- Size: **106,674 commits** in `dataset/apachejit_total.csv` across **15 distinct `project` entries** *(note: `hadoop`, `hadoop-hdfs`, and `hadoop-mapreduce` are separate project strings, which is why some docs say 14)*.
- Target: SZZ bug-inducing label (**26.47% buggy**).
- Chronological split: Train `2003–2014` (`52,133`), Val `2015–2016` (`24,430`), Test `2017–2019` (`30,111`).

### Deployed Model: DeepMLP v2
- Architecture: PyTorch MLP `17 → 128 → 64 → 32 → 2` with `BatchNorm1d`, `ReLU`, and `Dropout(0.5)` (`13,154` trainable parameters).
- **Why ONNX?** PyTorch is only needed during training. Exporting the `StandardScaler` + network + `Softmax` into `artifacts/model.onnx` (~58 KB) lets FastAPI run fast CPU inference with **ONNX Runtime** in a tiny runtime footprint—without shipping PyTorch in production.
- Integrity: Startup verifies `artifacts/model.onnx` SHA-256 prefix matches `artifacts/metadata.json` (`0d356bcb083e`).

| Metric (Test set, 30,111 commits, threshold `0.50`) | Value | What it means |
| :--- | :---: | :--- |
| **ROC-AUC** | `0.791` | Solid ranking ability between risky and clean commits |
| **PR-AUC** | `0.4868` | Meaningful lift over the 26.5% buggy base rate |
| **Recall** | `0.7912` | Catches ~79% of historically bug-inducing commits |
| **Precision** | `0.3423` | **~2 out of 3 flagged commits are clean** — use as a *review priority hint*, never as proof of a bug |
| **F1 Score** | `0.4778` | Balanced for high-recall review triage |
| **Accuracy** | `0.6659` | Evaluated on imbalanced chronological test data |

> **Data quirk to know before contributing:** In ApacheJIT, multi-subsystem rows (`ns > 1`, ~26.5% of the dataset) have `asexp` values in `[0, 2)` rather than raw counts. Our extractor handles this explicitly using the documented median fallback (`0.5`).

---

## ⛓️ Blockchain & SHA-256 Integrity

CommitHub uses **Hardhat 3** (`3.25.0`), **Solidity `0.8.28`** (`cancun`), and **Ethers.js v6** to run a **real** local Ethereum development network (Chain ID `31337`).

- Contract: [`blockchain/contracts/CommitIntegrityRegistry.sol`](blockchain/contracts/CommitIntegrityRegistry.sol)
- **What is stored on-chain?** ONLY `analysisId`, `commitSha`, `bytes32 reportSha256`, `timestamp`, and `registrar`. **Zero source code, diffs, emails, or API keys are ever stored on-chain.**
- **Duplicate protection:** Re-registering an existing `analysisId` returns a clean HTTP `409 Conflict`.
- **Tamper detection:** Re-canonicalizing and re-hashing a report catches even a single character edit (`VERIFIED` vs `MISMATCH`).
- **Decode & Inspect:** Shows the plain-English meaning and canonical JSON fields of a report alongside its fingerprint (`GET /api/integrity/reports/{analysis_id}/inspect`).

> **Be honest about cryptography:** SHA-256 is a **one-way cryptographic digest**—it is verified by re-hashing the stored canonical report and comparing digests, **not** by "decrypting" the hash. And a **local** Hardhat chain resets when the node stops; for persistent public anchoring, point `HARDHAT_RPC_URL` and `INTEGRITY_CONTRACT_ADDRESS` at a testnet such as Ethereum Sepolia.

---

## 📁 Project Structure

```text
jit-commit-risk/
├── app/
│   ├── main.py                  # FastAPI entrypoint, /health, /predict, CORS, SPA static serving
│   ├── routers/                 # Modular /api/* endpoints (9 routers)
│   │   ├── repositories.py      # Validate, explicit HTTPS clone, branches, analyze
│   │   ├── commits.py           # List, timeline, commit detail & diff
│   │   ├── files.py             # File hotspots & co-change ranking
│   │   ├── contributors.py      # Profiles (.mailmap) & behavioural anomalies
│   │   ├── ai.py                # Groq AI status, server .env config, explain
│   │   ├── integrity.py         # Canonical SHA-256 reports, inspect & verify
│   │   ├── blockchain.py        # Hardhat node status, register & list records
│   │   ├── reports.py           # Downloadable Audit PDF generator
│   │   └── history.py           # Saved repos, analysis runs, delete run
│   ├── services/                # Core business logic (Git, anomaly, Groq, hashing, chain, PDF)
│   └── database/                # SQLite WAL connection & schema migrations
├── jit/                         # Original shared ML pipeline (features.py, model.py, artifacts.py, train.py)
├── artifacts/                   # Deployed model.onnx (58 KB) & metadata.json (0d356bcb083e)
├── dataset/                     # ApacheJIT CSV dataset (106,674 commits)
├── notebooks/                   # Training & exploration notebooks
├── frontend/                    # React 18 + TypeScript + Vite dashboard (CommitHub)
│   └── src/
│       ├── components/          # LandingPage, reusable cards/badges
│       └── ...                  # 10 dashboard tabs + API client
├── blockchain/                  # Isolated Hardhat 3 + Solidity 0.8.28 project
│   ├── contracts/CommitIntegrityRegistry.sol
│   └── scripts/                 # deploy.mjs, chain_cli.mjs, test_contract.mjs
├── vscode-extension/            # Inherited VS Code commit-risk extension
├── tests/                       # Pytest suites (API, Git, DB, anomalies, Groq, blockchain)
├── docs/images/                 # README SVG diagrams
├── Dockerfile                   # Multi-stage Node + Python + Chromium container
├── render.yaml                  # Render Blueprint configuration
├── .env.example                 # Safe environment template (copy to .env locally)
└── requirements.txt             # Production serving dependencies (no PyTorch)
```

---

## 🚀 Quick Start

### Prerequisites
- **Python 3.11+**
- **Node.js 20+** *(verified on Node 24)*
- **Git 2.30+**
- Optional: **Chrome / Edge / Chromium** (for Audit PDF export) and a **Groq API key** (for AI commit explanations)

### 1. Clone & configure environment

```powershell
git clone https://github.com/rohith-yp/commit-risk-analysis-usig-blockchain-and-aiml-.git
cd commit-risk-analysis-usig-blockchain-and-aiml-
copy .env.example .env
```

*(macOS/Linux: use `cp .env.example .env`)*

Open `.env` and optionally add your `GROQ_API_KEY` (server-side only — **never commit `.env`**). The entire platform works without a Groq key; only the AI explanation tab requires it.

### 2. Run on Windows PowerShell

> **Windows tip:** If PowerShell blocks `npm.ps1` / `npx.ps1` due to execution policy, use `npm.cmd` and `npx.cmd` instead.

**Terminal 1 — Backend (FastAPI, port `8000`)**
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --reload
```

**Terminal 2 — Frontend (React + Vite, port `5173`)**
```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```

**Terminal 3 — Local Blockchain (Hardhat 3, port `8545`, optional)**
```powershell
cd blockchain
npm.cmd install
npm.cmd run compile
npm.cmd run node
```

**Terminal 4 — Deploy contract (run once after Hardhat node starts)**
```powershell
cd blockchain
npm.cmd run deploy
```
Copy the printed contract address into `INTEGRITY_CONTRACT_ADDRESS` in `.env` and restart FastAPI.

### 3. Run on macOS / Linux

```bash
# Terminal 1 — Backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — Frontend
cd frontend && npm install && npm run dev

# Terminal 3 — Local Blockchain (optional)
cd blockchain && npm install && npm run compile && npm run node

# Terminal 4 — Deploy contract (once node is up)
cd blockchain && npm run deploy
```

Open **`http://127.0.0.1:5173`** in your browser (or **`http://127.0.0.1:8000/docs`** for Swagger API docs).

---

## ☁️ Deploy on Render

This repository includes a single-service **`Dockerfile`** and **`render.yaml`** Blueprint (FastAPI serves both the API and the compiled React SPA, with Chromium included for Audit PDF export).

1. In Render, choose **New → Blueprint** and connect this GitHub repository.
2. Render reads [`render.yaml`](render.yaml) automatically.
3. Set any secret env vars manually in the Render Dashboard (**never** commit them):
   - `GROQ_API_KEY` *(optional — enables AI Commit Explanation)*
   - `API_KEY` *(optional — protects `POST /predict` via `X-API-Key`)*
   - `HARDHAT_RPC_URL` & `INTEGRITY_CONTRACT_ADDRESS` *(optional — point to Ethereum Sepolia for persistent public anchoring)*
4. Health check path is `/health`.

**Free Tier notes to expect:**
- **Spin-down:** Render Free Tier spins down after **15 minutes** of inactivity (not 5 min). The next request wakes it in ~30–60 seconds.
- **Resources:** 512 MB RAM and ephemeral disk — SQLite analysis history resets on sleep/restart unless you upgrade to a paid plan and uncomment the persistent `disk:` block in `render.yaml`.
- **Blockchain:** A local Hardhat node does not run inside the single web container. Leave `HARDHAT_RPC_URL` unset (UI honestly reports `DISCONNECTED`), or connect a Sepolia RPC URL.

---

## 🔌 API Endpoint Reference

| Group | Method & Path | Purpose |
| :--- | :--- | :--- |
| **Core (Preserved)** | `GET /health` | Health check + loaded `model_version` |
| | `POST /predict` | Score 12 raw ApacheJIT metrics → `risk_score`, `is_risky`, `threshold`, `model_version` |
| **Repositories** | `POST /api/repositories/validate` | Validate a local Git repo path |
| | `GET /api/repositories/cloned` | List explicitly cloned repos |
| | `POST /api/repositories/clone` | Explicit shallow HTTPS clone (`github.com`, `gitlab.com`, `bitbucket.org`) |
| | `GET /api/repositories/branches` | List branches in a repo |
| | `POST /api/repositories/analyze` | Analyze commits, score risk, detect anomalies & persist to SQLite |
| **Commits** | `GET /api/commits` | List analyzed commits |
| | `GET /api/commits/timeline` | Time-series risk points |
| | `GET /api/commits/{sha}` | Full commit metadata, metrics & diff |
| **Files** | `GET /api/files/hotspots` | Ranked churning & co-changed file hotspots |
| **Contributors** | `GET /api/contributors` | Contributor profiles (with `.mailmap` alias resolution) |
| | `GET /api/contributors/anomalies` | Statistical behavioural anomaly records |
| **Groq AI** | `GET /api/ai/status` | Check if server `GROQ_API_KEY` is configured |
| | `POST /api/ai/configure` | Save key to local gitignored `.env` (localhost only) |
| | `POST /api/ai/explain` | Generate & cache grounded diff explanation (requires explicit consent) |
| **Integrity** | `GET /api/integrity/reports` | List canonical SHA-256 reports |
| | `POST /api/integrity/reports` | Generate a canonical report + SHA-256 digest |
| | `GET /api/integrity/reports/{analysis_id}/inspect` | Plain-English decode & inspect canonical report payload |
| | `POST /api/integrity/verify` | Re-hash & compare against SQLite and/or blockchain |
| **Blockchain** | `GET /api/blockchain/status` | Check live Hardhat / EVM connection & Chain ID |
| | `POST /api/blockchain/register` | Anchor report SHA-256 on `CommitIntegrityRegistry` (`409` on duplicate) |
| | `GET /api/blockchain/records` | List on-chain anchored records |
| **Reports** | `GET /api/reports/audit-pdf` | Generate downloadable Audit PDF report |
| **History** | `GET /api/history/repositories` | List saved repositories |
| | `GET /api/history/runs` | List past analysis runs |
| | `GET /api/history/runs/{analysis_id}` | Load a saved run |
| | `DELETE /api/history/runs/{analysis_id}` | Delete a saved run |

---

## 🤝 How to Contribute

Contributions, bug reports, docs improvements, and new detectors are very welcome! Here's the quickest path from fork to pull request.

### 1. Fork & branch
```bash
git clone https://github.com/<your-username>/commit-risk-analysis-usig-blockchain-and-aiml-.git
cd commit-risk-analysis-usig-blockchain-and-aiml-
git checkout -b feat/your-improvement
```

### 2. Run the test suites before & after editing

```powershell
# Backend tests (Git, SQLite, contributors, Groq mocked, SHA-256 & blockchain)
.\.venv\Scripts\python.exe -m pytest tests/test_git_intelligence.py tests/test_database_history.py tests/test_contributors.py tests/test_groq_ai.py tests/test_integrity_blockchain.py -q

# Frontend typecheck & production build
cd frontend
npm.cmd run build

# Smart contract tests (from repo root)
cd ..\blockchain
npm.cmd test
```

> Note: `tests/test_service.py` requires training extras (`torch`, `scikit-learn`, `onnx`) from `requirements-train.txt` and `requirements-dev.txt`.

### 3. Contribution guidelines & safety rules
- **Preserve baseline contracts:** Never break `GET /health` or `POST /predict`, and do not replace `artifacts/model.onnx` without discussion.
- **No secrets in Git:** Never commit `.env`, API keys, tokens, or real private repo dumps. Update `.env.example` with placeholder values only.
- **Stay honest in copy & UI:** Treat ML risk scores as *review hints* (not confirmed bugs), anomalies as *statistical deviations* (not proof of malicious intent), and SHA-256 as a *one-way digest* (not encryption).
- **Safe subprocesses only:** Always pass argument arrays to `git` — never `shell=True`, and keep Git hooks disabled during inspection.
- **Keep PRs focused:** One feature or fix per PR, with tests for new backend behavior and a clean `npm run build` for frontend changes.

### Good first issues
- Add unit tests for `frontend/` components using Vitest.
- Add a Sepolia deployment guide and verification script under `blockchain/scripts/`.
- Improve file-level diff syntax highlighting inside the AI Commit Explanation tab.
- Add CSV/JSON export alongside the Audit PDF report.
- Add more language/framework-specific secret redaction patterns in `app/services/groq_service.py`.

---

## ⚠️ Honest Limitations

- **Defect risk ≠ confirmed bug:** With ~`0.34` precision at threshold `0.50`, roughly 2 in 3 flagged commits are clean—use scores to prioritize code review, not block merges blindly.
- **Not SHAP explainability:** Risk indicators explain the underlying commit metrics and historical evidence, not exact neural-network feature attributions.
- **Local chain resets:** Stopping the local Hardhat node clears its in-memory ledger unless you point to a persistent EVM network.
- **Anomalies ≠ malicious intent:** Statistical deviations can reflect legitimate refactors, onboarding, or urgent hotfixes.
- **External AI requires consent:** No diffs leave your machine unless you explicitly opt in and configure `GROQ_API_KEY`.

---

## 🙏 Credits & License

- **Upstream project:** Built upon [`Jana1805/jit-commit-risk`](https://github.com/Jana1805/jit-commit-risk) by Janahan.
- **Dataset:** ApacheJIT (Keshavarz & Nagappan, MSR 2022), licensed under **CC BY 4.0**.
- **License:** Released under the [MIT License](LICENSE).
