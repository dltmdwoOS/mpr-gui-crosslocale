# 화면과 원문으로 확인하는 명칭 대응

아래 방향은 지시서의 오류 사례, 보존해야 하는 반례, 전수 검사에서 찾은 추가 유형으로 정했다. 모델이 맞힌 사례와 틀린 사례의 비율을 추정하는 표본으로 쓸 수 없다. 영어·일본어 등 실제 언어는 각 키의 마지막 두 칸을 질문 → 화면 순으로 읽는다. 번호는 원문 배열의 0부터 센 위치다.

각 표의 셀은 MCQ의 해당 필드 전체다. R은 병렬 QA 명칭, T는 화면 없이 번역한 명칭, C는 반대 조합이다. 긴 문구, 화면 원본, 패치 이유는 README의 cases.py로 다시 확인할 수 있다. 교정으로 변하지 않은 정상 대조와 입력을 고쳤더라도 주 분석에 넣을 수 없는 사례를 함께 싣는다.

## 279 · rel::3/clock_6.jpg::en::ja

취소를 기준으로 확인의 위치를 묻는 관계를 지킨다. 일본어에 먼저 등장한 대상을 그대로 첫 슬롯으로 간주하면 두 역할이 뒤집힌다. (본문, seed100, retained)

| 조건 | 기존 | 교정 |
|---|---|---|
| O | Where is the 'OK' button located relative to the 'Cancel' button? | 동일 |
| R | Where is the 'キャンセル' button located relative to the 'OK' button? | Where is the 'OK' button located relative to the 'キャンセル' button? |
| C | 「OK」ボタンに対して「Cancel」ボタンはどこにありますか？ | 「Cancel」ボタンに対して「OK」ボタンはどこにありますか？ |
| T | Where is the 'OK' button located relative to the 'キャンセル' button? | 동일 |
| F | 「キャンセル」ボタンに対して「OK」ボタンはどこにありますか？ | 동일 |

문항 근거는 items24.jsonl 280행, 화면 판정은 source_checks.csv 1676, 1681번 레코드에 있다. 패치 번호는 37, 38이다.

## 326 · rel::6/message_1.jpg::en::ja

최근 삭제한 메시지와 읽지 않은 메시지를 구별한다. 처음 제보된 100쌍의 바깥에서도 같은 순열 오류가 있었다. (본문, extra212, retained)

| 조건 | 기존 | 교정 |
|---|---|---|
| O | Where is the 'Recently Deleted' folder located in relation to 'Unread Messages' in the screenshot? | 동일 |
| R | Where is the '未開封メッセージ' folder located in relation to '最近削除した項目' in the screenshot? | Where is the '最近削除した項目' folder located in relation to '未開封メッセージ' in the screenshot? |
| C | 「Recently Deleted」のスクリーンショットにおける「Unread Messages」フォルダの位置はどこですか？ | 「Unread Messages」のスクリーンショットにおける「Recently Deleted」フォルダの位置はどこですか？ |
| T | Where is the '最近削除' folder located in relation to '未読メッセージ' in the screenshot? | 동일 |
| F | 「未開封メッセージ」のスクリーンショットにおける「最近削除した項目」フォルダの位置はどこですか？ | 동일 |

문항 근거는 items24.jsonl 327행, 화면 판정은 source_checks.csv 1958, 1963번 레코드에 있다. 패치 번호는 41, 42이다.

## 36 · rel::1/booking_5.jpg::en::ja

탭과 기준 두 개를 각각의 위치 관계에 연결한다. 명칭 개수와 왕복만 맞아도 역할 순환이 생길 수 있다. (본문, extra212, retained)

| 조건 | 기존 | 교정 |
|---|---|---|
| O | Where is the "Free cancellation" tab in relation to the "Sort" and "Filter" options? | 동일 |
| R | Where is the "並べ替え" tab in relation to the "絞り込み" and "キャンセル無料" options? | Where is the "キャンセル無料" tab in relation to the "並べ替え" and "絞り込み" options? |
| C | 「Free cancellation」と「Sort」オプションに対して「Filter」タブはどこにありますか？ | 「Sort」と「Filter」オプションに対して「Free cancellation」タブはどこにありますか？ |
| T | Where is the "無料キャンセル" tab in relation to the "並べ替え" and "フィルター" options? | 동일 |
| F | 「並べ替え」と「絞り込み」オプションに対して「キャンセル無料」タブはどこにありますか？ | 동일 |

문항 근거는 items24.jsonl 37행, 화면 판정은 source_checks.csv 218, 223번 레코드에 있다. 패치 번호는 2, 3, 4이다.

## 180 · rel::5/file_7.jpg::en::zh

앱의 버튼을 뜻한다. 앱 이름과 버튼 동작의 역할이 서로 다르다. (보기 A, extra212, retained)

| 조건 | 기존 | 교정 |
|---|---|---|
| O | The "Go" button for "WeChat Cleaner" | 동일 |
| R | The "微信专清" button for "前往" | The "前往" button for "微信专清" |
| C | “Go”的“WeChat Cleaner”按钮 | “WeChat Cleaner”的“Go”按钮 |
| T | The "走" button for "微信清理" | 동일 |
| F | “微信专清”的“前往”按钮 | 동일 |

문항 근거는 items24.jsonl 181행, 화면 판정은 source_checks.csv 1082, 1083번 레코드에 있다. 패치 번호는 25, 26이다.

## 84 · rel::5/file_3.jpg::en::zh

경고 문구를 그 문구가 들어 있는 섹션과 구별한다. (보기 B, extra212, retained)

| 조건 | 기존 | 교정 |
|---|---|---|
| O | Directly below the "Cloud storage is full" text in the "My cloud storage" section. | 동일 |
| R | Directly below the "我的云空间" text in the "云空间已满，无法上传新内容" section. | Directly below the "云空间已满，无法上传新内容" text in the "我的云空间" section. |
| C | 在“Cloud storage is full”部分中“My cloud storage”文本的正下方。 | 在“My cloud storage”部分中“Cloud storage is full”文本的正下方。 |
| T | Directly below the "云存储已满" text in the "我的云存储" section. | 동일 |
| F | 在“我的云空间”部分中“云空间已满，无法上传新内容”文本的正下方。 | 동일 |

문항 근거는 items24.jsonl 85행, 화면 판정은 source_checks.csv 506, 507번 레코드에 있다. 패치 번호는 10, 11이다.

## 303 · rel::1/booking_4.jpg::en::ja

부분 문구와 이를 포함하는 헤더를 구별한다. 문자열이 같아 보이는 부분이 있어도 지정된 구간을 따른다. (보기 D, extra212, open_included)

| 조건 | 기존 | 교정 |
|---|---|---|
| O | The text '...spend less' in the 'Travel more, spend less' header | 동일 |
| R | The text '旅して心に残る思い出をつくりましょう' in the '…思い出をつくりましょう' header | The text '…思い出をつくりましょう' in the '旅して心に残る思い出をつくりましょう' header |
| C | 「...spend less」ヘッダーの「Travel more, spend less」テキスト | 「Travel more, spend less」ヘッダーの「...spend less」テキスト |
| T | The text '...節約' in the 'もっと旅行して、節約' header | 동일 |
| F | 「旅して心に残る思い出をつくりましょう」ヘッダーの「…思い出をつくりましょう」テキスト | 동일 |

문항 근거는 items24.jsonl 304행, 화면 판정은 source_checks.csv 1820, 1825번 레코드에 있다. 패치 번호는 39, 40이다.

## 276 · rel::2/calendar_5.png::fr::en

프랑스어 아포스트로피 뒤까지 삭제 명칭에 포함한다. 별도로 화면 오른쪽 위의 Edit에 대해 오른쪽 요소라는 문항 자체에 문제가 있어 주 분석에는 넣지 않았다. (보기 A, extra212, confirmed_exclusion)

| 조건 | 기존 | 교정 |
|---|---|---|
| O | L'option 'Supprimer l'événement' | 동일 |
| R | L'option 'Delete Event'événement' | L'option 'Delete Event' |
| C | The 'Supprimer l' option | The 'Supprimer l'événement' option |
| T | L'option 'Delete'événement' | L'option 'Delete event' |
| F | The 'Delete Event' option | 동일 |

문항 근거는 items24.jsonl 277행, 화면 판정은 source_checks.csv 1662, 1658번 레코드에 있다. 패치 번호는 36이다.

## 55 · rel::3/clock_7.jpg::fr::en

Nuit d’été와 같이 이름 안에 아포스트로피가 들어가는 사례다. 번역 배열에 넘길 원문 길이까지 바뀐다. (본문, extra212, retained)

| 조건 | 기존 | 교정 |
|---|---|---|
| O | Quelle icône est positionnée directement à gauche de l'icône 'Nuit d'été' dans la barre de navigation inférieure ? | 동일 |
| R | Quelle icône est positionnée directement à gauche de l'icône 'Summer night'été' dans la barre de navigation inférieure ? | Quelle icône est positionnée directement à gauche de l'icône 'Summer night' dans la barre de navigation inférieure ? |
| C | Which icon is positioned directly to the left of the 'Nuit d' icon in the bottom navigation bar? | Which icon is positioned directly to the left of the 'Nuit d'été' icon in the bottom navigation bar? |
| T | Quelle icône est positionnée directement à gauche de l'icône 'Night'été' dans la barre de navigation inférieure ? | Quelle icône est positionnée directement à gauche de l'icône 'Summer Night' dans la barre de navigation inférieure ? |
| F | Which icon is positioned directly to the left of the 'Summer night' icon in the bottom navigation bar? | 동일 |

문항 근거는 items24.jsonl 56행, 화면 판정은 source_checks.csv 336, 332번 레코드에 있다. 패치 번호는 9이다.

## 238 · rel::6/health_3.jpg::en::fr

가장 높은 막대가 월요일이다. 월요일은 영어의 A와 프랑스어의 C에 있다. 후보 요일 집합도 달라 보기 문자만 바꿔 같은 실험으로 만들 수 없다. (보기 A, seed100, confirmed_exclusion)

| 조건 | 기존 | 교정 |
|---|---|---|
| O | Monday | 동일 |
| R | sam. | 동일 |
| C | Monday | 동일 |
| T | lundi | 동일 |
| F | sam. | 동일 |

문항 근거는 items24.jsonl 239행, 화면 판정은 source_checks.csv 1430, 1434번 레코드에 있다. 명칭 구간 패치 없음.

## 287 · rel::6/camera_5.jpg::en::ja

기존 명시적 순서 대응이 있어 유지했다. (본문, outside, retained)

| 조건 | 기존 | 교정 |
|---|---|---|
| O | Where is the 1x button located relative to the Natural Light label on the interface? | 동일 |
| R | Where is the 1x button located relative to the 自然光 label on the interface? | 동일 |
| C | 「Natural Light」ラベルに対して「1x」ボタンはどこにありますか？ | 동일 |
| T | Where is the 1x button located relative to the 自然の光 label on the interface? | 동일 |
| F | 「自然光」ラベルに対して「1x」ボタンはどこにありますか？ | 동일 |

문항 근거는 items24.jsonl 288행, 화면 판정은 source_checks.csv 1724, 1729번 레코드에 있다. 명칭 구간 패치 없음.

## 210 · rel::2/clock_4.png::zh::en

같은 한자 표기가 서로 다른 위치를 가리킬 수 있어 기존 대응을 유지했다. (본문, extra212, retained)

| 조건 | 기존 | 교정 |
|---|---|---|
| O | 哪个元素位于界面右上角“铃声”标题的左侧？ | 동일 |
| R | 哪个元素位于界面右上角“Sound”标题的左侧？ | 동일 |
| C | Which element is located directly to the left of the '铃声' title in the top right corner of the interface? | 동일 |
| T | 哪个元素位于界面右上角“Ringtone”标题的左侧？ | 동일 |
| F | Which element is located directly to the left of the 'Sound' title in the top right corner of the interface? | 동일 |

문항 근거는 items24.jsonl 211행, 화면 판정은 source_checks.csv 1263, 1262번 레코드에 있다. 명칭 구간 패치 없음.

## 348 · rel::6/sport_6.jpg::en::zh

수치와 활동명의 기존 명시적 대응은 그대로 보존했다. (본문, outside, retained)

| 조건 | 기존 | 교정 |
|---|---|---|
| O | What is the relative position of the activity that has the distance of 0.90KM compared to the activity labeled Pool Swim with 375M? | 동일 |
| R | What is the relative position of the activity that has the distance of 0.90公里 compared to the activity labeled 泳池游泳 with 375米? | 동일 |
| C | 距离为0.90KM的活动相对于标记为Pool Swim375M的活动的相对位置是什么？ | 동일 |
| T | What is the relative position of the activity that has the distance of 0.90KM compared to the activity labeled 游泳池 with 375M? | 동일 |
| F | 距离为0.90公里的活动相对于标记为泳池游泳375米的活动的相对位置是什么？ | 동일 |

문항 근거는 items24.jsonl 349행, 화면 판정은 source_checks.csv 2090, 2091번 레코드에 있다. 명칭 구간 패치 없음.

## 38 · rel::2/map_7.png::ja::en

일본어 지도 앱의 명칭과 동작 범위를 함께 본다. (본문, outside, retained)

| 조건 | 기존 | 교정 |
|---|---|---|
| O | 「マップ」に追加ボタンの右側にある要素はどれですか？ | 동일 |
| R | 「Add to Maps」に追加ボタンの右側にある要素はどれですか？ | Add to Mapsボタンの右側にある要素はどれですか？ |
| C | Which element is located directly to the right of the 'マップ' button in the pop-up dialog? | Which element is located directly to the right of the '「マップ」に追加' button in the pop-up dialog? |
| T | 「Map」に追加ボタンの右側にある要素はどれですか？ | Add to Mapボタンの右側にある要素はどれですか？ |
| F | Which element is located directly to the right of the 'Add to Maps' button in the pop-up dialog? | 동일 |

문항 근거는 items24.jsonl 39행, 화면 판정은 source_checks.csv 235, 230번 레코드에 있다. 패치 번호는 74이다.

## 106 · rel::4/Youtube_5.jpg::fr::en

제목 내부의 따옴표로 인해 앞부분만 치환되던 문제를 고쳤다. (보기 C, outside, retained)

| 조건 | 기존 | 교정 |
|---|---|---|
| O | Vidéos "J'aime" | 동일 |
| R | Vidéos "Liked videos" | Liked videos |
| C | J'aime | Vidéos "J'aime" |
| T | Vidéos "Like" | Liked videos |
| F | Liked videos | 동일 |

문항 근거는 items24.jsonl 107행, 화면 판정은 source_checks.csv 642, 638번 레코드에 있다. 패치 번호는 88이다.

## 239 · rel::2/weather_4.png::en::ja

인용부호가 없는 시간대별 예보 명칭을 다른 언어의 같은 절과 대응했다. (보기 A, outside, open_included)

| 조건 | 기존 | 교정 |
|---|---|---|
| O | The hourly forecast | 동일 |
| R | The hourly forecast | The 1時間ごとの天気予報 |
| C | 1時間ごとの天気予報 | hourly forecast |
| T | The hourly forecast | The 時間予報 |
| F | 1時間ごとの天気予報 | 동일 |

문항 근거는 items24.jsonl 240행, 화면 판정은 source_checks.csv 1436, 1441번 레코드에 있다. 패치 번호는 142, 147, 148, 153, 202, 207이다.

## 11 · rel::6/sport_8.jpg::en::zh

화면의 지표 제목인 운동을 새로 대응했다. 일반 묘사로도 볼 수 있어 추가분을 뺀 민감도 분석을 함께 제공한다. (보기 D, outside, retained)

| 조건 | 기존 | 교정 |
|---|---|---|
| O | Exercise graph | 동일 |
| R | Exercise graph | 锻炼 graph |
| C | 锻炼图表 | Exercise图表 |
| T | Exercise graph | 锻炼 graph |
| F | 锻炼图表 | 동일 |

문항 근거는 items24.jsonl 12행, 화면 판정은 source_checks.csv 68, 69번 레코드에 있다. 패치 번호는 190, 191, 196, 197이다.
