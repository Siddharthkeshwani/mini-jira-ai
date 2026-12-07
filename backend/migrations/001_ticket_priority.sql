BEGIN;

ALTER TABLE public.tickets
    ADD COLUMN IF NOT EXISTS priority text NOT NULL DEFAULT 'medium'
    CONSTRAINT tickets_priority_check CHECK (priority IN ('low', 'medium', 'high'));

COMMIT;
