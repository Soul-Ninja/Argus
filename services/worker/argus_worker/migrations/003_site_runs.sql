-- runs.demo now holds a demo store's name or a website's https:// origin.
alter table runs add column asset_hosts text[] not null default '{}';
