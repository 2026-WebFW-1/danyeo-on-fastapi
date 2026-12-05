create table photos (
    owner_id uuid not null references users (id) on delete cascade,
    id text not null,
    file_name text not null,
    file_key text,
    taken_at timestamp without time zone,
    utc_offset text,
    lat double precision check (lat between -90 and 90),
    lng double precision check (lng between -180 and 180),
    uploaded_at timestamptz not null default now(),
    primary key (owner_id, id),
    check ((lat is null) = (lng is null))
);

create table photo_images (
    owner_id uuid not null,
    photo_id text not null,
    size text not null check (size in ('full', 'thumb')),
    primary key (owner_id, photo_id, size),
    foreign key (owner_id, photo_id) references photos (owner_id, id) on delete cascade
);
