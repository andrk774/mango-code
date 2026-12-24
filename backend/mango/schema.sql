CREATE TABLE IF NOT EXISTS schema_version(version integer PRIMARY KEY);
INSERT INTO schema_version VALUES(1) ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS sessions (
 id text PRIMARY KEY, user_id bigint NOT NULL, login text NOT NULL, token text NOT NULL,
 expires_at timestamptz NOT NULL DEFAULT now() + interval '12 hours'
);
CREATE TABLE IF NOT EXISTS budgets (
 subject text PRIMARY KEY, reserved numeric NOT NULL DEFAULT 0 CHECK(reserved>=0),
 spent numeric NOT NULL DEFAULT 0 CHECK(spent>=0)
);
CREATE TABLE IF NOT EXISTS tasks (
 id uuid PRIMARY KEY, user_id bigint NOT NULL, login text NOT NULL, token text NOT NULL,
 org text NOT NULL, repo text NOT NULL, branch text NOT NULL, source_sha text NOT NULL,
 kind text NOT NULL CHECK(kind IN ('question','review','explain','fix','ci')),
 params jsonb NOT NULL, state text NOT NULL DEFAULT 'queued'
 CHECK(state IN ('queued','running','succeeded','failed','cancelled','timed_out')),
 budget numeric NOT NULL CHECK(budget>0), settled boolean NOT NULL DEFAULT false,
 created_at timestamptz NOT NULL DEFAULT now(), started_at timestamptz, finished_at timestamptz,
 lease_until timestamptz, lease_token text, worker text, attempts integer NOT NULL DEFAULT 0,
 progress integer NOT NULL DEFAULT 0, result jsonb, error text,
 usage jsonb, estimated_cost numeric, stale boolean NOT NULL DEFAULT false
);
-- The original inline PostgreSQL constraint was named tasks_budget_check.
DO $mango35$
BEGIN
 IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='tasks'::regclass AND conname='mango35_nonnegative') THEN
   ALTER TABLE tasks DROP CONSTRAINT IF EXISTS tasks_budget_check;
   ALTER TABLE tasks ADD CONSTRAINT mango35_nonnegative CHECK(budget>=0);
 END IF;
END $mango35$;
CREATE INDEX IF NOT EXISTS tasks_queue ON tasks(state,created_at);
CREATE INDEX IF NOT EXISTS tasks_owner ON tasks(user_id,created_at);
CREATE TABLE IF NOT EXISTS audit (
 id bigserial PRIMARY KEY, user_id bigint, task_id uuid, action text NOT NULL,
 detail text NOT NULL DEFAULT '', created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS deliveries (
 id text PRIMARY KEY, digest text NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS workers (
 id text PRIMARY KEY, last_seen timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS auth_limits (
 key text PRIMARY KEY, hits integer NOT NULL, expires_at timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS auth_limits_expiry ON auth_limits(expires_at);
CREATE TABLE IF NOT EXISTS security_scans (
 id uuid PRIMARY KEY, user_id bigint NOT NULL, repo text NOT NULL,
 branch text NOT NULL, source_sha text NOT NULL, result jsonb NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS security_scans_owner ON security_scans(user_id,repo,created_at DESC);
CREATE TABLE IF NOT EXISTS collaboration_rooms (
 id uuid PRIMARY KEY, repo_id bigint NOT NULL, title text NOT NULL,
 created_by bigint NOT NULL, code text NOT NULL DEFAULT '',
 language text NOT NULL DEFAULT 'python', code_version bigint NOT NULL DEFAULT 1,
 diagram jsonb NOT NULL DEFAULT '{"nodes":[],"edges":[]}',
 diagram_version bigint NOT NULL DEFAULT 1,
 updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS collaboration_rooms_repo ON collaboration_rooms(repo_id,updated_at DESC);
CREATE TABLE IF NOT EXISTS repository_imports (
 id uuid PRIMARY KEY, user_id bigint NOT NULL, login text NOT NULL, name text NOT NULL,
 params jsonb NOT NULL, token text NOT NULL, state text NOT NULL DEFAULT 'queued'
 CHECK(state IN ('queued','running','succeeded','failed','uncertain')),
 created_at timestamptz NOT NULL DEFAULT now(), started_at timestamptz,
 updated_at timestamptz NOT NULL DEFAULT now(), lease_until timestamptz,
 attempt uuid, error text, result jsonb,
 UNIQUE(user_id,name)
);
