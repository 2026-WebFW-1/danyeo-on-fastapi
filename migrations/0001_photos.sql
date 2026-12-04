create table photos (
    id           varchar(32)     primary key,
    owner_id     uuid            not null,
    content_hash char(64)        not null,
    file_name    varchar(255)    not null,
    taken_at     timestamp,
    utc_offset   varchar(6),
    lat          double precision check (lat between -90 and 90),
    lng          double precision check (lng between -180 and 180),
    uploaded_at  timestamptz       not null default now(),

    constraint uk_photos_owner_hash unique (owner_id, content_hash),
    constraint ck_photos_lat_lng check ((lat is null) = (lng is null))
);
