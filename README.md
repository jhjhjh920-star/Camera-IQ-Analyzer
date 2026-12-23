# Camera IQ Analyzer

**Noise, Texture & Edge Analysis for Camera Image Quality Evaluation**

[한국어](README_KO.md) · [Quick start](#10-quick-start) · [Validation cases](docs/validation.md)

## 1. Project overview

This Windows tool keeps the same ROI in view while you check whether stronger NR suppresses shadow Noise at the expense of Fine Detail. Run the coffee measurements and synthetic checks here. [Install the dependencies](#9-installation), then run `replay_coffee.py`.

![Windows application with synchronized ROI views and a Texture plot](docs/screenshots/selection.png)

After installation, run `& .\.venv\Scripts\python.exe -I -B .\replay_coffee.py` from the repository root in PowerShell to measure both T3 regions.

## 2. Background

On Qualcomm and Samsung System LSI platforms, I evaluated changes in NR and EE under matched capture conditions and framing. I designed this tool to compare Noise, Fine Detail and Edge behavior in fixed regions. The exercise uses Gaussian NR on the same input. It does not model a commercial ISP or reproduce a customer tool.

## 3. Key features

|Scope|What you can inspect|
|---|---|
|Full Windows application v0.4.3|Manual ROI, synchronized Zoom and Pan, Histogram, Line Profile, Difference Map, Results, CSV and plot export. Screenshots illustrate the GUI.|
|Runnable here|Recompute Spatial SD, Band RMS and Texture Response for two coffee.png ROIs and three conditions. Run the artificial Reference pair CLI and 82 checks.|
|Previous records|Status and reasons for the other 57 combinations and the prior comparison totals. The other eight photos and full application are excluded.|

## 4. Application preview

[Four actual captures](docs/screens.md) show Manual ROI, Results and an Edge limitation. R2 in the selection view shares the coordinates of Field T3/T2.

<details>
<summary>See the input, Texture results and an unavailable Edge measurement</summary>

![Application layout and RGB input](docs/screenshots/open.png)

![Results for R2 at the same location as T3/T2](docs/screenshots/results.png)

![Insufficient Contrast in the selected Edge direction, separate from S2/E2](docs/screenshots/edge-na.png)

</details>

## 5. Analysis workflow

Keep the same coordinates, size and direction for all three conditions. Compare Y′ at the same scale, inspect the measurement status and review any visible changes alongside the values. A missing baseline can invalidate a relative change even when a processed width is available.

### 5.1. Image quality case study

We sampled a lighter and a darker patch of the same wooden surface to check how Texture changes across tones. Mean Original Y′ was 0.511 and 0.365 respectively.

|Texture Response|Original|Weak NR|Strong NR|
|---|---:|---:|---:|
|T3/T1|1.00000|0.82433|0.32334|
|T3/T2|1.00000|0.85048|0.40865|

Response fell further in the lighter ROI under Strong NR. Check Fine Detail and Sharpness at equal zoom, then inspect shadow Noise in a flat area. In a separate scene, S2/E2 Edge Width went from N/A to 5.415 and 6.604 px. Multiple Original crossings prevent a relative comparison. [Case notes](docs/validation.md)

## 6. Measurement method

Original means no added filtering. Weak NR and Strong NR apply a Gaussian filter to the full Y′ frame with σ 0.5 px and 1.2 px, respectively. Spatial SD includes scene structure. Texture Response projects the processed band onto the original band. Edge Width is the distance from the 10% to the 90% crossing along the Edge normal.

## 7. Validation results

In [All63_v1.csv](results/All63_v1.csv), **63 result=PASS entries mean agreement with prior records**. By availability, 50 were measured and 13 were N/A. Six had insufficient original Texture signal, six had unstable Edge plateaus and one had ambiguous crossings. The previous Windows replay compared 2,685 cells across nine images, 21 ROIs and three conditions with zero differences. The six public example rows are a subset of the 63.

## 8. Measurement limitations

This checks repeatability. Absolute accuracy, commercial ISP performance and time savings remain unproven. Spatial SD does not isolate Sensor Noise. Texture Response cannot be read as a Detail retention percentage, and Edge Width is not MTF. No visual preference or production setting has been selected. The full Field input set and locked data are excluded.

## 9. Installation

Run PowerShell from the repository root using 64-bit CPython 3.13.7 on Windows 11. The functional tests use Windows process counters. Install the pinned packages in a new environment.


```powershell
python -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements.txt
& $py -m pip check
```

Windows 11 x64 · Python 3.13.7 · NumPy 2.5.5 · SciPy 1.18.1 · Pillow 13.0.0 · opencv-python-headless 5.1.0.95

Memory checks use kernel32 and psapi. Full runs on Linux and macOS are unverified. Use only the included photo and synthetic inputs. Comparison is exact. Small environment-dependent differences can fail the check. Review the printed values and versions before diagnosing an algorithm error.

## 10. Quick start

The first command reads the photo and checks [T3 readings](results/T3.csv). Expect six MATCH rows and exit code 0. The next three Python commands use separate artificial inputs. The last command counts archived statuses. Inspect CHECK rows if the environment produces a difference.

```powershell
& $py -I -B .\replay_coffee.py
$out = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
New-Item -ItemType Directory -Path $out | Out-Null
& $py -B .\src\Phase02B\real_iq.py demo --out (Join-Path $out 'demo')
& $py -B .\src\Phase02B\test_phase02a.py (Join-Path $out 'contract')
& $py -B .\src\Phase02B\test_phase02b.py (Join-Path $out 'functional')
Import-Csv .\results\All63_v1.csv | Group-Object availability,reason | Select-Object Count,Name
```

## 11. Project structure

[replay_coffee.py](replay_coffee.py) → [relative.exploratory](src/Camera_IQ_Analyzer/relative.py) → [iq_metrics](src/Phase02B/iq_metrics.py)

- [src](src/) contains the measurement modules, CLI, virtual ROI configuration and two test scripts kept together for their imports.
- [examples](examples/) contains the source image used for the application preview.
- [docs](docs/) explains the screens and measurements.
- [results](results/) contains the Field status records and [T3 readings](results/T3.csv).

## 12. Developer contribution

I defined the engineering problem, comparison workflow, ROI requirements, handling of invalid measurements and review criteria. AI assisted with Python and GUI implementation, test scripts, repeatable checks and documentation. The candidate settings still need hands-on review against a product target.

## 13. Data sources and third-party notices

See [third-party notices](THIRD_PARTY_NOTICES.md). No project reuse license is granted. No customer images, proprietary settings or production data are included.
