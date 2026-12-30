-- CLASSVERSE arena tables. The rooms table is the same as in the teacher's arena
-- (https://github.com/rivkamos/a2a-agent-arena, supabase/schema.sql); room_log is new (append-only log).
create table if not exists rooms (
  code text primary key,
  state jsonb not null,
  updated_at timestamptz not null default now()
);

create table if not exists room_log (
  room text not null references rooms(code) on delete cascade,
  n integer not null,
  entry jsonb not null,
  primary key (room, n)
);

-- Only the server (service_role key) touches these tables; browsers never talk to Supabase directly.
alter table rooms enable row level security;
alter table room_log enable row level security;
