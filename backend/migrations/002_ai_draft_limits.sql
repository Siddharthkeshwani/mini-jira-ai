BEGIN;

CREATE TABLE IF NOT EXISTS public.ai_draft_limits (
    user_id uuid PRIMARY KEY REFERENCES auth.users (id) ON DELETE CASCADE,
    requested_at timestamptz[] NOT NULL DEFAULT '{}'
);

ALTER TABLE public.ai_draft_limits ENABLE ROW LEVEL SECURITY;
REVOKE ALL PRIVILEGES ON public.ai_draft_limits FROM PUBLIC, anon, authenticated, service_role;
GRANT SELECT, INSERT, UPDATE ON public.ai_draft_limits TO service_role;

COMMIT;
