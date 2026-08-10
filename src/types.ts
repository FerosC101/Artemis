export type User = {
  id: number;
  email: string;
  name: string | null;
  picture: string | null;
  role: 'viewer' | 'admin';
  disabled: boolean;
  has_password: boolean;
  has_google: boolean;
  must_change_password: boolean;
  groups: string[];
  last_login_at: string | null;
};

export type TokenResponse = {
  access_token: string;
  token_type: string;
  must_change_password: boolean;
};

export type ModelHealth = {
  model_id: string;
  name: string;
  status: 'healthy' | 'degraded' | 'failing';
  accuracy: number;
  drift_score: number;
  latency_p95_ms: number;
  last_checked: string;
};
