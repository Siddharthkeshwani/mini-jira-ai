BEGIN;

CREATE TABLE public.users (
    id uuid PRIMARY KEY REFERENCES auth.users (id) ON DELETE CASCADE,
    display_name text,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE public.projects (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL,
    description text,
    created_by uuid REFERENCES public.users (id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE public.tickets (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id uuid NOT NULL REFERENCES public.projects (id) ON DELETE CASCADE,
    parent_id uuid REFERENCES public.tickets (id) ON DELETE SET NULL,
    title text NOT NULL,
    description text,
    status text NOT NULL DEFAULT 'open',
    priority text NOT NULL DEFAULT 'medium' CONSTRAINT tickets_priority_check CHECK (priority IN ('low', 'medium', 'high')),
    created_by uuid REFERENCES public.users (id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT tickets_cannot_parent_themselves CHECK (parent_id <> id)
);

CREATE TABLE public.comments (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    ticket_id uuid NOT NULL REFERENCES public.tickets (id) ON DELETE CASCADE,
    author_id uuid REFERENCES public.users (id) ON DELETE SET NULL,
    body text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX tickets_project_id_idx ON public.tickets (project_id);
CREATE INDEX tickets_status_idx ON public.tickets (status);
CREATE INDEX tickets_parent_id_idx ON public.tickets (parent_id);

ALTER TABLE public.users ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.projects ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tickets ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.comments ENABLE ROW LEVEL SECURITY;

-- FastAPI can access these tables with the Supabase server-side role.
REVOKE ALL PRIVILEGES ON TABLE public.users, public.projects, public.tickets, public.comments
    FROM PUBLIC, anon, authenticated, service_role;
GRANT SELECT, INSERT, UPDATE, DELETE
    ON TABLE public.users, public.projects, public.tickets, public.comments TO service_role;

CREATE TABLE public.ai_draft_limits (
    user_id uuid PRIMARY KEY REFERENCES auth.users (id) ON DELETE CASCADE,
    requested_at timestamptz[] NOT NULL DEFAULT '{}'
);

ALTER TABLE public.ai_draft_limits ENABLE ROW LEVEL SECURITY;
REVOKE ALL PRIVILEGES ON public.ai_draft_limits FROM PUBLIC, anon, authenticated, service_role;
GRANT SELECT, INSERT, UPDATE ON public.ai_draft_limits TO service_role;

COMMIT;
