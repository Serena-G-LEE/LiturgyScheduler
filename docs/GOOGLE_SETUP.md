# Google 시트 연결 설정

이 과정은 관리자 Google 계정으로 직접 진행해야 합니다. 비밀번호·인증 코드·토큰을 대화에 붙여 넣지 마세요. 프로그램은 Google 비밀번호를 받지 않습니다.

## 1. Google Cloud 설정

1. https://console.cloud.google.com/ 에서 프로젝트를 생성하거나 선택합니다. 서버나 VM은 생성하지 않습니다.
2. API 라이브러리에서 **Google Sheets API**를 활성화합니다.
3. Google Auth Platform에서 앱 이름·지원 이메일·대상을 설정합니다. 개인 Google 계정이라면 외부(External) 대상이 필요할 수 있습니다. 조직 내부 전용은 해당 Workspace 조건을 충족할 때만 선택합니다.
4. 테스트 상태라면 관리자 계정을 테스트 사용자에 추가합니다. 외부 앱 테스트 상태에서는 일부 권한의 갱신 토큰이 7일 후 만료될 수 있으며, 이때 계정 연결을 다시 해야 합니다. 배포 상태·검증 요구는 Google 콘솔과 아래 공식 정책을 확인하세요.
5. 데이터 액세스 범위에 `https://www.googleapis.com/auth/spreadsheets`를 설정합니다. 이 범위는 선택 시트 한 개만으로 제한되지 않습니다. 앱은 입력한 시트 ID와 세 시트만 읽고, 편성표의 지정 셀만 씁니다. 관리용 계정에 필요한 문서만 공유하면 노출 범위를 줄일 수 있습니다.
6. OAuth 클라이언트 ID를 만들고 애플리케이션 유형을 **데스크톱 앱**으로 선택합니다. JSON을 다운로드합니다.

Google Sheets API는 추가 API 사용 요금이 없고 사용량 제한이 있습니다. Google 계정 저장 용량 등 다른 상품 조건은 별도입니다.

## 2. 프로그램 연결

1. `구글 연결` 탭 → `OAuth JSON 등록`으로 다운로드한 파일을 선택합니다. 설정 파일이 프로젝트의 `credentials/client_secret.json`으로 복사됩니다.
2. `Google 계정 연결`을 누릅니다. 기본 브라우저에서 **실제 시트 편집 권한이 있는 계정**으로 로그인하고 권한을 승인합니다.
3. 앱은 `127.0.0.1`의 임시 포트에서 인증 응답만 받습니다. 외부에서 접근하는 서버가 아니며 최대 3분 후 닫힙니다.
4. `시트 가져오기`를 누릅니다. 공개 읽기 가능한 시트라도 편집에는 계정 승인이 필요합니다.
5. 구성원 자격과 배정을 검토하고, `배정 검토` 탭에서 반영을 실행합니다.

인증 토큰은 `credentials/token.dpapi`에 현재 Windows 사용자용 DPAPI 암호화로 저장됩니다. Windows 사용자 프로필에 접근할 수 없는 제한된 실행 환경에서는 암호화가 실패할 수 있습니다. 평문 토큰으로 우회하지 않습니다. 일반 Windows 사용자 세션에서 실행하고 다시 연결하세요.

초기 구현 환경에서는 네트워크와 사용자 DPAPI 프로필 접근이 제한되어 실제 Google 인증·쓰기 검증을 수행하지 못했습니다. 설정 후 **테스트용 시트 복사본**에서 먼저 가져오기와 반영을 검증하세요. 실제 운영 시트를 임의로 수정하거나 테스트 데이터로 채우지 않았습니다.

## 연결 해제와 문제 해결

- `연결 해제`는 로컬 토큰을 삭제합니다. Google 계정 자체의 앱 접근 권한 철회는 https://myaccount.google.com/connections 에서 별도로 처리합니다.
- HTTP 403: 계정의 시트 편집 권한, Sheets API 활성화 여부, 동의한 범위를 확인합니다.
- HTTP 429: 요청 한도입니다. 잠시 뒤 다시 가져옵니다. 쓰기는 결과 확인 후 재시도합니다.
- 토큰 만료: `Google 계정 연결`을 다시 진행합니다.
- 시트 변경 경고: 최신 시트를 다시 가져와 초안을 계산합니다. 가져온 후 사용자가 응답했거나 다른 관리자가 편성표를 바꾸면 반영을 중단합니다.
- 읽기 확인 직후~쓰기 직전의 변경까지 원자적으로 막는 기능은 없습니다. 반영하는 동안 공동 편집을 멈추세요.

## 공식 문서

- Python 연결 안내: https://developers.google.com/workspace/sheets/api/quickstart/python
- 데스크톱 OAuth·PKCE: https://developers.google.com/identity/protocols/oauth2/native-app
- 토큰 만료 정책: https://developers.google.com/identity/protocols/oauth2#expiration
- 셀 일괄 기록: https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets.values/batchUpdate
- 사용량·요금: https://developers.google.com/workspace/sheets/api/limits
