## WildGuard AI

WildGuard AI is a modular, CPU-only wildfire detection and alerting pipeline designed for edge devices (such as Raspberry Pi 5). It ingests video frames, optionally fuses them with environmental sensor signals, classifies wildfire risk, and emits compact LoRa alerts in a deterministic, thermally safe runtime loop.

### Key capabilities

- **Deterministic video pipeline:** `main.py` orchestrates a fixed-order pipeline per frame:
  - `VideoFileCamera` (`wildguard_ai/io/video/video_file_camera.py`) produces `FrameContext` objects from a video file with zero-copy NumPy images and mock-clock pacing.
  - `MotionGater` (`wildguard_ai/core/motion_gater.py`) performs lightweight motion detection on a proxy image to decide whether to run the detector.
  - `YoloDetector` (`wildguard_ai/core/detector.py`) runs YOLO-based smoke/fire detection and returns `DetectionResult` (boxes, confidences, labels).
  - `TemporalVerifier` (`wildguard_ai/core/temporal_verifier.py`) enforces temporal consistency and persistence to reduce flicker and false positives.
  - `SecondaryClassifier` (`wildguard_ai/core/secondary_classifier.py`) refines verified detections using a secondary classifier and contextual crops.
  - `SensorFusionEngine` (`wildguard_ai/core/sensor_fusion.py`) fuses refined vision confidence with optional `SensorData` into a `FinalRiskResult`.
  - `DecisionEngine` (`wildguard_ai/core/decision_engine.py`) applies hysteresis and DeltaGas overrides to produce a `DecisionResult` (severity, alert trigger).
  - `AlertManager` (`wildguard_ai/core/alert_manager.py`) converts decisions into binary alert payloads and sends them via a transmitter.
  - `LoRaTransmitter` (`wildguard_ai/io/comms/lora_transmitter.py`) sends raw bytes over LoRa (stubbed for environments without hardware).

- **Config-driven orchestration:** `wildguard_ai/main.py`:
  - Loads `wildguard_ai/configs/config.yaml` via `_load_config()` and validates required sections (`camera`, `motion`, `temporal`, `fusion`, `logging`).
  - Sets up rotating file logging using `setup_logging()` from `wildguard_ai/system/logging_config.py` (absolute log paths, `max_bytes`, `backup_count`).
  - Performs a 30-30-30 calibration check in `SensorFusionEngine` and logs whether the configuration yields sufficiently high sensor risk for temp/humidity thresholds.
  - Enforces an FPS governor based on `camera.target_fps` using `time.sleep(max(0, frame_interval - elapsed))`.
  - Implements heartbeat logging every N frames (FPS, RAM, current severity state) and handles `SIGINT`/`SIGTERM` for graceful shutdown.
  - Ensures atomic shutdown: releases the camera device, waits briefly, optionally closes the transmitter, and flushes logs before exiting.

- **Strict contracts and zero-copy design:**
  - `FrameContext`, `SensorData`, and `AlertPayload` are defined in `wildguard_ai/core/contracts.py` using Pydantic v2.
  - `FrameContext` holds a NumPy `image` by reference and is constructed via `model_construct()` to avoid hidden copies.
  - All downstream modules are documented to avoid mutating `FrameContext.image` and to operate in O(1) memory per frame.

### Project structure

- `wildguard_ai/main.py` – Phase J: full system orchestration and runtime loop.
- `wildguard_ai/configs/config.yaml` – runtime configuration (camera, motion, temporal, fusion, logging).
- `wildguard_ai/core/contracts.py` – Pydantic data models (`FrameContext`, `SensorData`, `AlertPayload`).
- `wildguard_ai/core/interfaces.py` – abstract base interfaces for camera, sensor, and communicator.
- `wildguard_ai/io/video/video_file_camera.py` – Phase B: video input engine using OpenCV.
- `wildguard_ai/core/motion_gater.py` – Phase C: motion gating on downscaled grayscale proxies.
- `wildguard_ai/core/detector.py` – Phase D: YOLO-based smoke/fire detection.
- `wildguard_ai/core/temporal_verifier.py` – Phase E: temporal verification and persistence logic.
- `wildguard_ai/core/secondary_classifier.py` – Phase F: secondary classifier refinement of verified events.
- `wildguard_ai/core/sensor_fusion.py` – Phase G: fusion of vision confidence with `SensorData` (including 30-30-30 calibration logic).
- `wildguard_ai/core/decision_engine.py` – Phase H: severity classification and alert triggering.
- `wildguard_ai/core/alert_manager.py` – Phase I: alert packaging, binary serialization, duplicate suppression, and retry logic.
- `wildguard_ai/io/comms/lora_transmitter.py` – Phase I: LoRa transmitter stub (`send(bytes) -> bool`).
- `wildguard_ai/system/logging_config.py` – Phase A: rotating-file logging setup with absolute paths.
- `wildguard_ai/requirements-base.txt` – minimal runtime dependencies (NumPy, OpenCV, PyYAML, Pydantic).

### Installation

1. Create and activate a Python 3.11 virtual environment.
2. Install base dependencies from the provided requirements file:
   ```bash
   python -m pip install -r wildguard_ai/requirements-base.txt
   ```

### Configuration

Runtime configuration is read from `wildguard_ai/configs/config.yaml`. The current schema includes:

- `camera`:
  - `target_fps`: desired frames per second for the main loop.
  - `video_path`: absolute path to the input video file.
- `motion`:
  - `threshold`: motion gate sensitivity (used by `MotionGater`).
- `temporal`:
  - `window_size`: temporal window size for `TemporalVerifier`.
- `fusion`:
  - `w_vision`, `w_env`: top-level weights for vision vs. environment in `SensorFusionEngine`.
  - Optional nested sections: `normalization`, `sensor_weights` (used inside `SensorFusionEngine` if present).
- `logging`:
  - `log_dir`: directory for log files (absolute path recommended).
  - `max_bytes`: maximum size per log file before rotation.
  - `backup_count`: number of rotated log files to keep.

### Running the system

From the project root (`d:\WildguardAI\Project` on your machine), with the virtual environment activated and `config.yaml` pointing to a valid `camera.video_path`, you can start the orchestrator with either:

- As a script:
  ```bash
  python wildguard_ai/main.py
  ```
- As a module:
  ```bash
  python -m wildguard_ai.main
  ```

`main.py` ensures the project root is on `sys.path` so that `wildguard_ai.*` imports resolve correctly when run this way.

### Logs and alerts

- Logs are written to the directory specified by `logging.log_dir` in `config.yaml` using a rotating file handler (e.g. `wildguard_ai.log`, `wildguard_ai.log.1`, ...).
- Heartbeat lines report FPS, approximate RAM usage, and the current decision state at fixed frame intervals.
- Alerts are emitted as compact binary payloads via `AlertManager` and `LoRaTransmitter` (the latter is currently a stub that logs success/failure and returns a boolean).

### Notes

- The codebase is organized into clearly defined “phases” (A–J), each corresponding to a specific module or layer (contracts, IO, detection, fusion, decision, alerting, orchestration).
- All processing is CPU-only; there is no GPU code in the repository.
- Sensor input is currently optional; when no hardware sensor is present, the fusion engine can operate in vision-only mode (`sensor=None`).

