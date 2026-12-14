# Ramman-Chemical Lab Project

Estimate the dimensions and position of an upright cylinder from a calibrated pair of images, and operate a Klipper-based 3D printer from a Mac. The Lab Agents desk connects stereo measurements to supervised printer moves.

## Vision

### Two live webcams

From the repository root, start the local camera page with `python3 webcams/serve.py`,
then open [localhost:8768](http://localhost:8768) in Safari or Chrome. Click
**Connect cameras** and allow camera access. The page prefers the two A4tech
webcams and offers a separate selector for each view. Close other apps using
the cameras if a device cannot start.

Use **Digital exposure** to adjust preview brightness. Measurements and PNG downloads use the original camera pixels.

The local server applies the hardware preset at startup and again after
**Connect cameras**. On macOS, `bash camera-exposure-macos.sh` detects the two
connected A4Tech cameras by their USB locations. It uses Apple's Command Line
Tools and reads back manual mode, exposure 80, and gain 0. You can also pass
the two USB location IDs from `ioreg -p IOUSB -w0` directly to the script.

In **Printer control**, **Capture pair** previews the path to the calibrated camera position at **X 100, Y 222.94, Z 200 mm**. Check the path and choose **Approve and capture**. Once the printer arrives and settles, the browser waits for a fresh frame from each camera and saves the pair after the server verifies the printer stayed in position. If the printer is already there, the desk still asks before taking the photos and skips the move. Choose **Cancel** at the preview to leave the printer and cameras idle.

Set **Travel speed (mm/s)** to choose the speed for camera positioning, home and coordinate moves, slide and pump-head approaches, cylinder runs, returns, and demos. The browser remembers your setting from 0.1 to 60 mm/s and defaults to 30. Check the effective speeds in each move preview. Vertical travel is capped at 30 mm/s, and firmware limits or close approaches can require slower travel. Each approval uses the speeds shown in its preview. An explicit speed in a command such as `move 100 120 200 8` applies to that command.

The chat keeps both original PNGs and their combined view. Full HD produces two 1920 × 1080 frames and one 3840 × 1080 PNG. Calibrated mode produces 1024 × 576 frames. Frame timing is approximate because each camera has its own clock. Downloads remain available after reloading the same browser on the same origin. Deleting a chat removes its stored frames. Use **Stop cameras** to release them.

Send `detect object` to capture both cameras and locate the cylinder cap automatically. Before registration, the browser looks for a matching red or dark cap against the light paper and outlines it in both frames. Image-only results carry no printer coordinates or move target.

In **Printer control**, choose **Capture pair**, approve the Full HD capture, then choose **Detect glass**. You can also inspect a saved Full HD capture. Place one flat microscope slide on the graph paper with marks A through D visible in both cameras. Lab Agents outlines the slide in each view and estimates its center in bed X/Y. Detection reports bed X/Y. For a Raman approach, detect the glass in a fresh pair. Under **Position Raman head over glass**, review the prefilled spot offset from the [December 10 XY measurement](profiles/raman-glass-xy-20261210.json). With the nozzle at X 0, Y 0, the stationary Raman spot was over X 48, Y 1 mm. The printer target is the detected slide center minus (48, 1) mm. Leave Z blank for horizontal travel at the capture height, or enter the absolute printer Z verified for this slide and optical working distance. Keep the registered paper and slide fixed. Select **Preview Raman approach**, check the path and choose **Approve move**. The slide image supplies no surface Z. This workflow only positions the head.

### Pump-off dry run on the replacement bed

For the December 12 A4Tech camera angles, run this from the repository root
in your usual lab environment.

```sh
RAMAN_BED_PROFILE=vision/replacement-bed-20261212.json python3 webcams/serve.py --port 8769
```

The desk uses the December 3 registration when the variable is unset. Both
registrations use Full HD images at X100 Y222.94 Z200 mm. The December 12 map
uses the paper surface as Z zero. In one check with the 82 mm reference
cylinder, the dome outline gave 82.7 mm and a separate stereo measurement of
the black dot gave 80.2 mm above the paper.

In [Lab Agents](http://localhost:8769/), choose **Printer control** and **Cylinder dry run · pump off**. The desk confirms the Arduino output is off. If the printer needs to move to the camera position, review and approve that path first. The desk captures both cameras at Full HD, looks for the four bed marks using the selected registration, and measures the upright red-capped cylinder.

The cap center uses the stock nozzle’s printer X and Y. When the two cameras match the black dot on the highest point of the dome, the desk shows its measured height above the paper and marks it in both views. If the dot cannot be matched, the desk labels the height it estimates from the dome outline.

The printer has its own Z zero. Enter the absolute printer Z you verified clears the cap and the tubing at this location. Select **Preview dry run**, check the path, then select **Run with pump off**. The nozzle lifts to Z 205 mm, travels above the cap, descends to the confirmed Z, pauses, lifts back to Z 205 and returns to the home preset at X 100, Y 222, Z 200 mm. Start a fresh capture if the cylinder moves.

### Cylinder run with a timed pump pulse

In **Printer control**, select **Cylinder run · pump pulse**. After detection, choose the outlet and a pulse duration of 0.1–2 seconds. Timed PWM supports pumps 1 and 2, either direction, and 1–100% power. Fixed-power firmware V4 supports pumps 1–4 at 100% forward.

For a calibrated outlet, enter its desired absolute Z and check the corrected toolhead XYZ in the preview. Pumps 1 and 2 also support manual alignment at an operator-verified toolhead Z. Pumps 3 and 4 require a measured offset for cylinder runs. All outputs stay off while the head travels to the target. The approach and at-target previews show the selected pump settings.

At the target, check the selected pump’s outlet. It must be aligned over an open receiver or secured in a separate catch cup for a bench test. The camera measures the marked cylinder independently of the outlet. Confirm the receiver and approve the displayed duration to pulse that pump once. The desk waits for the Arduino to acknowledge OFF, lifts vertically and returns home. **Return without pulse** skips dispensing and uses the same return path. An expired pulse approval still permits this return.

To rehearse this sequence with virtual devices, run `.venv/bin/python tests/serve_cylinder_dry_run.py --pair "/path/to/marked-pair.png"` with an original 3840 × 1080 replacement-bed capture. Open [the simulated desk](http://localhost:8770/) and choose **Cylinder run · pump pulse**.

### Calibrate the pump outlets and Raman probe

Glass positioning uses the [December 5 four-pump measurements](profiles/tool-offsets.raman-20261205.json) by default. A machine-specific `profiles/tool-offsets.local.json` takes precedence when present. For cylinder runs on the December 5 setup, copy the measured file to that local path after verifying the outlet mounts. For another setup, start from
[the tool-offset template](profiles/tool-offsets.template.json). Each entry is independent.
Leave unmeasured tools as `null`. Enter a measured pump entry as
`{"tip_from_nozzle_mm": [dx, dy, dz]}`, with numbers in printer millimetres.

Use the same fixed reference to measure the stock nozzle and each rigidly
mounted outlet. Record the toolhead XYZ that aligns each tip with the reference.
Subtract the tool-aligned XYZ from the stock-nozzle-aligned XYZ to get
`[dx, dy, dz]`. The planner subtracts this vector from the requested outlet
position to find the toolhead position. Repeat calibration if a tip or mount moves.
After detection, the target form shows the selected tool's reachable XY range on the
registered bed. The preview rejects targets whose corrected toolhead XY would exceed
the printer's current travel limits.

Use the Raman probe's optical axis for XY and the working-distance reference
plane specified for its installed optic for Z. The `raman_probe` entry also
requires `working_distance_mm`, the verified positive distance from that
plane to the sample in the vertical setup. The planner uses
`toolhead Z = sample surface Z + working distance − dz`.
Use **Position Raman probe** in Printer control, capture the cylinder, and
enter the physically verified absolute sample-surface Z at the target. Review
clearance for all mounted tools. The printer holds position with the pumps off
until **Return home** is approved.

### Registering a stereo measurement with the November bed

1. Choose the two camera devices in calibration order. At the reference pose the first view shows the probe on the right and the second shows it on the left. Confirm that order in **Camera setup**. Browsers can change the order or rotate device identifiers. The saved slot labels are a starting suggestion after reconnecting.
2. With the printer homed and idle, send `capture pair`, review the path to **X 100, Y 222.94, Z 200 mm**, and choose **Approve and capture**. The server compares live and commanded positions and Klipper's motion timestamp immediately before and after the capture.
3. Send `detect object` or select **Detect cylinder in this pair**. The local vision service looks for the three ink dots on the registered paper in both originals’ camera order and checks their six measured centers against the saved projections. When all six agree, the same request fits the cylinder and returns its estimated top-center printer XYZ. If a mark is hidden, ambiguous or displaced, the chat gives the reason. Manual fallback: select each physical paper registration mark (A, B, C) in both images and press **Verify A/B/C**. Click the approximate position, then tap the magnified original or use the arrows for one-pixel adjustments in the original image. The saved calibration projects all three marks into each camera. Agreement must be within 3 pixels at calibration resolution, or 5.625 pixels for Full HD. Full HD requires the original field of view, focus and camera mounting. Reconnecting, reversing cameras or changing resolution requires verifying the reference again.
4. Select **Detect cylinder in this pair** or send `detect object` to acquire and fit a fresh pair. For a manual measurement, select the same physical point in both frames and send `determine`. Cylinder fits report the estimated top center, stereo dimensions and two-view fit quality. A manual estimate reports the two reprojection errors. The local vision server receives a JPEG copy for detection. Images never enter the Codex prompt.
5. Send `move to point 1 200 5` to preview travel to point 1 at a final printer Z of 200 mm and 5 mm/s. XY travel stays at the higher of the starting and final Z. The head rises before crossing or descends at the destination. The requested Z must clear the measured surface by at least 10 mm. Inspect both path segments and approve at the setup. Points belong to their originating chat and capture. New captures, changed camera setup and page/server reloads require a fresh measurement before planning travel. Capture again whenever the object or cameras move.

### Run the cylinder loop

To rehearse the full sequence locally, start the isolated desk from the repository root:

```sh
.venv/bin/python tests/serve_cylinder_dry_run.py
```

Open [the dry-run desk](http://localhost:8770/) and send **run cylinder loop**. The desk supplies two synthetic camera streams, an in-memory printer and a simulated Nano. It runs the same reference check, cylinder fit, path planner and approval sequence as Printer control. Review the approach, approve the simulated 0.5-second pulse, and review the return to home. The home preset is X 100, Y 222, Z 200 mm. For another capture, click **Preview capture pose** and approve the simulated move back to X 100, Y 222.940, Z 200 mm.

On the [hardware desk](http://localhost:8769/), select **Printer control**. **Run cylinder loop** captures a fresh pair. After a registered fit, **move to it** previews an approach to the current cylinder. The pump outlet must coincide with the calibrated stock nozzle tip for this approach. The nozzle travels at clearance and stops 10 mm above the measured top. A separate approval confirms the outlet is aligned over an open receiver for one 0.5-second pulse. The Arduino must acknowledge completion before the app previews the return. The return path lifts to travel height before crossing to home. Every physical step has its own approval.

When reference verification fails, the capture card can show the saved A/B/C positions over both frames. Use these guides to compare the dots on the physical paper with the registered framing. A changed camera mount or bed registration requires restoring that setup or measuring and validating a new registration. The marks and the cylinder must stay in place from capture through the approach.

### Lab setup and reference coordinates

On the Linux PC with both A4Tech webcams connected, run
`python3 webcams/serve.py` from the repository root. Open
[localhost:8768](http://localhost:8768) and click **Connect cameras**. The
server runs `camera-exposure.sh` automatically. The
script identifies the two A4Tech FHD capture devices and sets both to manual
exposure (80) and gain 0. If a camera resets, run the script again after
reconnecting. On Debian or Ubuntu, install `v4l-utils` if needed. Check
`v4l2-ctl --list-devices` to see the connected cameras.

The saved eight-pair calibration is
[`vision/raman-a4tech-20261124.json`](vision/raman-a4tech-20261124.json).
Use images at **1024 × 576 per camera** with the same camera mounting,
framing, and focus. The first view shows the printer head assembly to the
right of the bed. The second shows it to the left. Check the image content
when assigning the views, since the browser can swap camera order. Supply
the file as `--calibration raman-a4tech-20261124.json` when running the
vision commands from `vision/`.

| Reference | Coordinates or height (mm) |
| --- | --- |
| Recorded base-case toolhead position in printer coordinates | X = 120.0, Y = 222.94, Z = 200.0 |
| Graph-paper origin used by the stereo calibration | X = 0, Y = 0 at the marked black dot |
| Graph-paper surface in the stereo frame | Z = 0 |
| Tall validation target, measured above the paper | 83 |
| Short validation target, measured above the paper | 27 |

The base-case position records a past printer setup. The printer's actual
homing position is a separate reference. Stereo Z is height above the paper.
Before converting it to printer Z, verify the stock nozzle's paper-surface
reference after homing. Measure the Raman probe's working-distance offset
when it is installed. Verify the bed registration and repeat a known-height
check if the bed pose or the camera framing changes.

The eight-pair fit measured the 27 mm target within about 2 mm in the
tested placements. A separate cup-rim check after rehoming gave 27.1 mm
from stereo and 27 mm by caliper. These checks apply to the tested points.

### Measure a marked point in printer coordinates

Use [the November 27 printer registration](vision/raman-printer-registration-20261127.json)
with the November 24 stereo calibration above. The registration expects the
same camera framing and the bed stopped at **printer Y = 222.94 mm during
capture**. The resulting Y is the target's printer coordinate.

Have Codex identify the **same physical mark** in both images and return its
pixel coordinates. Use the calibration camera order described above. For a
combined capture, split the two views first so each coordinate is measured
from its own image's top-left corner. Use **1024 × 576** per view. If you
resize the full views from the same framing, locate the pixels after resizing.

With the vision dependencies installed, call this from the repository root.
The example replays the 67 mm reference at the corner.

```sh
python3 vision/measure_point.py \
  --left 445.5 103 --right 408 109.5 \
  --image-size 1024 576 --capture-y 222.94
```

The command returns JSON with `printer_xyz_mm` and the per-view
`reprojection_error_px`. For this example, XYZ is approximately
`(164.55, 35.83, 66.75)` mm. Pass the numeric arguments as separate
subprocess arguments on the website backend. Read stdout only on success
and surface the error message on failure. If Codex cannot identify the
same mark in both views, have the operator select it.

The matrix includes the **1.04046 height scale** and **−0.04 mm paper
offset** for the stock nozzle. Two checks with the 67 mm target agreed
with nozzle contact within 0.25 mm in Z. Reprojection error describes the
pixel match and cannot establish physical accuracy by itself. The command
returns a surface estimate. Apply travel clearance and any Raman probe
offset separately in the motion workflow.

Install the Python dependencies and run the synthetic tests.

```sh
cd vision
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest -v test_cylinder_fit
```

Run `python cylinder_fit.py --help` for the interface. Supply a pair of images in calibration order, the pair's calibration and the field bounds in millimeters.

```sh
python cylinder_fit.py ../inputs/left.jpg ../inputs/right.jpg \
  --calibration calibration.json --field-bounds 0 235 0 235 \
  --output-dir ../reconstruction/scan-01
```

Replace the example bounds with your measured field bounds. This produces a PLY with the cylinder and field, a JSON with the measured parameters, and an image showing the projected edges. Use `stereo_scan.py target --help` and `stereo_scan.py calibrate --help` to calibrate a fixed pair. Use `grid_pose.py --help` to estimate new poses with a known lens and marked grid anchors. The included JSON examples refer to earlier captures. Supply your own images and calibration. The project has yet to demonstrate 0.1 mm physical accuracy.

### Calibrate the webcams to the bed

The cameras stay fixed while you capture the ChArUco target. Capture at
least eight pairs with the target held still at different positions and tilts,
including across the image. Use **Capture pair** and save the individual left
and right PNGs from the webcam page. Keep the same camera order, resolution,
and focus for calibration and subsequent scans.

Capture one more pair with the target flat on the bed. Align its bottom edge
with bed +X and its left edge with bed +Y. The calibration command accepts the
bed coordinates of the **top-left pattern corner**, excluding the white margin.
With the bottom-left pattern corner at bed (0, 0), the default 7 × 5 target
puts the top-left at (0, 125) mm. Use the height of the printed face above the
bed as the third coordinate. If you place the target elsewhere, measure the
top-left corner's coordinates in the same bed frame and use them instead.

From the repository root, this example uses eight pairs saved as
`inputs/calibration/01-left.png` through `08-right.png`. Set the Z value to your
measured target thickness before running the command.

```bash
pairs=()
for i in {01..08}; do
  pairs+=(--pair "inputs/calibration/${i}-left.png" "inputs/calibration/${i}-right.png")
done
python3 vision/stereo_scan.py calibrate "${pairs[@]}" \
  --field inputs/calibration/bed-left.png inputs/calibration/bed-right.png \
  --field-origin-mm 0 125 0 --output inputs/calibration/bed-calibration.json
```

Print the target at actual size and verify the square spacing with a ruler or
caliper. The calibration estimates the camera positions and orientations from
the images. Its reprojection errors are in pixels. Use an independently
measured object to check how those errors translate into millimeters.

### Check accuracy on the lab setup

Capture the same stationary reference cylinder with both calibrated cameras.
Keep the calibration resolution, camera order, focus, and mounts fixed. Measure
the cylinder's diameter and height independently and supply the values when you
run the fit from `vision/`. For example, for a 40.4 mm diameter and 53.3 mm height:

```sh
python cylinder_fit.py ../inputs/left.png ../inputs/right.png \
  --calibration calibration.json --field-bounds 0 235 0 235 \
  --reference-dimensions-mm 40.4 53.3 --output-dir ../reconstruction/reference-01
```

Use the measured bounds of your own field. If you have an independently
measured center in the calibration frame, add `--reference-center-mm X Y`.
The CLI reports signed errors and writes them to `measurements.json`. Add
`--max-error-mm` with your acceptance tolerance for a pass/fail check of each
dimension and the XY center distance, when supplied. A failed check exits with
status 2 and keeps the measurements and overlay for inspection.

Capture several pairs at each tested position to check repeatability. Use
the center and different parts of the bed to check how error varies across the
field. Keep the reference measurements independent of the camera fit.

On 23 November 2026, all seven vision tests passed with the system Python
packages. The cylinder fitter accepted 13 of 13 rendered cases after the
foreground and refinement fixes, compared with 5 of 13 before. Largest errors
in the revised fits were 0.238 mm for XY center distance, 0.754 mm for diameter,
and 0.107 mm for height. These tests used known synthetic camera geometry.
Physical accuracy still needs measured reference captures from the lab.

## Manual printer control

From the repository root, run `./printer demo 105 100 5 60` for a simulated horizontal move.

On a Mac on the same local network as the printer, run `./printer connect` followed by the actual IP displayed on the printer. Enter the SSH password in Terminal and leave that tab open. In a second tab at the repository root, set `SSH_HOST` to the same address and run `./printer status`.

Use `./printer preview X Y Z [SPEED]` to check a straight move. Review the physical path before using `./printer move X Y Z [SPEED]` and confirming with `MOVE`. Coordinates are in printer millimeters and speed is in millimeters per second. The controller checks homing, travel limits, bed mesh and coordinate offsets. Horizontal moves can request up to 60 mm/s within firmware limits. Moves that change Z are capped at 30 mm/s.

The next integration step is to register the field origin and axes to the printer coordinate system and validate a clearance-aware path before moving around the top rim.

The bundled printer controller retains its [MIT license](printer-control/LICENSE).

## Raman scan pipeline

The Python 3.10+ scanner plans grids, runs simulated acquisitions, saves spectra
and dark references in SQLite, resumes interrupted scans, and produces offline
reports and CSV exports. The scanner core uses the Python standard library.

From the repository root, run a 25-position simulated scan:

```sh
python3 -m raman_scanner plan --machine profiles/machine.simulation.json --scan profiles/scan.demo.json
python3 -m raman_scanner run --machine profiles/machine.simulation.json --scan profiles/scan.demo.json --output runs/demo
python3 -m unittest discover -s tests -v
```

Open `runs/demo/report.html` to view the synthetic map and spectra.
Use `profiles/scan.full-bed.json` for a 2,025-position simulation at 5 mm pitch.
The output directory is local to each machine.

### Progress on 17 November 2026

Imported the Raman scanner, example profiles, and tests from the original
project. The lab team reports that the printer reaches camera-selected points
accurately in their setup. This import adds the scanner alongside that workflow.
The scanner still needs a connection to the lab's vision and SSH motion
workflow, plus a real Avantes acquisition driver. The included hardware
template targets the original Moonraker adapter. See the
[instrument bridge protocol](docs/INSTRUMENT_BRIDGE.md) for the driver interface.

Validation for this import covered 31 scanner tests and a completed 25-position
simulation. A Node.js report check exercised map selection, raw and corrected
signal display, and CSV download using a mocked browser document and canvas.

## Arduino pump control

### Timed PWM

The desk recognizes [timed_pwm_pump.ino](pump-control/timed_pwm_pump/timed_pwm_pump.ino) over USB serial at 9600 baud. On this sketch, pump 1 uses D9/D10 for direction and D2 for enable. Pump 2 uses D7/D8 for direction and D3 for PWM enable. Power is a duty-cycle percentage. Measuring dispensed volume requires a separate calibration.

Close the Arduino Serial Monitor and choose the port displayed in the Arduino IDE when starting the desk. For example, from the project folder:

```sh
PUMP_PORT=/dev/cu.usbserial-1110 .venv/bin/python webcams/serve.py --port 8769 --keep-camera-settings
```

Open [Lab Agents](http://localhost:8769/), select **Pump control** (or **Printer control** when the printer is configured), then open **Pump controls**. Choose the pump, direction, power and duration. **Preview run** shows those settings before you approve. The equivalent chat command `pump 2 run -40 1.5` previews pump 2 in reverse at 40% for 1.5 seconds. Approve it in the same chat with `approve pump 2 run`. The web desk runs one pump at a time. Use **Stop selected pump** for one channel or **All pumps off** for both. The board times the run. This sketch reports command acceptance, completion and stops. It has no pin-state readback.

To try the same controls using virtual hardware, run `.venv/bin/python tests/serve_cylinder_dry_run.py --pwm` and open the [simulator](http://localhost:8770/).

Leave the duration blank or enter `pump 1 run 30` to preview a continuous
forward run at 30%. After `approve pump 1 run`, keep the desk tab open. Stop the
selected channel with `pump 1 off`, or stop both with `off` or `pump off`. The browser
renews a two-second Arduino timer. Losing the connection lets that timer expire.

In the command field, use **↑** and **↓** to recall messages sent in this chat.
**Insert command** fills the field with an editable example.

### Fixed-power controllers

Upload [timed_pump.ino](pump-control/timed_pump/timed_pump.ino) to the Arduino
Nano (ATmega328P). Firmware V4 maps pumps 1–4 to active-low driver inputs
D9, D10, D11 and D12 respectively. Verify the pin mapping and driver polarity
against the installed wiring before uploading. The sketch drives all four
outputs HIGH at startup and allows one pump to run at a time. It communicates over USB serial at
9600 baud. Close Arduino Serial Monitor
before connecting with Python. From the repository root:

```sh
python3 -m venv .venv
./.venv/bin/python -m pip install -r pump-control/requirements.txt
./.venv/bin/python pump-control/pump.py --port /dev/cu.usbserial-110 off
```

Use the port shown in the Arduino IDE if the device name changes. `off` checks
communication by asking the Nano to switch the output off. With the tubing
aimed into a cup for a supervised water test, try a half-second pulse.

```sh
./.venv/bin/python pump-control/pump.py --port /dev/cu.usbserial-110 pulse 0.5
```

The Nano accepts pulses from 0.1 to 2 seconds, switches the output off when
its timer expires, and then reports completion. The timer runs even if the
USB serial link drops while the Nano stays powered. The reported completion
describes the output state. Measure the dispensed liquid separately.

In Lab Agents, start `webcams/serve.py` with `PUMP_PORT` set to the Arduino
serial device. Select **Printer control → Pump controls** and use **Read outputs**
or type `pump status` to read the installed control pins. Select **Pump 2**
to address the second pump. `pump 2 pulse 0.5` previews a half-second pulse
and `approve pump 2 pulse` approves that preview. `pump 2 off` stops D10.
`pump off` and **All pumps off** stop every output. The replacement-bed
cylinder run has its own pump selector in the target form. The original-bed
loop uses pump 1 on D9.

`pump firmware` reports the installed version. V1 supports D9 timed pulses,
and V2 adds manual operation on D9. V3 supports D9 and D10. V4 supports all
four outputs and is required for pumps 3 and 4. Manual operation expires within two seconds of the last
keepalive. The board times every pulse and accepts durations of 0.1–2 seconds.

## Experiment desk

Run the two-vessel water simulation with Python 3.10 or newer:

```sh
python3 webcams/serve.py --simulation-only
```

Open [localhost:8768](http://localhost:8768). Pick a vessel layout and click
**Start demo**. The experimenter returns simulated heights, the scientist
chooses the shorter vessel, and the manager validates the choice and sends
it to the existing mock printer. Approve the reported head position for one
simulated 0.5-second pulse, or cancel to keep the simulated pump off. Swap
the layout and repeat to see the opposite vessel selected.

The scientist uses a labeled local rule by default. Set `GROQ_API_KEY` in
the server environment to use `openai/gpt-oss-120b`. Set
`GROQ_SCIENTIST_MODEL` to override that model. The simulation's scientist
request contains the goal, vessel IDs and heights. Each simulation writes
its measurements, decision, and device responses to
`runs/experiment/<run-id>/events.jsonl`.

### Use Codex for lab chat and the scientist

Sign in to a current Codex CLI with `codex login` and check the session with
`codex login status`. Start the local desk with:

```sh
python3 webcams/serve.py --simulation-only --scientist codex
```

The simulation sends the goal, vessel IDs, and heights to `codex exec` and
reads its structured decision. The local manager checks that decision before
positioning the head and waits for approval before pumping. In Codex mode,
the desk labels the scientist `Codex CLI` and reports a stopped run if the
CLI fails or the decision is invalid. This mode uses the CLI's saved
authentication and its associated usage limits.

Lab chat sends the current question, mode, selection state and up to ten prior
text entries from the same thread to Codex. English and Armenian follow-ups use
that history. Previous readings are labeled as historical in the model prompt.
In **Printer control**, “What’s the printer position?” requests fresh status,
“Can you detect the object?” requests a fresh stereo pair, and “determine”
measures a selected correspondence. Model actions are limited to listed
read-only operations. Use `ask …` for a text explanation. A chat retry can
only return text. Submit pump commands directly and review moves in the
originating thread. After an intervening conversation, use **Approve pulse** to confirm an experiment pulse explicitly.

### Inspect a slide in Printer control

Choose **Capture pair**, then **Detect drops**. The desk uses that same pair to outline the glass and number the drops in both cameras. **Detect glass** displays just the slide outline. Click a number in either view or in the table to select it. Clear drops can appear as highlights, so the detector also checks for a corresponding footprint in both views. A one-camera candidate or an ambiguous reflection appears under **Review**.

To place a pump outlet over the slide center, choose **Detect glass** in a fresh capture. Under **Position pump head over glass**, choose **Pump head** 1–4 and review **Outlet shift X** and **Outlet shift Y**. Each shift is the signed distance from the stock nozzle to that outlet, along the printer axes. The desk subtracts both shifts from the detected slide center. For example, a center at X 113, Y 32 mm and an outlet shift of X −43, Y −11 mm give a toolhead target of X 156, Y 43 mm. Each new detection starts with the selected pump's measured offset. To reuse a previous manual adjustment, choose **Use saved shift**. **Reset to measured** restores the measured values. For an outlet without a saved calibration, enter both measured shifts before requesting a preview.

Above a Full HD capture, enable **Show pump reach** and select a pump head. The shaded area shows where the outlet can reach, and the dashed outline follows the registered bed in each view. The overlay aligns to the four paper marks in the original camera frames. The area comes from the printer's reported X/Y limits shifted by the outlet offset and clipped to the marked bed. Changing the offset updates the area. Hide the overlay to return to the close-up of the slide. The map describes horizontal travel; check Z and the path in the movement preview.

Leave **Verified printer Z** blank to stay at the capture height, or enter an absolute printer Z you have measured for this setup. Confirm clearance for the mounted tips and tubing, then choose **Move pump to glass**. Review the travel path and choose **Approve move** to position the selected outlet over the glass center. A separate pump command controls dispensing.

A glass target is available for movement for two minutes from capture. You can still inspect a saved image after the window expires. Use **Refresh capture and detect glass** in the pump form, then **Approve and capture**. The desk detects the glass in the new pair and carries your selected pump and Z into the form. Check clearance for the new target before previewing and approving the move.

To dispense water at the current outlet position, choose **Dispense water drop** beside **Move pump to glass**. Check the pump number, enter **Power (%)** and **Run time (s)**, then choose **Preview drop**. Check the outlet and approve the displayed pump run or pulse. Each approval runs the pump forward once for the entered time. The desk remembers the last previewed settings for each pump. On timed PWM firmware, pumps 1 and 2 accept whole percentages from 1 to 100 and durations in 0.001 s increments. The four-channel fixed-power firmware supports 100% pulses from 0.100 to 2.000 s. The water volume produced by a pulse depends on the pump and tubing.

Choose **Show Raman coordinates**, or ask the Photonics Assistant “Where should the Raman head go for the blue drop?” Both use the same detection and saved tool offset. **Preview approach** and “Move over it” use the selected drop. When several drops are visible without a selection, the assistant offers numbered choices. The preview uses the capture height. Focus Z requires a separate measurement. Saved pairs can be inspected again. A motion preview requires a fresh registered pair, and movement requires an explicit clearance check and approval.

In **Printer control**, `move home` and `move X Y Z` travel in X/Y at the higher
of the starting and destination heights. For a higher destination, the nozzle
rises first. For a lower destination, it crosses in X/Y first and then lowers
at the destination. The preview shows each waypoint. Cylinder runs lift to their
travel height before crossing the bed. When a saved bed mesh is active, choose **Clear mesh and retry
preview** in the chat. This unloads compensation for the current session and
keeps the saved profile. Review the new path before choosing **Approve move**.

To clear an active mesh automatically when requesting a move preview, start the
desk with `PRINTER_ALLOW_MOTION=1` and `RAMAN_AUTO_CLEAR_MESH=1`. The desk
checks that the printer is idle, clears compensation for the session, and
previews the path again. Choose **Approve move** to execute the reviewed path.

The sidebar keeps a stable title, text, and experiment results for each chat in
this browser. Opening the updated page migrates the earlier session history.
Original capture PNGs are stored locally in IndexedDB. Delete chat asks for
confirmation and cancels the thread’s outstanding approval on the server.
Move approval expires after two minutes. A server restart invalidates previews
and measured move targets.

For the Mac desk, keep the printer SSH connection in one Terminal tab. After
checking the printer address and Arduino device, run the following from the
repository root in another tab. Open [Lab Agents](http://localhost:8769/).

```sh
# Printer connection tab
./printer connect 192.168.10.138

# Desk tab
SSH_HOST=192.168.10.138 PRINTER_ALLOW_MOTION=1 PUMP_PORT=/dev/cu.usbserial-1120 \
  .venv/bin/python webcams/serve.py --port 8769 --scientist codex
```

The CLI uses its saved login. For startup failures, run `codex login status`
in the Terminal launching the desk. A restricted process may read the login
and still lack permission to initialize the CLI or connect to its service.
The desk checks common macOS install paths. Set `LAB_CODEX_CLI` to the
executable when using another installation.

### Repeating the desk checks

Run from the repository root with the vision, pump and printer test
dependencies installed in `.venv`.

```sh
.venv/bin/python -m unittest discover -s tests
.venv/bin/python -m unittest discover -s vision -p 'test_*.py'
(cd printer-control && ../.venv/bin/python -m unittest discover -s tests)
node --test tests/test_chat_history.cjs
```

With the desk running and Playwright plus its Chromium browser installed,
run `node --test tests/test_chat_browser.cjs tests/test_stereo_picker.browser.cjs`.
The browser chat regression intercepts the device endpoints. For physical
checks, use the desk with the operator present and inspect the reported device
acknowledgments.

### Live hardware desk

```sh
./.venv/bin/python -m pip install -r vision/requirements.txt -r pump-control/requirements.txt
./.venv/bin/python webcams/serve.py
```

Set `GROQ_API_KEY` in the server's environment to enable natural-language
chat and the camera-to-motion handoff. The default model is
`openai/gpt-oss-20b`. Use `GROQ_MODEL` to select another Groq model with
strict JSON Schema support. Groq receives operator messages, run state, and
the numeric fit and target for the handoff. The webcam frames stay local.
For a fitted cylinder, Groq can propose positioning at the fixed target or
hold the run. The existing controller validates motion and requires the
operator's position approval before pumping. Without a key, the desk
accepts its original local commands.

For live use, verify the stereo calibration at 1024 × 576 with a measured
reference in the current camera mounting. The left selector must show the
head assembly to the right of the bed in the reference pose, matching the
first calibration view. The right selector must show the other view.

Create `profiles/experiment.local.json` using a measured camera-field to
printer registration. This template identifies the measurements to supply.

```json
{
  "verified_for_live": false,
  "field_bounds_mm": [null, null, null, null],
  "printer_xy_from_field": [[null, null, null], [null, null, null]],
  "printer_z_at_paper_mm": null,
  "clearance_z_mm": null
}
```

The bounds are field X min/max followed by Y min/max. Each transform row
multiplies field X, field Y, and 1 to give printer X or Y. Measure the XY
transform for the dispensing tip. The paper reference is the commanded
printer Z when that tip touches the paper. Choose a clearance Z whose
full XY travel path is clear. Verify the measured mapping and path before
setting `verified_for_live` to true.

Open the existing printer SSH connection and launch the webpage server
with `SSH_HOST` set to the printer address and `PRINTER_ALLOW_MOTION=1`.
The pump port defaults to `/dev/cu.usbserial-110` and can be set with
`PUMP_PORT` when launching the server.

Live mode fits one upright cylinder from raw stereo frames. The head uses the
selected travel speed up to the sequence and firmware limits, travels through the verified clearance and stops 10 mm above the fitted
top. The controller rechecks the position after approval, then requests a
single 0.5-second water pulse. The position approval expires after two minutes.
The input frames, fit, and overlay are saved under `runs/experiment/`.
