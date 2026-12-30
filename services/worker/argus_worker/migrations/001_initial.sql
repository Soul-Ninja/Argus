create table sessions (
    id uuid primary key default gen_random_uuid(),
    token_hash bytea not null unique,
    created_at timestamptz not null default now(),
    expires_at timestamptz not null
);

create table runs (
    id uuid primary key default gen_random_uuid(),
    session_id uuid not null references sessions,
    parent_id uuid references runs,
    demo text not null,
    case_keys text[],
    page_targets int not null,
    idempotency_key text,
    status text not null default 'queued'
        check (status in ('queued', 'discovering', 'testing', 'reporting', 'completed', 'failed')),
    completion_reason text
        check (completion_reason in ('finished', 'limit_reached', 'cancelled', 'worker_lost', 'runner_error')),
    cancel_requested boolean not null default false,
    created_at timestamptz not null default now(),
    started_at timestamptz,
    finished_at timestamptz,
    lease_token uuid,
    lease_until timestamptz,
    last_sequence int not null default 0,
    report jsonb,  -- while active, what to publish if the worker dies
    unique (session_id, idempotency_key),
    check ((status in ('completed', 'failed')) = (finished_at is not null))
);
create index runs_queue on runs (created_at) where status = 'queued';

create table events (
    run_id uuid not null references runs,
    sequence int not null,
    kind text not null,
    created_at timestamptz not null default now(),
    payload jsonb not null,
    primary key (run_id, sequence)
);

create table artifacts (
    run_id uuid not null references runs,
    name text not null,
    content_type text not null,
    size bigint not null,
    sha256 text not null,
    expires_at timestamptz not null,
    primary key (run_id, name)
);
