alter table sessions
    add column github_state bytea,
    add column github_state_until timestamptz,
    add column github_repositories jsonb;  -- full name to installation id, null while disconnected
alter table runs add column repository jsonb;  -- a commit and its routes, never source code
