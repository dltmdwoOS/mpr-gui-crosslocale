# 본문 전용 정렬 v1

원문 질문·보기와 화면 이미지에서 시작해 Qwen3-VL의 A–D 응답을 저장한다. PP-OCRv5 Mobile은 화면을 읽고, 고정 Gemma 3 12B는 질문 본문의 GUI 이름을 추출한다. CPU LaBSE가 OCR 목록의 1위 후보를 고르면, 코드가 검증된 본문 위치에만 치환을 적용한다. 보기는 원문과 동일하다.

개발 실험에서 선택한 기존 Gemma 프롬프트, 한 번의 JSON 형식 재시도, OCR 언어별 가중치와 체크섬, LaBSE의 CLS·dense·tanh·L2 정규화, Qwen3-VL의 revision·코드·환경을 [동결 설정](../configs/stem_only_v1.json)에 기록했다. 매칭에는 점수 하한이나 1·2위 점수차 규칙이 없다. 원문 이름이 화면 목록에 이미 있거나, 숫자·식별자가 바뀌거나, 치환 위치가 서로 겹치면 해당 치환을 건너뛴다. 본문 추출과 화면 인식은 독립적으로 수행하며, 별도 text-dependency 라우팅은 없다.

## 실행

저장소 루트에서 실행한다. `.venv`와 `.venv-ocr-gpu`는 설정의 `packages.inference`와 `packages.ocr`에 맞춘 Linux CUDA 환경이다. OCR에는 기존 [Paddle CUDA 요구사항](../requirements-ocr-gpu.txt)과 CUDA 13용 Paddle 3.3.0을 사용한다. Gemma와 Qwen은 분리된 프로세스에서 순차 실행한다. 저장소 이력에서 설정에 고정된 solver commit을 읽을 수 있어야 한다.

```bash
PYTHONPATH=01_code/src .venv/bin/python -u -m followup_rel_4lang.method_dev.stem_only.pipeline --input path/to/mcq.jsonl --data-root "$PWD" --out followup_rel_4lang/method_dev/artifacts/stem_only_run
```

입력은 JSONL 또는 JSONL.gz다. `source_language`와 `gui_language`에는 `en`, `fr`, `ja`, `ru`, `th`, `zh`를 쓴다. 화면 경로는 `--data-root` 아래에 둔다. `image_sha256`은 선택 필드이며 지정하면 실제 파일과 대조한다. 정확도를 계산할 때만 `gold_answer`를 제공한다.

```json
{"pair_id":"example-en-ja","source_language":"en","gui_language":"ja","image_path":"assets/example.png","question_stem":"Which tab is next to “Settings”?","options":{"A":"The blue tab","B":"The red tab","C":"The left tab","D":"The right tab"},"gold_answer":"A"}
```

기본 캐시는 `/home/jovyan/seungjae/.cache`다. 다른 개인 캐시나 OCR Python 경로는 `--cache`와 `--ocr-python`으로 지정한다. 가중치가 빠져 있을 때는 `--download`를 붙이면 필요한 모델 파일을 같은 캐시에 채운다. 이미 있는 파일은 재사용한다. Gemma 신규 다운로드에는 해당 체크포인트에 접근할 수 있는 Hugging Face 계정이 필요하다.

## 결과와 재개

- `results.jsonl`에는 원문 본문, 수정된 본문, 원문 보기, 치환과 보류 내역, 실제 응답을 기록한다.
- `summary.json`은 입력 수, 편집 수, 응답 파싱 수, 라벨이 제공된 쌍의 정확도를 집계한다.
- `journal.sqlite`에는 화면·원문별 중간 결과와 solver 배치를 보존한다. 같은 명령을 다시 실행하면 완료한 화면 인식, 이름 추출과 풀이를 재사용한다.
- `manifest.json`의 입력·코드·설정 해시로 재개를 검사한다. 입력이나 코드가 바뀌면 새 출력 폴더를 사용한다. 실행 단계는 `run.log`에서 확인한다.
