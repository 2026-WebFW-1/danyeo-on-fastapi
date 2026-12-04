create table users (
    id uuid primary key default gen_random_uuid(),
    email text not null,
    name text,
    password_hash text not null
);

create unique index users_email_idx on users (lower(email));

create table sessions (
    token_hash bytea primary key,
    user_id uuid not null references users (id) on delete cascade,
    expires_at timestamptz not null
);

create index sessions_user_id_idx on sessions (user_id);
