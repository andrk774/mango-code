export type User = {
  id: number;
  login: string;
  full_name?: string;
  is_admin?: boolean;
};
export type Repo = {
  id: number;
  full_name: string;
  default_branch: string;
  description?: string;
  html_url: string;
  permissions?: { push?: boolean; admin?: boolean };
};
export type Branch = { name: string; commit: { id: string } };
export type Task = {
  stale?: boolean;
  id: string;
  repo: string;
  kind: string;
  state: string;
  source_sha: string;
  result?: Record<string, unknown> | null;
  error?: string | null;
  created_at: string;
  progress?: number;
  logs?: unknown[];
  usage?: unknown;
  estimated_cost?: number | null;
  prompt?: string;
  branch?: string;
  result_sha?: string;
  checked_sha?: string;
  files?: string[];
  session_id?: string;
  parent_task_id?: string;
  pr_number?: number;
  workflow?: string;
  project_rules?: string[];
  acceptance_status?: {
    revision: string;
    ready: boolean;
    criteria: {id: string; type: 'manual' | 'check'; text: string; status: string}[];
  };
};
export type Settings = {
  model?: string;
  endpoint?: string;
  provider?: string;
  model_roles?: Record<string, string>;
  provider_configured?: boolean;
  worker_available?: boolean;
  max_budget?: number;
  max_parallel?: number;
  max_context_chars?: number;
  gitea_url?: string;
  [key: string]: unknown;
};
