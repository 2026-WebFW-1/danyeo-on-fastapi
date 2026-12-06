create table correction_save_requests (
    owner_id uuid not null references users (id) on delete cascade,
    request_id text not null,
    correction_id text,
    original_photo_ids text[] not null,
    primary key (owner_id, request_id),
    foreign key (owner_id, correction_id) references corrections (owner_id, id)
        on delete set null (correction_id)
);

create index correction_save_requests_by_correction on correction_save_requests (owner_id, correction_id);

insert into correction_save_requests (owner_id, request_id, correction_id, original_photo_ids)
select c.owner_id, c.id, c.id, array(
    select cp.photo_id from correction_photos cp
    where cp.owner_id = c.owner_id and cp.correction_id = c.id order by cp.seq
)
from corrections c;
