Validation 1 (Phase A — Step A2: Logging Rotation Test)

1. Validation title: Phase A — Step A2: Logging Rotation Test

2. What it is for with example scenario to understand: Validates that the rotating file logging configuration works under high log volume, simulating a busy production period (for example, a Pi 5 running overnight with frequent alerts) so that `wildguard_ai.log` rolls into `wildguard_ai.log.1`, `.2`, `.3`, etc. without unbounded growth or disk fill.

3. Debug print statement used: 

`print("log created successfully...")` 

in `wildguard_ai/main.py` after the log stress loop and initial `[INIT]` message.

4. Output obtained: Console showed the line 

`log created successfully...`

and the log directory contained :
`wildguard_ai.log` plus rotated files :- 

`wildguard_ai.log.1`
`wildguard_ai.log.2`
`wildguard_ai.log.3` 

with sizes respecting the configured `max_bytes`, with no logging exceptions.

5. Expected output: The same console confirmation plus creation and rotation of log files according to `logging.log_dir`, `max_bytes`, and `backup_count`, with continuous logging succeeding.

6. Status - Pass/Fail: Pass

7. Reasoning: Seeing the confirmation print together with multiple rotated log files and no errors confirms that logging was initialized correctly with an absolute path and that rotation behaves as designed under load.

Validation 2 (Phase A — Step A3: Zero-Copy Frame Identity Test)

1. Validation title: Phase A — Step A3: Zero-Copy Frame Identity Test

2. What it is for with example scenario to understand: Ensures that `FrameContext.image` is passed by reference from `VideoFileCamera` into `MotionGater` with no NumPy array copies, so a single frame buffer is reused along the pipeline (for example, the camera reads a frame and MotionGater analyzes motion on the exact same underlying image object on a Pi 5 without extra allocations).

3. Debug print statement used: 
`print("CAMERA FRAME ID:", id(ctx))`
`print("CAMERA IMAGE ID:", id(ctx.image))` 

in `wildguard_ai/io/video/video_file_camera.py` :

`print("MOTION IMAGE ID:", id(frame.image))` 

at the start of `should_infer` in `wildguard_ai/core/motion_gater.py`.

4. Output obtained: For the frames inspected, `CAMERA IMAGE ID` and `MOTION IMAGE ID` printed the same object id value for each corresponding frame, and the `CAMERA FRAME ID` remained a distinct id for the `FrameContext` wrapper.

5. Expected output: Matching `CAMERA IMAGE ID` and `MOTION IMAGE ID` for the same frame index, confirming that MotionGater receives the exact same NumPy image object created by the camera, with no intermediate `.copy()` or serialization.

6. Status - Pass/Fail: Pass

7. Reasoning: Identical image object ids across camera and MotionGater validate the zero-copy contract, which satisfies the performance and memory constraints for downstream phases.

Validation 3 (Phase B — FPS Accuracy & Drift Validation)

1. Validation title: Phase B — FPS Accuracy & Drift Validation

2. What it is for with example scenario to understand: Verifies that the FPS governor in the main loop maintains stable timing without drift, so that over long runs (for example, several minutes at `camera.target_fps: 5`) the effective FPS remains close to the target and the system neither overheats nor runs away on CPU.

3. Debug print statement used: 

`print("Processed", frame_count, "frames")` 

inside the heartbeat block in `wildguard_ai/main.py`, alongside the existing 

`[HEARTBEAT] FPS: X.X | RAM: XXXMB | State: CURRENT_STATE` log line.


4. Output obtained: During test runs, 

`Processed ... frames` 

messages appeared at regular high-frame intervals and corresponding heartbeat log entries reported FPS values close to the configured `camera.target_fps` (e.g. around 5.0 FPS), with no signs of FPS collapsing or exploding over time.

5. Expected output: Monotonically increasing frame counts whose timing matches the elapsed wall-clock time and heartbeat FPS values that remain near the target FPS, indicating that `time.sleep(max(0, frame_interval - elapsed))` is correctly pacing the loop.

6. Status - Pass/Fail: Pass

7. Reasoning: Agreement between the printed frame counts, elapsed time, and heartbeat-reported FPS shows that the FPS governor is functioning correctly and that there is no observable drift, meeting the Phase B thermal and determinism requirements.

