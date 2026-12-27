import React, { useEffect, useState } from 'react';
import { api, getApiBaseUrl, getApiKey, setApiBaseUrl, setApiKey } from '../services/api';
import type { HealthResponse } from '../types/api';

interface AiStatus {
  configured: boolean;
  provider: string;
  model: string;
  max_diff_bytes: number;
}

export function SettingsPage({ onHealthChange }: { onHealthChange: (h: HealthResponse | null) => void }) {
  const [url, setUrl] = useState(getApiBaseUrl());
  const [key, setKey] = useState(getApiKey());
  const [status, setStatus] = useState<{ ok: boolean; msg: string } | null>(null);
  const [aiStatus, setAiStatus] = useState<AiStatus | null>(null);

  const refreshAi = () => {
    api.rawGet<AiStatus>('/api/ai/status').then(setAiStatus).catch(() => setAiStatus(null));
  };

  useEffect(() => {
    refreshAi();
  }, []);

  const handleSaveAndTest = async () => {
    setApiBaseUrl(url);
    setApiKey(key);
    try {
      const h = await api.health();
      onHealthChange(h);
      refreshAi();
      setStatus({ ok: true, msg: `Connected to ${getApiBaseUrl()} — model ${h.model_version}` });
    } catch (e) {
      onHealthChange(null);
      setStatus({ ok: false, msg: e instanceof Error ? e.message : 'Connection failed' });
    }
  };

  return (
    <div style={{ maxWidth: 720 }}>
      <div className="card">
        <h3 className="card-title">CommitHub Backend Connection</h3>
        <p className="card-sub" style={{ marginBottom: 14 }}>
          Optional <code>X-API-Key</code> is stored in <code>sessionStorage</code> only (cleared when the browser tab closes).
        </p>

        <div style={{ marginBottom: 12 }}>
          <label className="small" style={{ display: 'block', fontWeight: 600, marginBottom: 4 }}>
            Backend API URL
          </label>
          <input className="input" style={{ width: '100%' }} value={url} onChange={(e) => setUrl(e.target.value)} />
        </div>

        <div style={{ marginBottom: 14 }}>
          <label className="small" style={{ display: 'block', fontWeight: 600, marginBottom: 4 }}>
            Optional X-API-Key (for protected FastAPI instances)
          </label>
          <input
            type="password"
            className="input"
            style={{ width: '100%' }}
            value={key}
            onChange={(e) => setKey(e.target.value)}
            placeholder="Leave blank if API_KEY is not set on the server"
          />
        </div>

        <button className="btn btn-primary" onClick={handleSaveAndTest}>Save &amp; Test Connection</button>

        {status && (
          <div className={`alert ${status.ok ? 'alert-ok' : 'alert-error'}`} style={{ marginTop: 12, marginBottom: 0 }}>
            {status.msg}
          </div>
        )}
      </div>

      <div className="card">
        <div className="card-header" style={{ marginBottom: 6 }}>
          <div>
            <h3 className="card-title">AI Explanation Environment</h3>
            <p className="card-sub">
              Managed automatically from the server-side <code>.env</code> file (never requested or stored in the browser).
            </p>
          </div>
          <span className={`badge ${aiStatus?.configured ? 'badge-low' : 'badge-info'}`}>
            {aiStatus?.configured ? 'ACTIVE (.ENV)' : 'ENV NOT DETECTED'}
          </span>
        </div>
        <div className="metrics-grid" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))' }}>
          <div className="metric-tile"><div className="k">Provider</div><div className="v">{aiStatus?.provider || 'groq'}</div></div>
          <div className="metric-tile"><div className="k">Model</div><div className="v mono" style={{ fontSize: 11.5 }}>{aiStatus?.model || 'openai/gpt-oss-120b'}</div></div>
          <div className="metric-tile"><div className="k">Diff Limit</div><div className="v">{Math.round((aiStatus?.max_diff_bytes || 24000) / 1024)} KB</div></div>
        </div>
      </div>
    </div>
  );
}
