create table users (
    id uuid primary key default gen_random_uuid(),
    email text not null,
    name text,
    password_hash text not null
);

create unique index users_email_idx on users (lower(email));
