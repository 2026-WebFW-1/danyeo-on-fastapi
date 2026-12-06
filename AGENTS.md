# 함수와 변수 이름

함수를 만들거나 바꿀 때는 먼저 호출부 한 줄을 써 본다. 이름과 인자에서 무엇을 어떤 조건으로 읽거나 바꾸는지, 호출자가 알아야 할 부수 효과가 드러나야 한다.

- ID 또는 파일명으로 후보만 읽고 서비스에서 중복을 판정한다면 저장소 함수는 `find_candidates_by_id_or_file_name`처럼 후보를 돌려준다고 쓴다.
- 값을 읽으면서 행을 잠그는 함수는 `select_uploaded_at_for_update(photo_id)`처럼 읽는 값과 잠금을 함께 표시한다. 누락된 값만 채우는 쓰기는 `fill_missing`처럼 적용 범위를 드러낸다.
- 검증 함수는 거부하는 조건이나 검증할 관계를, 변환 함수는 결과의 용도를 드러낸다. `reject_duplicate_photo_ids`, `request.to_save_inputs()`, `PhotoResponse.from_dto(photo)`처럼 호출부에 이미 있는 정보는 이름에 되풀이할 필요가 없다.

- 목록의 한 항목에는 도메인 단수명을 쓴다. `for photo in photos`처럼 반복문과 컴프리헨션에서도 이름을 풀어 쓴다.

로컬과 CI에서 `uv run python -m scripts.check_function_names`를 실행한다. 이 검사는 사진 코드에서 바로잡은 함수 이름, 값을 반환하는 행 잠금 조회, 사진 목록을 직접 순회하는 한 글자 변수를 검사한다. 새 도메인 용어, 후보와 확정 결과의 차이, 실제 쓰기 범위는 PR에서 구현과 대조한다.
