from textwrap import dedent

import pytest

from scripts.check_function_names import name_errors


@pytest.mark.parametrize(
    ("name", "query", "fetch", "expected_error"),
    [
        ("locked_upload_time", "select uploaded_at from photos for update", True, True),
        ("find_uploaded_at", "SELECT uploaded_at FROM photos FOR NO KEY UPDATE", True, True),
        ("select_uploaded_at_for_update", "select uploaded_at from photos for update", True, False),
        ("lock_owner_for_photo_write", "select id from users for no key update", False, False),
        ("find_uploaded_at", "select uploaded_at from photos -- for update", True, False),
        ("find_label", "select 'for update' as label", True, False),
    ],
)
def test_조회값과_행_잠금을_함께_가진_함수만_이름을_검사한다(name, query, fetch, expected_error):
    result = "return cursor.fetchone()" if fetch else "return None"
    source = dedent(f"""\
        class PhotoRepository:
            def {name}(self):
                cursor = self.connection.execute({query!r})
                {result}
        """)
    assert bool(list(name_errors("photos/repository.py", source))) == expected_error


def test_이전_이름은_해당_도메인의_함수_정의에서만_막는다():
    source = dedent("""\
        class PhotoCollection:
            def check_ids(self): pass
        class OtherCollection:
            def check_ids(self): pass
        """)
    errors = list(name_errors("photos/models.py", source))
    assert len(errors) == 1
    assert errors[0][0] == 2
    assert "reject_duplicate_photo_ids" in errors[0][1]
    assert list(name_errors("other/models.py", source)) == []


@pytest.mark.parametrize(
    ("source", "expected_error"),
    [
        ("[p.id for p in photos]", True),
        ("for p in self.photos: print(p)", True),
        ("[photo.id for photo in photos]", False),
        ("[x for x in coordinates]", False),
    ],
)
def test_사진_목록의_원소를_한_글자로_줄이지_않는다(source, expected_error):
    errors = list(name_errors("photos/models.py", source))
    assert bool(errors) == expected_error
    if expected_error:
        assert "photo" in errors[0][1]
