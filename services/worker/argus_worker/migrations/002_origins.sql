alter table sessions add column origin_checked_at timestamptz;

create table origins (
    id uuid primary key default gen_random_uuid(),
    session_id uuid not null references sessions,
    origin text not null,
    token text not null,  -- published by the site's owner, so it is not a secret
    created_at timestamptz not null default now(),
    expires_at timestamptz not null,
    verified_at timestamptz,
    method text check (method in ('meta', 'dns', 'file')),
    unique (session_id, origin),
    check ((verified_at is null) = (method is null))
);
