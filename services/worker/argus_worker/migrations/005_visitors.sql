-- A keyed hash of the network address, so clearing cookies does not reset the limits. The key is never stored.
alter table sessions add column visitor bytea;
create index sessions_visitor on sessions (visitor, created_at);
