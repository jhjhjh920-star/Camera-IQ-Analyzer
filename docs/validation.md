# Reading the evidence

**Agreement and measurement availability are separate.** All 63 archived rows matched the previous run, including 13 N/A decisions. Only 50 rows have availability=measured. The 2,685-cell comparison covered the original per-scene exports. It cannot establish absolute accuracy.

Run [replay_coffee.py](../replay_coffee.py) on Windows for T3/T1 and T3/T2. It checks the photo digest, loads [the original rectangles](../examples/Regions.json), calls engine.frame and relative.exploratory in mode B and compares each returned field with T3.csv by ROI and condition. The comparison uses exact text representations, without a tolerance. The six rows are part of the 50 measured rows. An artificial pair demo exercises a different path.

|ROI · top left|Original|Weak NR|Strong NR|
|---|---:|---:|---:|
|T1 · (16, 242)|1.0|0.8243297351379141|0.3233398890821102|
|T2 · (507, 277)|1.0|0.8504802386195225|0.4086451548525801|

Both regions are 64 × 64 px. T2 matches the selected R2 in the screenshot. Review Fine Detail separately in both regions before choosing an NR setting. Spatial SD is the population standard deviation of Y′ inside the ROI. Contrast and scene structure can affect it.

## Runtime boundary

The release bridge accepts only the pinned example. It checks the input bytes by SHA-256 before decoding and checks the ROI file at replay entry. No protected dataset discovery runs. Direct CLI use is limited to demo. The test harness uses synthetic fixtures. Imported functions are not an access-control boundary.

PASS in All63 means archive agreement, including 6 low-energy, 6 unstable-plateau and 1 ambiguous-crossing N/A rows. Replay compares strings for every returned field with no tolerance. Review CHECK output and library versions for possible rounding differences before attributing a mismatch to the algorithm. Any tolerance study would require a separate predeclared protocol.

The Field records use one input per scene. Original has no additional filter. Weak NR and Strong NR use σ 0.5 and 1.2 px on Y′, with reflect borders and truncate 4. The virtual pair demo uses a Reference and tests a separate path.

## T3 / T1 · Texture

1. Examine whether Fine Detail is still distinguishable on the table.
2. Compare Original, Weak NR and Strong NR in the 64 × 64 ROI at (16, 242).
3. Inspect separation between adjacent surface features at the same display scale.
4. Texture Response is 1.00000, 0.82433 and 0.32334. Original Band RMS is 0.0417253. The Strong NR RMS ratio is 0.3915854.
5. A lower response can accompany weaker separation. Noise in the same band may also contribute.
6. If Fine Detail is critical, review a reduction in NR alongside Noise in flat regions.
7. The response does not quantify a percentage of preserved Detail. Visual acceptance remains open.

The band uses an 8 px margin and a difference of Gaussians with σ 0.8 and 2.0 px, radii 3 and 8. For processed band A and original B, Response is mean(A × B) / mean(B²). RMS(A) / RMS(B) measures magnitude regardless of agreement. L2/T1 and L3/T1 have original RMS 0.003825 and 0.009616, below 0.01. Both are excluded under all three conditions.

## S2 / E2 · Edge

1. Check whether a local Edge Width can be interpreted reliably.
2. Keep the 43 × 43 ROI at (1904, 1859) and a 179° normal for all three conditions.
3. Inspect Edge Blur and adjacent structures alongside the profile.
4. Original crosses 90% upward twice and downward once. Width is N/A. Weak NR and Strong NR yield 5.41460 and 6.60432 px.
5. Smoothing can remove additional crossings and make width measurable.
6. Review local Sharpness together with the full sign before proposing a trade-off.
7. No baseline width means no relative width change. A valid width alone cannot establish readability, MTF or an improvement.

Before searching for crossings the engine compares each plateau range to max(0.01, 0.1 × Contrast). S1/E1 and S3/E1 fail this check under all three conditions. Returning zero in these cases would falsely imply a perfectly abrupt Edge.

## Evidence boundary

The [63 records](../results/All63_v1.csv) summarize a previous replay. They are not a full set of input images or a reproduction kit for all 2,685 cells. The [T3 table](../results/T3.csv) retains the detailed values for the CC0 scene. Separate projects remain outside this count. Synthetic Pilot 0.3 showed partial improvement and adoption remains on hold. SIDD-CC input qualification remains HOLD.
