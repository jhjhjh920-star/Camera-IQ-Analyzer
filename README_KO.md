# Camera IQ Analyzer

**Noise, Texture & Edge Analysis for Camera Image Quality Evaluation**

[English](README.md) · [화면](docs/screens.md) · [검증 사례](docs/validation.md)

## 1. 프로젝트 개요

Windows에서 세 조건의 동일 ROI를 비교해 암부 Noise 억제와 Fine Detail 손실 가능성을 함께 검토하는 도구입니다. 여기서는 공개 사진의 Texture 분석과 인공 입력 시험을 실행할 수 있습니다. [설치 및 실행](#9-설치) 후 `replay_coffee.py`로 시작하세요.

![Windows 앱에서 동일 ROI와 Texture 그래프를 비교하는 화면](docs/screenshots/selection.png)

설치 후 저장소 루트의 PowerShell에서 `& .\.venv\Scripts\python.exe -I -B .\replay_coffee.py`를 실행하면 T3 두 ROI를 다시 측정한다.

## 2. 기획 배경

Qualcomm 및 Samsung System LSI 플랫폼에서 촬영 조건과 화각을 맞춰 NR·EE Tuning 전후를 비교했다. 이 경험을 바탕으로 같은 위치의 Noise, Fine Detail, Edge를 함께 살피는 도구를 기획했다. 도구의 실영상 비교에는 같은 입력에 Gaussian NR을 적용했다. 상용 ISP나 고객사 프로그램의 내부 동작은 재현하지 않는다.

## 3. 주요 기능

|범위|확인할 수 있는 내용|
|---|---|
|Windows v0.4.3 전체 앱|Manual ROI, Zoom·Pan 동기화, Histogram, Line Profile, Difference Map, Results, CSV·그래프 저장. GUI는 화면으로 소개한다.|
|여기서 실행|coffee.png에서 두 ROI × 세 조건의 Spatial SD, Band RMS, Texture Response 재계산. 인공 Reference 쌍 CLI와 시험 82건 실행.|
|기존 기록|나머지 57조합의 상태와 제한 사유, 과거 전체 대조 결과. 다른 8장과 전체 앱은 포함하지 않는다.|

## 4. 실제 화면

[실제 화면 4장](docs/screens.md)에서 Manual ROI, Results와 Edge 제한을 확인할 수 있다. 선택 화면의 R2는 Field T3/T2와 좌표가 같다.

<details>
<summary>전체 화면 · Results · Edge Profile 펼치기</summary>

![RGB 입력과 전체 화면](docs/screenshots/open.png)

![T3/T2와 좌표가 같은 R2의 Texture Response](docs/screenshots/results.png)

![Edge의 유효 Contrast를 확보하지 못해 N/A로 표시한 별도 사례](docs/screenshots/edge-na.png)

</details>

## 5. 분석 순서

세 조건에서 좌표·크기·방향을 고정한다. 동일 배율의 Y′를 보고 측정 상태를 확인한 뒤 육안 변화와 수치를 대조한다. 처리 후 폭이 있어도 원본 폭이 없으면 상대 변화율은 구할 수 없다.

### 5.1. 목재 명부와 암부 비교

같은 목재 표면에서 밝기에 따라 Texture가 다르게 변하는지 확인하기 위해 명부 T1과 암부 T2를 선택했습니다. 두 ROI의 Original 평균 Y′는 각각 0.511과 0.365입니다.

|Texture Response|Original|Weak NR|Strong NR|
|---|---:|---:|---:|
|T3/T1|1.00000|0.82433|0.32334|
|T3/T2|1.00000|0.85048|0.40865|

Strong NR에서 명부의 감소 폭이 더 컸습니다. 같은 배율로 Fine Detail 손실과 Sharpness 저하 여부를 살피고, 암부의 평탄한 ROI에서 Noise 감소 효과도 확인해야 합니다. 별도 장면 S2/E2의 Edge Width는 N/A → 5.415 → 6.604 px입니다. Original 교차점 중복으로 변화율 판단을 유보했습니다. [상세 근거](docs/validation.md)

## 6. 측정 방법

Original은 입력에 추가 처리가 없는 상태다. Weak NR과 Strong NR은 Y′ 전체에 각각 σ 0.5 px, 1.2 px의 Gaussian 필터를 적용한다. Spatial SD에는 장면 구조가 포함된다. Texture Response는 처리 대역을 원본 대역에 투영한 계수다. Edge Width는 법선 방향의 10%와 90% 교차점 사이 거리다.

## 7. 검증 결과

[All63_v1.csv](results/All63_v1.csv)의 **result=PASS 63건은 기존 기록과 일치했다는 뜻**이다. availability 기준으로는 50건이 measured, 13건이 N/A다. 원본 Texture 신호 부족 6건, Edge 기준부 불안정 6건, 교차점 중복 1건이다. 기존 Windows 재실행에서 9장·21 ROI·3조건의 2,685셀을 대조해 차이 0건을 확인했다. 이번 공개 예제의 6건은 이 63건에 포함된다.

## 8. 한계

확인한 범위는 결과 재현성이다. 절대 정확도, 상용 ISP 성능과 업무시간 단축률은 미입증이다. Spatial SD로 Sensor Noise만 분리할 수 없다. Texture Response를 Detail 보존율로, Edge Width를 MTF로 환산할 수 없다. 육안 평가와 양산 조건 채택은 미확정이다. 전체 Field 입력과 보호 자료는 제외했다.

## 9. 설치

Windows 11의 64비트 CPython 3.13.7과 저장소 루트의 PowerShell을 기준으로 한다. 기능 시험에서 Windows 프로세스 카운터를 사용한다. 새 가상환경에 고정 버전을 설치한다.


```powershell
python -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements.txt
& $py -m pip check
```

Windows 11 x64 · Python 3.13.7 · NumPy 2.5.5 · SciPy 1.18.1 · Pillow 13.0.0 · opencv-python-headless 5.1.0.95

Windows 메모리 검사에 kernel32와 psapi를 사용합니다. Linux와 macOS 전체 실행은 미검증입니다. 공개 입력은 지정된 사진과 인공 시험에 한정합니다. 기존 기록과 정확히 대조하며 허용오차를 적용하지 않습니다. 환경별 미세 차이가 발생하면 출력된 차이와 버전을 확인한 후 원인을 구분하세요.

## 10. 빠른 시작

첫 실행은 사진을 다시 읽어 [T3 기록](results/T3.csv)과 대조한다. MATCH 6행과 종료 코드 0이 기대값이다. 다음 세 명령은 별도 인공 입력을 사용한다. 마지막 명령은 상태만 집계한다. 다른 환경에서 차이가 나면 CHECK 행을 확인한다.

```powershell
& $py -I -B .\replay_coffee.py
$out = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
New-Item -ItemType Directory -Path $out | Out-Null
& $py -B .\src\Phase02B\real_iq.py demo --out (Join-Path $out 'demo')
& $py -B .\src\Phase02B\test_phase02a.py (Join-Path $out 'contract')
& $py -B .\src\Phase02B\test_phase02b.py (Join-Path $out 'functional')
Import-Csv .\results\All63_v1.csv | Group-Object availability,reason | Select-Object Count,Name
```

## 11. 폴더 구성

[replay_coffee.py](replay_coffee.py) → [relative.exploratory](src/Camera_IQ_Analyzer/relative.py) → [iq_metrics](src/Phase02B/iq_metrics.py)

- [src](src/)에 측정 모듈, CLI, 가상 ROI 설정과 테스트 2개를 기존 import 구조대로 함께 둔다.
- [examples](examples/)에 실제 화면의 입력 사진이 있다.
- [docs](docs/)에서 화면과 측정 근거를 설명한다.
- [results](results/)에 Field 상태표와 [T3 측정표](results/T3.csv)가 있다.

## 12. 본인 기여와 AI 활용

실무 문제를 정의하고 비교 절차, ROI 요구사항, 측정 불가 처리와 검토 기준을 정했다. Python과 GUI 구현, 테스트 코드, 반복 대조와 문서화에는 AI를 활용했다. 제품별 목표에 따른 설정 판단에는 직접 검토가 더 필요하다.

## 13. 출처와 이용 조건

[제3자 고지](THIRD_PARTY_NOTICES.md)를 참조한다. 프로젝트 자체에 별도 재사용 라이선스를 부여하지 않았다. 고객사 사진·내부 설정·양산 데이터는 포함하지 않는다.
