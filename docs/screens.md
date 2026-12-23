# Windows application preview

These are original v0.4.3 QA captures. The GUI entry point and widgets are excluded. The measurement path behind the Texture view is included. The photographs come from the same CC0 example. The Edge example below is separate from the Field records.

## 1. Input

![RGB coffee input](screenshots/open.png)

Use RGB to locate the surface before comparing Y′. No Reference is attached.

## 2. Manual ROI and Texture

![Selected ROI and graph](screenshots/selection.png)

R2 in this QA session shares coordinates (507, 277) with T3/T2 in the Field table. The overlay identifies the region across all three conditions.

## 3. Results

![Three conditions in Results](screenshots/results.png)

Inspect the response alongside Band RMS. Strong NR has a Texture Response of 0.40865 for this ROI. Check Fine Detail visually before proposing a change.

## 4. Limited Edge measurement

![Edge Profile and unavailable values](screenshots/edge-na.png)

The chosen region cannot establish a valid reference Contrast in the specified direction. The application shows N/A. This is a separate GUI example and adds no rows to the Field count.
