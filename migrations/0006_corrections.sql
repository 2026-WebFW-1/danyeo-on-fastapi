create table corrections (
    owner_id uuid not null references users (id) on delete cascade,
    id text not null,
    type text not null check (type in ('rename', 'exclude', 'mode', 'split', 'transit', 'merge', 'home', 'place')),
    name varchar(100),
    mode text check (mode in ('flight', 'train', 'car')),
    created_at timestamptz not null default now(),
    primary key (owner_id, id),
    check ((type = 'rename') = (name is not null)),
    check ((type = 'mode') = (mode is not null))
);

create index corrections_application_order on corrections (owner_id, created_at, id);

create table correction_photos (
    owner_id uuid not null,
    correction_id text not null,
    seq integer not null check (seq >= 0),
    photo_id text not null,
    primary key (owner_id, correction_id, seq),
    unique (owner_id, correction_id, photo_id),
    foreign key (owner_id, correction_id) references corrections (owner_id, id) on delete cascade,
    foreign key (owner_id, photo_id) references photos (owner_id, id) on delete cascade
);

create index correction_photos_by_photo on correction_photos (owner_id, photo_id);
