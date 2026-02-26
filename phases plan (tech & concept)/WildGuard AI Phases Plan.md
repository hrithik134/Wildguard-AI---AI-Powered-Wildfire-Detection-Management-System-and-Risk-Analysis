**Input video – (No raw image)**

**📦 FrameContext (Pydantic Model)**

**1️⃣ frame\_id: int**

- Monotonically increasing integer
- Assigned by the camera module
- No duplicates
- No skips
- Used later by:
  - Temporal verification (deque)
  - Debug tracing
  - Deterministic logging

**2️⃣ timestamp: float**

- Captured at acquisition time
- Generated using high-precision timer (time.time() or perf\_counter()-aligned logic)
- Represents the moment the frame was read
- Used later for:
  - Event timing
  - Alert payload timestamp
  - Drift analysis

**3️⃣ image: np.ndarray**

- The **original full-resolution frame**
- Type: NumPy array
- Stored by reference (zero-copy policy)
- Never converted to list
- Never copied in Phase B or C
- Used later by:
  - Motion gating (read-only)
  - YOLO inference
  - ROI extraction
  - Visualization overlays (future)





**🧱 PHASE A — Project Foundation & Contracts (Final Locked Version)**

**Objective**

Create a **hardware-incorporable, memory-safe, storage-safe, ARM64-compatible software foundation** with strict data contracts and deployment-ready logging.

This phase establishes:

- Project structure
- Dependency discipline
- Configuration system
- Logging with rotation and path safety
- Pydantic contracts (zero-copy safe)
- Abstract interfaces
- Startup integrity validation

No AI logic is implemented in Phase A.

-----
**1️⃣ Project Structure (Modular & Hardware-Swappable)**

wildguard\_ai/

│

├── core/

├── io/

│   ├── video/

│   ├── sensors/

│   └── comms/

│

├── models/

├── configs/

│   └── config.yaml

│

├── system/

│   ├── logging\_config.py

│   └── constants.py

│

├── logs/                 # Must exist or be created at runtime

├── main.py

├── requirements-base.txt

├── requirements-dev.txt

└── requirements-inference.txt

**Verification**

- Each directory contains \_\_init\_\_.py
- No AI logic yet
- No hardware drivers yet
- No circular imports
-----
**2️⃣ Dependency Strategy (Locked & Versioned)**

**Python**

- Python 3.11.x only

**requirements-base.txt**

- numpy==1.26.4
- opencv-python==4.9.0.80
- pyyaml==6.0.1
- pydantic==2.5.3

**requirements-dev.txt**

- torch==2.1.2 (CPU only)
- torchvision==0.16.2
- ultralytics==8.1.0
- onnx==1.14.1
- onnxruntime==1.16.3
- tensorflow==2.14.0

**requirements-inference.txt**

- tflite-runtime==2.14.0

**Verification**

- Torch is CPU build
- No CUDA imports
- NumPy < 2.0
- TF version matches TFLite runtime
-----
**3️⃣ Configuration System (config.yaml)**

All runtime parameters externalized.

Example:

camera:

`  `target\_fps: 5

motion:

`  `threshold: 0.02

temporal:

`  `window\_size: 30

fusion:

`  `w\_vision: 0.8

`  `w\_env: 0.2

logging:

`  `log\_dir: "/home/pi/wildguard\_ai/logs"

`  `max\_bytes: 5242880

`  `backup\_count: 3

**Requirements**

- YAML must load at startup
- No hardcoded thresholds in code
- log\_dir must be configurable
-----
**4️⃣ Logging System (Rotating + Path Safe)**

Use:

logging.handlers.RotatingFileHandler

**Refinements Applied**

1. **Absolute log path support**
   1. Default path defined in config.yaml
   1. No reliance on relative paths
1. **Directory safety**
   1. os.makedirs(log\_dir, exist\_ok=True) at startup
   1. Prevent crash if directory missing
1. **Rotation policy**
   1. Max file size: 5MB
   1. Backup count: 3
   1. Old logs automatically removed

**Verification Checklist**

- Log file created at absolute path
- Directory auto-created if missing
- Rotation works at 5MB
- No crash if log directory absent
-----
**5️⃣ Pydantic Contract Enforcement (Zero-Copy Safe)**

All module communication must use Pydantic models.

-----
**5.1 FrameContext (Zero-Copy Enforced)**

**Requirements**

- Must allow NumPy arrays without coercion
- Must not convert image to list
- Must not trigger hidden memory copies

**Model Rules**

- Use:
- model\_config = ConfigDict(arbitrary\_types\_allowed=True)
- Image field:
  - Type: np.ndarray
  - No casting
  - No validation that alters array
- Construction rule:
  - Use model\_construct() where needed
  - Or custom validator that returns original array reference

**Zero-Copy Policy**

- FrameContext stores original NumPy array reference
- Downstream modules read only
- No .copy() allowed in Phase A
- No array mutation allowed

**Verification**

- Confirm id(frame.image) remains same across modules
- Confirm no .tolist() anywhere
- Confirm no implicit dtype conversion
-----
**5.2 SensorData**

Fields:

- temperature: float
- humidity: float
- gas: float
- wind: float (optional)

Validation:

- Must reject string inputs
- Must reject missing required values
-----
**5.3 AlertPayload**

Fields:

- node\_id: str
- event: str
- confidence: float
- severity: int
- lat: float
- lon: float
- battery: float
- timestamp: float

Validation:

- Confidence 0–1
- Severity constrained
- All required fields enforced
-----
**6️⃣ Abstract Base Interfaces (Contracts Only)**

No implementation yet.

**BaseCamera**

read() -> FrameContext

**BaseSensor**

read() -> SensorData

**BaseCommunicator**

send(alert: AlertPayload)

**Verification**

- No hardware code
- Only abstract definitions
- Enforces swappability
-----
**7️⃣ Frame Identity & Future Temporal Compatibility**

FrameContext must include:

- frame\_id: int
- timestamp: float
- image: np.ndarray

This guarantees compatibility with future:

collections.deque(maxlen=window\_size)

No list-based buffer allowed later.

-----
**8️⃣ Main Orchestrator Stub**

main.py must:

1. Load config.yaml
1. Initialize logging (absolute path safe)
1. Validate directory creation
1. Initialize stub camera + sensor
1. Create basic loop skeleton
1. it will log "Foundation Active" and exit, proving the plumbing works before we add the complexity of AI
1. Exit cleanly

No AI execution yet.

-----
**9️⃣ ARM64 & Pi Safety Verification**

Before Phase A is marked complete:

- Code runs in Python 3.11 venv
- No CUDA import errors
- No GPU-specific code
- Logging writes to configured absolute path
- Memory stable during idle loop
- FrameContext does not copy image
-----
**🎥 PHASE B — Video Input Layer + Adaptive Mock-Clock (Final Locked Version)**

**Objective**

Implement a simulation-based camera module that:

- Produces FrameContext objects
- Preserves zero-copy NumPy frame references
- Simulates real CSI timing accurately
- Prevents timing drift
- Remains ARM64-safe
- Avoids validation overhead
- Handles FPS metadata failures safely

This phase defines the **input boundary of the system**.

-----
**1️⃣ Architectural Role**

Phase B implements:

class VideoFileCamera(BaseCamera):

`    `def read() -> FrameContext

Responsibilities:

- Read video frames
- Determine effective FPS safely
- Assign deterministic frame\_id
- Attach acquisition timestamp
- Apply high-precision mock-clock pacing
- Return zero-copy FrameContext

It does not:

- Perform motion gating
- Perform AI inference
- Perform temporal logic
- Modify image data
-----
**2️⃣ Video Initialization & FPS Determination**

**Step 1: Load Video**

- Use cv2.VideoCapture(video\_path)
- Validate file exists
- Validate cap.isOpened() succeeds
- Log success/failure
-----
**Step 2: Extract FPS Metadata**

metadata\_fps = cap.get(cv2.CAP\_PROP\_FPS)

**FPS Fallback Logic (Locked Guardrail)**

1. If metadata\_fps > 0 → use it
1. Else if config.camera.target\_fps defined → use it
1. Else → fallback to **10 FPS (10 FPS is the industry standard for "Remote Monitoring" because it balances motion-fluidity with low power draw.)**

\
   **NOTE - If we allowed the system to "adapt" to a 60 FPS video during simulation, your laptop would run it fine, but you would get a false sense of security. When you move that same code to the Pi 5, the hardware would "choke" because it can't keep up with that volume of data. By keeping the target around 5–10 FPS, we ensure the simulation matches the real-world limits of your forest node.**

This prevents:

- Division-by-zero
- Infinite fast-loop execution
- Mock-clock instability

Log which FPS source was used.

-----
**3️⃣ FrameContext Creation (Zero-Copy + No Validation Overhead)**

Each frame:

1. Read frame via cap.read()
1. Increment frame\_id
1. Capture timestamp using time.time()
1. Construct object using:

`	`FrameContext.model\_construct(...)

**Why model\_construct() is used**

- Skips Pydantic validation
- Avoids coercion overhead
- Prevents hidden NumPy copying
- Ensures zero-copy behavior

**Zero-Copy Policy (Enforced)**

- Do not call. copy ()
- Do not convert to list
- Do not alter dtype
- Pass original NumPy reference directly

Verification:

id(original\_frame) == id(frame\_context.image)

-----
**4️⃣ High-Precision Mock-Clock (Drift-Free Timing)**

**Purpose**

Ensure simulation:

- Matches real camera pacing
- Does not drift over long runs
- Does not stall if processing is slow
-----
**Timing Strategy (Accumulated Wait Logic)**

At stream start:

start\_time = time.perf\_counter()

frame\_interval = 1.0 / effective\_fps

For frame n:

ideal\_next\_time = start\_time + (n \* frame\_interval)

now = time.perf\_counter()

sleep\_time = ideal\_next\_time - now

**Behavior Rules**

- If sleep\_time > 0 → sleep for that duration
- If sleep\_time <= 0 → do NOT sleep (system catching up)

This guarantees:

- No cumulative drift
- No artificial throttling
- Accurate long-run pacing
-----
**5️⃣ Catch-Up Behavior (Performance Guardrail)**

If processing time exceeds frame interval:

Example:

- Target FPS = 10 → interval = 100 ms
- AI processing = 200 ms

Then:

- sleep\_time becomes negative
- System immediately proceeds
- No blocking
- No artificial slowdown

This ensures:

- Pi 5 never forced to meet unrealistic pacing
- System behaves like real camera hardware
-----
**6️⃣ Deterministic Frame Identity**

Each frame must have:

- Monotonic increasing frame\_id
- Timestamp recorded at acquisition
- No skipped IDs
- No duplicates

This guarantees compatibility with future:

collections.deque(maxlen=N)

for temporal verification.

**NOTE** - The timestamp must be captured immediately after cap.read() and must represent acquisition time, not mock-clock time or post-processing time.

-----
**7️⃣ Logging Requirements**

Phase B must log:

- Video loaded successfully
- Metadata FPS detected
- Fallback FPS used (if applicable)
- Frame acquisition start
- End-of-video reached
- Errors in read()

Must:

- Use RotatingFileHandler
- Use absolute path from config
- Avoid per-frame verbose logging
-----
**8️⃣ Failure Handling**

Must handle:

- Video file not found
- FPS metadata missing
- Frame read failure mid-stream
- End-of-video gracefully

Behavior:

- Raise controlled exception
- Log error clearly
- Do not crash silently
-----
**9️⃣ Performance & Stability Verification**

Before Phase B is complete:

**Zero-Copy Check**

- Confirm image reference unchanged
- No array duplication

**Timing Check**

- Run 1,000+ frames
- Confirm no timing drift
- Confirm actual FPS ≈ target FPS

**CPU Check**

- No GPU used
- CPU-only execution
- Stable load

**Memory Check**

- Run 10+ minutes
- Confirm stable memory usage



**🎯 PHASE C — Motion Gating (Final Locked Version)**

**Objective**

Implement an optimized, power-aware motion gating module that:

- Reduces unnecessary AI inference calls
- Preserves zero-copy FrameContext handling
- Maintains constant memory usage
- Uses proxy-resolution processing for CPU efficiency
- Filters global illumination changes
- Adapts background continuously to prevent ghost artifacts
- Remains fully compatible with Raspberry Pi 5 CPU-only execution
-----
**1️⃣ Architectural Role**

Pipeline position:

VideoFileCamera → MotionGater → (future YOLO)

Responsibilities:

- Accept FrameContext
- Perform lightweight motion analysis
- Filter global lighting shifts
- Return decision: infer or skip
- Maintain constant memory state

It does NOT:

- Modify original frame
- Copy full-resolution frame
- Store frame history beyond one proxy
- Perform AI inference
-----
**2️⃣ Core Design Principles (Locked)**

**Zero-Copy Enforcement**

- Full-resolution image remains untouched in FrameContext
- Motion calculations operate only on downscaled grayscale proxy
- No .copy() of original frame

**Constant Memory Guarantee**

- Only one previous\_proxy\_frame stored
- No growing lists
- No history accumulation
-----
**3️⃣ Proxy Resolution Strategy (CPU Optimization)**

**Rationale**

HD frame (1920×1080) ≈ 2M pixels\
Proxy frame (320×240) ≈ 76K pixels\
→ >90% reduction in computation

**Implementation Flow**

For each FrameContext:

1. Convert full-resolution frame to grayscale
1. cv2.cvtColor(frame.image, cv2.COLOR\_BGR2GRAY)
1. Resize grayscale to proxy resolution (e.g., 320×240)
1. Perform motion analysis on proxy only

The original HD image remains available for YOLO later.

-----
**4️⃣ Motion Calculation (Optimized C++ Path)**

To ensure maximum ARM efficiency:

Use:

- cv2.absdiff(previous\_proxy, current\_proxy)
- cv2.countNonZero(binary\_mask)

These are C++-optimized OpenCV operations and must not be replaced with NumPy subtraction.

-----
**Step-by-Step Motion Logic**

1. If first frame:
   1. Store proxy as baseline
   1. Return False
1. Compute difference:
1. diff = cv2.absdiff(prev\_proxy, curr\_proxy)
1. Apply threshold to isolate changed pixels
1. Compute motion ratio:
1. changed\_pixels = cv2.countNonZero(mask)
1. motion\_ratio = changed\_pixels / total\_proxy\_pixels
1. Compare with:
1. config.motion.threshold
-----
**5️⃣ Global Illumination Filter (Cloud/Shadow Guard)**

**Problem Addressed**

Entire frame brightness shift (cloud passing) falsely appears as 100% motion.

-----
**Implementation Logic**

1. Compute mean brightness of:
   1. previous\_proxy
   1. current\_proxy
1. If:

motion\_ratio > global\_motion\_threshold

AND

abs(mean\_current - mean\_previous) > brightness\_threshold

Then:

Treat as illumination shift

Return False

This prevents:

- Battery waste
- Unnecessary YOLO calls
- Forest-wide brightness panic
-----
**6️⃣ Adaptive Background Update (Ghost Prevention)**

**Problem Addressed**

Static object enters scene → becomes part of background\
Moves later → causes artificial high motion spike

-----
**Refinement Applied**

The previous\_proxy\_frame must be updated **every frame**, regardless of:

- Motion detected
- Motion skipped
- Illumination filtered

This ensures:

- System always reflects latest forest state
- No stale background
- No ghost artifacts
- Stable long-run operation
-----
**7️⃣ State Management**

Stored internally:

- previous\_proxy\_frame
- motion counters:
  - frames\_seen
  - frames\_passed
  - frames\_skipped

Nothing else.

Memory remains constant.

-----
**8️⃣ Logging Requirements**

Log:

- MotionGater initialized
- Proxy resolution used
- Threshold values loaded
- Summary statistics every N frames
- Illumination filter activation (optional aggregated)

Do NOT log:

- Per-frame pixel ratios
- Raw diff values

Logging uses:

- Absolute path
- RotatingFileHandler
- Config-driven limits

**9️⃣ Failure Handling**

Must handle:

- First frame safely
- Resolution change mid-stream
  - Reset baseline
  - Log warning
- Unexpected frame corruption
  - Skip frame
  - Continue safely

No crash allowed.

-----
**🔟 Performance & Stability Verification**

Before Phase C is complete:

**CPU Efficiency**

- Confirm proxy scaling reduces load
- Confirm OpenCV C++ ops used

**Memory Stability**

- Run 15+ minutes
- Confirm constant memory usage

**Functional Tests**

- Static scene → low motion
- Moving smoke plume → localized motion
- Cloud pass → filtered
- Person stops and moves → no ghost spike

**Zero-Copy Check**

- Confirm original FrameContext.image untouched
- No large frame duplication retained


**💡 Optimization Tip**

When implementing the **Global Illumination Filter**, consider using cv2.mean() on the proxy frame. It is an optimized C++ operation that returns the average brightness of the entire image in a single pass, which is much faster than manually iterating through the NumPy array.


**📘 PHASE D — Primary Detection (YOLO Integration — Final Development Mode)**

-----
**Objective**

Integrate YOLO-based smoke/fire detection into the system while ensuring:

- CPU-only execution (ARM64 compatible)
- Zero-copy FrameContext handling
- Motion-gated inference
- Optional ROI-based inference with correct coordinate remapping
- Warm-up initialization
- Enforced Non-Maximum Suppression (NMS)
- Explicit wildfire class filtering
- Absolute model path resolution
- Exception-safe model loading
- Stable memory and logging behavior

This phase establishes reliable, structured vision detection before temporal verification.

-----
**Architectural Position**

Pipeline:

VideoFileCamera → MotionGater → YoloDetector → (Phase E: Temporal Verification)

Responsibilities:

- Accept FrameContext
- Optionally accept ROI
- Run YOLO inference
- Apply built-in NMS
- Filter strictly for wildfire-related classes
- Remap ROI-relative coordinates to full-frame space
- Return structured DetectionResult
- Maintain runtime stability even if model fails

Does NOT:

- Perform temporal verification
- Perform sensor fusion
- Generate alerts
- Convert to TFLite
- Modify FrameContext
-----
**1️⃣ Execution Mode (Development Stage)**

**Backend**

- Ultralytics YOLO
- PyTorch (FP32)
- CPU-only

**Constraints**

- No CUDA
- No GPU usage
- No TensorRT
- No ONNX runtime in this phase
- Batch size fixed to 1

Verification:

- Confirm device = CPU
- Confirm no GPU initialization logs
-----
**2️⃣ Model Path Resolution (Deployment-Safe)**

**Requirement**

Model path must not rely on relative strings.

**Implementation**

- Load model path from config.yaml
- Use absolute path OR resolve via pathlib relative to project root
- Validate file exists before loading

**Verification**

- Model loads correctly under:
  - Terminal execution
  - systemd service
  - Reboot scenario
-----
**3️⃣ Exception-Safe Model Loading**

**Problem Addressed**

If model file is missing or corrupted, system may crash at startup.

**Requirement**

- Wrap model loading and warm-up inside try-except block
- On failure:
  - Log CRITICAL error
  - Set internal flag is\_active = False
  - Prevent detect() from running inference

**Behavior if Model Inactive**

- detect() must return empty DetectionResult
- Main loop continues running
- System remains alive and logs error

This prevents crash loops in field deployment.

-----
**4️⃣ Detector Module Structure**

File:

core/detector.py

Class:

class YoloDetector:

`    `def detect(frame: FrameContext, roi: Optional[tuple] = None) -> DetectionResult

Internal attribute:

self.is\_active: bool

-----
**5️⃣ Input Contract & Zero-Copy Enforcement**

Input:

- FrameContext
  - frame\_id
  - timestamp
  - image (NumPy reference)

Optional:

- ROI (x1, y1, x2, y2)

**Zero-Copy Rules**

- No mutation of frame.image
- ROI cropping must use slice/view
- No duplication of full-resolution frame
- id(frame.image) unchanged after inference
-----
**6️⃣ ROI-Based Inference Support with Coordinate Remapping**

**Purpose**

Allow future motion-based region inference for speed gains while preserving global spatial accuracy.

-----
**Behavior**

**Case 1: roi is None**

- Run full-frame inference
- Bounding boxes already in global coordinates

**Case 2: roi provided**

- Crop frame to ROI
- Run inference on cropped image
- YOLO returns coordinates relative to cropped region

**Mandatory Remapping Step**

For each detected bounding box:

global\_x1 = local\_x1 + x\_offset

global\_y1 = local\_y1 + y\_offset

global\_x2 = local\_x2 + x\_offset

global\_y2 = local\_y2 + y\_offset

Return remapped global coordinates in DetectionResult.

-----
**Verification**

- Detections appear in correct location on full-frame visualization
- Temporal verification (Phase E) receives consistent global coordinates
- ROI mode produces identical logical placement as full-frame mode
-----
**7️⃣ Model Warm-Up (Latency Guardrail)**

During initialization:

- Perform one dummy inference
- Use zero-filled array matching input dimensions
- Discard output

Purpose:

- Initialize CPU kernels
- Prevent first-detection freeze
- Maintain timestamp continuity

Verification:

- First real inference latency comparable to subsequent calls
-----
**8️⃣ Non-Maximum Suppression (NMS Enforcement)**

Requirement:

- Use Ultralytics predict() default behavior
- Ensure built-in NMS remains enabled
- Do not bypass NMS

Effect:

- Overlapping boxes consolidated
- Clean detection output
- Reduced duplicate detections

Verification:

- Large plume produces consolidated bounding boxes
-----
**9️⃣ Explicit Wildfire Class Filtering**

Requirement:

- Immediately after inference, filter detections to:
  - smoke
  - fire

Discard all other classes.

Effect:

- Prevents irrelevant objects from propagating
- Keeps logs and detection results clean
- Reduces risk in decision engine

Verification:

- Non-wildfire objects ignored
- DetectionResult contains only smoke/fire classes
-----
**🔟 Detection Output Structure**

Return structured object:

DetectionResult:

`    `frame\_id: int

`    `timestamp: float

`    `boxes: list of (x1, y1, x2, y2)  # global coordinates

`    `confidences: list of float

`    `class\_labels: list of str

Requirements:

- Must include frame\_id
- Must reflect post-NMS filtered results
- Must not modify FrameContext
- Must contain globally mapped coordinates

**🔁 Timestamp Source Consistency (Critical Temporal Integrity Rule)**

The DetectionResult.timestamp must always be copied directly from:

FrameContext.timestamp

It must NOT be generated using time.time() or time.perf\_counter() inside the detect() method.

**Implementation Location**

File:

core/detector.py

Method:

YoloDetector.detect()

**Mandatory Mapping Rule**

When constructing DetectionResult, use:

timestamp = frame.timestamp

Never regenerate timestamp at inference time.

-----
**Why This Is Critical**

Inference latency is not acquisitioning time.

If YOLO inference takes longer than expected (e.g., 300ms instead of 100ms), regenerating a timestamp during detection would:

• Introduce artificial timeline drift\
• Distort TemporalVerifier time-window logic\
• Break minimum persistence time guarantees\
• Misrepresent real-world event timing

Temporal verification (Phase E) depends on accurate capture-time alignment for:

• Time-floor enforcement (e.g., ≥ 2.0 seconds persistence)\
• Stale buffer flush logic\
• Decay window accuracy\
• Motion-gating gap handling

Preserving acquisition timestamps guarantees:

• Millisecond-accurate persistence tracking\
• Drift-free temporal evaluation\
• Hardware slowdown immunity\
• Scientific consistency in time-based detection

This rule ensures that system timing always reflects **when the frame was captured**, not when inference completed.

-----
**1️⃣1️⃣ Motion-Gated Execution Rule**

YOLO must execute only if:

MotionGater.should\_infer(frame) == True

AND

self.is\_active == True

If model inactive or no motion:

- Skip inference
- Return empty DetectionResult
- Continue loop safely
-----
**1️⃣2️⃣ Logging Requirements**

Must log:

- Absolute model path used
- Model load success or CRITICAL failure
- Warm-up completion
- CPU-only confirmation
- Aggregated inference timing
- Detection counts (aggregate)

Must NOT log:

- Raw tensor outputs
- Per-frame verbose bounding boxes

Logging uses:

- Absolute path
- RotatingFileHandler
- Config-driven limits
-----
**1️⃣3️⃣ Performance & Stability Verification**

Before Phase D completion:

**CPU Check**

- Confirm CPU-only execution
- No CUDA context

**Warm-Up Check**

- No freeze on first real detection

**NMS Check**

- Overlapping detections consolidated

**Class Filter Check**

- Only smoke/fire remain

**ROI Remapping Check**

- Cropped inference boxes correctly mapped to global frame

**Exception Handling Check**

- Corrupted model does not crash system
- is\_active flag works

**Memory Stability**

- Run 15+ minutes
- No tensor accumulation
- Stable memory footprint

**Motion Gate Integration**

- YOLO not triggered without motion


**📘 PHASE E — Temporal Verification (Final Robust, Time-Aware Confirmation Layer)**

-----
**Objective**

Implement a deterministic, constant-memory temporal verification layer that:

- Eliminates single-frame false positives
- Tracks drifting and expanding smoke
- Handles motion-gating gaps safely
- Enforces minimum real-world persistence time
- Prevents flicker using decay logic
- Flushes stale detections before evaluation
- Continues operating even when no motion is detected
- Produces stable, professional verification output

This phase transforms frame-level detections into **time-validated wildfire events**.

-----
**Architectural Position**

Pipeline:

VideoFileCamera

`    `→ MotionGater

`        `→ YoloDetector

`            `→ TemporalVerifier   ← Phase E

`                `→ (Next Phase)

Responsibilities:

- Accept DetectionResult (including empty results)
- Maintain sliding time-aware buffer
- Apply spatial + temporal consistency checks
- Enforce minimum time persistence
- Apply soft-exit decay
- Output verified detections only

Does NOT:

- Store images
- Modify FrameContext
- Perform sensor fusion
- Generate alerts
-----
**1️⃣ Core Design Principles (Locked)**

**Constant Memory**

- collections.deque(maxlen=window\_size)
- Automatic removal of oldest entries
- No growing buffers

**Timestamp-Based Evaluation**

- Every DetectionResult includes timestamp
- Logic based on elapsed seconds
- Not purely frame-count based

**Deterministic & Bounded Complexity**

- O(1) or small O(N), where N = deque size
- No nested unbounded loops
- No probabilistic tracking
-----
**2️⃣ Continuous update() Invocation Rule**

**Mandatory Behavior**

TemporalVerifier.update() must be called:

- For every frame processed
- Even when MotionGater skipped inference
- Even when DetectionResult is empty
-----
**Purpose**

This ensures:

- Stale flush logic continues running
- Decay timers continue decreasing
- Verified state can expire naturally
- System does not freeze in last known state
-----
**3️⃣ Temporal Buffer Structure**

File:

core/temporal\_verify.py

Class:

class TemporalVerifier:

`    `def update(detection: DetectionResult) -> VerifiedResult

-----
**Deque Entry Contains**

- frame\_id
- timestamp
- bounding boxes
- confidences
- class labels

No image data stored.

-----
**4️⃣ Stale Buffer Flush (Pre-Evaluation Guardrail)**

Before persistence logic runs:

while buffer not empty AND

(current\_time - buffer[0].timestamp > time\_window\_seconds):

`    `buffer.popleft()

**🔁 Timestamp Anchor Rule (Critical)**

current\_time must always be derived from the incoming DetectionResult.timestamp.

Implementation rule:

current\_time = detection.timestamp

It must NOT be generated using time.time() or time.perf\_counter() inside the TemporalVerifier.

Reason:

Temporal logic must remain anchored to frame acquisition time, not system clock time, to prevent drift caused by inference latency or CPU load spikes.

Purpose:

- Remove entries older than sliding time window
- Prevent mixing stale and fresh detections
- Protect against long camera inactivity

This runs every time update() is called — including empty results.

-----
**5️⃣ Spatial Matching Logic (IoU + Proximity)**

Bounding box match condition:

IoU > 0.3

OR

CenterDistance < 10% of frame width

Ensures:

- Expanding smoke tracked
- Drifting smoke tracked
- Slight jitter tolerated
-----
**6️⃣ Temporal Persistence Requirements**

A detection is verified only if ALL conditions satisfied:

**1. Frame Count Threshold**

Appears in ≥ M frames within buffer.

**2. Time Window Constraint**

Those frames occur within last N seconds.

**3. Minimum Persistence Time (Time-Floor)**

Detection exists for at least:

min\_persistence\_seconds (e.g., 1.5–2.0s)

Prevents high-FPS short spikes from passing.

-----
**7️⃣ Handling Motion-Gating Gaps**

Because update() is always called:

- Timestamp-based evaluation continues
- Empty frames contribute to time progression
- Old detections expire naturally
- Decay logic progresses correctly

No special handling required beyond consistent invocation.

-----
**8️⃣ Decay Logic (Soft Exit Mechanism)**

Once detection verified:

- Maintain Verified state for X frames (decay window)
- If YOLO misses briefly:
  - Remain verified within decay window
- If absence exceeds decay threshold:
  - Reset verification

Decay countdown progresses even during empty DetectionResult calls.

-----
**9️⃣ Confidence Aggregation**

Confidence determined deterministically:

- Mean confidence across persistent frames\
  OR
- Most recent confidence if stable

No probabilistic weighting.

-----
**🔟 VerifiedResult Structure**

Return:

VerifiedResult:

`    `frame\_id

`    `timestamp

`    `boxes (global coordinates)

`    `confidence (aggregated)

`    `class\_label

`    `persistence\_score

Requirements:

- Global coordinates only
- No image data
- No modification of DetectionResult
-----
**1️⃣1️⃣ Logging Requirements**

Must log:

- Initialization parameters
- Window size
- Time window
- Minimum persistence seconds
- Decay window
- Verified events
- Verification reset events (optional aggregate)

Must NOT log:

- Per-frame IoU calculations
- Entire buffer contents

Logging uses:

- Absolute path
- RotatingFileHandler
-----
**1️⃣2️⃣ Performance & Stability Verification**

Before Phase E completion:

**Continuous Invocation Check**

- update() called even when no motion
- Decay completes correctly
- Verified state resets naturally

**Stale Flush Check**

- Entries older than time window removed
- No mixing stale and fresh detections

**Time-Floor Check**

- <1s spike rejected
- ≥2s smoke verified

**Motion Gap Check**

- Long inactivity resets properly

**Decay Check**

- Brief occlusion does not flicker
- Sustained disappearance resets detection

**Memory Check**

- Deque bounded
- No memory growth

**CPU Check**

- Temporal logic negligible relative to YOLO


**💡 Senior Lead Optimization Tip: The "Early Exit"**

To keep the update() method O(1) for the 90% of the time when there is no motion:

- **The Logic:** If the incoming DetectionResult is empty AND the buffer is empty AND there is no active VerifiedState in decay, exit the function immediately after the **Stale Flush**.
- **Why:** This saves a few CPU cycles on the Raspberry Pi 5 by skipping the persistence math when there's nothing to persist.


**📘 PHASE F — Secondary Classification (Refinement & False-Positive Suppression)**

-----
**Objective**

Introduce a lightweight secondary classification layer that:

- Refines temporally verified detections
- Reduces false positives (fog, dust, glare, clouds)
- Uses contextual padding around ROI
- Supports adaptive small-batch classification
- Preserves texture details during resizing
- Maintains CPU-only compatibility
- Preserves zero-copy and constant-memory constraints
- Remains fully deployable on Raspberry Pi 5

This phase improves semantic reliability after temporal verification.

-----
**Architectural Position**

Pipeline:

VideoFileCamera

`    `→ MotionGater

`        `→ YoloDetector

`            `→ TemporalVerifier

`                `→ SecondaryClassifier   ← Phase F

`                    `→ (Phase G)

Responsibilities:

- Accept VerifiedResult
- Extract padded ROIs from original frame
- Perform batch classification using MobileNetV3
- Filter non-wildfire detections
- Output refined detection results

Does NOT:

- Store images long-term
- Modify FrameContext
- Perform sensor fusion
- Generate alerts
-----
**1️⃣ Core Design Principles (Locked)**

**CPU-Only Execution**

- FP32 during development
- No GPU usage
- No CUDA
- No TensorRT

**ROI-Only Classification**

- Never classify full frame
- Only verified bounding boxes processed

**Zero-Copy Preservation**

- Use slicing for ROI extraction
- Do not copy full-resolution frame
- Do not mutate FrameContext

**Constant Memory**

- No ROI caching
- No growing history
- Stateless per-call classification
-----
**2️⃣ Module Structure**

File:

core/secondary\_classifier.py

Class:

class SecondaryClassifier:

`    `def classify(frame: FrameContext, verified: VerifiedResult) -> RefinedResult

-----
**3️⃣ Contextual Padding (Edge Rule)**

**Problem**

Exact bounding box slicing may clip smoke edges.

**Refinement Applied**

When extracting ROI:

- Add 10–20% padding around box
- Ensure bounds remain within frame limits:

x1 = max(0, x1 - padding)

y1 = max(0, y1 - padding)

x2 = min(frame\_width, x2 + padding)

y2 = min(frame\_height, y2 + padding)

Purpose:

- Preserve contrast between smoke and trees
- Improve early-stage smoke detection
- Avoid texture clipping

Verification:

- No out-of-bounds slicing
- ROI includes surrounding context
-----
**4️⃣ ROI Extraction Logic**

For each verified box:

1. Apply contextual padding
1. Slice from original frame
1. Resize to model input size (e.g., 224×224)
1. Convert to tensor

Constraints:

- Must not modify original frame
- Must not duplicate entire frame
- Only ROI portion processed
-----
**5️⃣ Texture-Preserving Resizing**

**Problem**

Standard interpolation can blur smoke texture.

**Refinement Applied**

When resizing:

- If downscaling → use cv2.INTER\_AREA
- If upscaling → use cv2.INTER\_CUBIC

Purpose:

- Preserve smoke “wispiness”
- Maintain high-frequency texture
- Improve classifier discrimination

Verification:

- Resizing uses correct interpolation method
- No default interpolation used implicitly
-----
**6️⃣ Adaptive Small-Batch Classification**

**Problem**

Multiple simultaneous verified ROIs inefficient if processed individually.

**Refinement Applied**

classify() must:

- Accept multiple ROIs
- Stack into small batch tensor
- Perform single inference call

Benefits:

- More efficient CPU usage
- Reduced inference overhead
- Better Pi 5 performance

Constraints:

- Batch size small (e.g., ≤ 4–8 typical)
- No dynamic memory growth
- No persistent tensor storage

Verification:

- One inference call per frame
- Output aligned with input ROI order
-----
**7️⃣ Classifier Model (MobileNetV3)**

**Purpose**

Differentiate:

- Wildfire smoke
- Fog
- Dust
- Cloud
- Non-smoke artifacts

**Execution Mode (Development)**

- FP32
- CPU-only
- Absolute path loading
- try-except guarded
- is\_active flag for failure safety

If inactive:

- Pass through VerifiedResult
- Log CRITICAL error
- Continue system operation
-----
**8️⃣ Classification Decision Logic**

For each ROI:

- Obtain class probabilities
- Select highest-confidence class

If class = wildfire-smoke:

- Accept ROI

Else:

- Reject ROI

If all ROIs rejected:

- Return empty RefinedResult
-----
**9️⃣ RefinedResult Structure**

Return:

RefinedResult:

`    `frame\_id

`    `timestamp

`    `boxes (global coordinates)

`    `confidence (updated or original)

`    `class\_label (refined)

`    `persistence\_score

Requirements:

- Preserve global coordinates
- No modification of VerifiedResult object
- Return only accepted wildfire detections
-----
**🔟 Logging Requirements**

Must log:

- Model loaded successfully
- Absolute model path used
- CPU-only confirmation
- Batch size per call (aggregate)
- Rejection statistics (aggregate)

Must NOT log:

- Raw probability tensors
- Per-frame verbose classification output

Logging uses:

- Absolute path
- RotatingFileHandler
-----
**1️⃣1️⃣ Performance & Stability Verification**

Before Phase F completion:

**CPU Check**

- Confirm CPU-only execution
- No CUDA context

**Padding Check**

- ROI padding applied correctly
- No clipping beyond frame

**Batch Processing Check**

- Multiple ROIs processed in single call
- Order preserved

**Texture Resizing Check**

- INTER\_AREA used for downscale
- INTER\_CUBIC used for upscale

**Memory Stability**

- No image caching
- No growing tensor storage
- Stable memory over long run

**Functional Validation**

- Real smoke → accepted
- Fog/dust/cloud → rejected
- Thin early smoke detected

**Failure Handling**

- Corrupted model does not crash system
- is\_active flag works

**💡 Final Implementation Guardrail: "The Confidence Re-Normalization"**

To ensure Phase F integrates perfectly with the upcoming **Phase G (Sensor Fusion)**, I have one critical technical refinement for the code implementation.

- **The Refinement:** When the secondary classifier "Refines" the confidence, do not just replace the YOLO confidence. Use a **Geometric Mean** or a weighted combination.
- **The Logic:** $\text{Final\\_Vision\\_Conf} = \sqrt{\text{YOLO\\_Conf} \times \text{MobileNet\\_Conf}}$
- **Why:** If YOLO is 95% sure and MobileNet is 90% sure, the result should still be very high. If YOLO is 90% but MobileNet says it's 20% likely to be smoke, the Geometric Mean will "tank" the score, preventing a false alarm.





**📘 PHASE G — Sensor Fusion (Industrial-Grade, Early-Detection Risk Engine)**

-----
**Objective**

Combine refined vision confidence with environmental intelligence to produce a mission-ready wildfire risk score that:

- Uses deterministic weighted fusion
- Handles stale sensor readings safely
- Applies logarithmic gas normalization
- Implements rapid gas spike detection (ΔGas logic)
- Calibrates thresholds using the 30-30-30 wildfire rule
- Falls back safely when sensors fail
- Maintains constant memory and CPU efficiency

This phase produces the **FinalRiskResult** used for decision logic.

-----
**Architectural Position**

Pipeline:

VideoFileCamera

`    `→ MotionGater

`        `→ YoloDetector

`            `→ TemporalVerifier

`                `→ SecondaryClassifier

`                    `→ SensorFusionEngine   ← Phase G

`                        `→ (Phase H)

Responsibilities:

- Accept RefinedResult
- Accept SensorData
- Validate sensor freshness
- Normalize environmental values
- Apply ΔGas logic
- Compute Sensor\_Risk
- Apply weighted fusion
- Output FinalRiskResult

Does NOT:

- Generate alerts
- Control hardware
- Store long-term sensor history
-----
**1️⃣ Core Design Principles (Locked)**

**Deterministic Weighted Fusion**

FinalScore = (W\_vision × Vision\_Conf)

`           `+ (W\_env × Sensor\_Risk)

Constraints:

- W\_vision + W\_env = 1
- Vision\_Conf ∈ [0,1]
- Sensor\_Risk ∈ [0,1]
- FinalScore ∈ [0,1] (clamped)
-----
**Vision Confidence**

Vision\_Conf = refined\_result.confidence 

Because the geometric mean must already have been applied inside Phase F.

Phase G must treat Vision\_Conf as final and normalized.

-----
**Constant Memory Rule**

- No long-term sensor storage
- Only minimal short-term state for ΔGas detection
- No growing arrays
- O(1) memory
-----
**2️⃣ Updated SensorData Contract**

SensorData:

`    `temperature: float

`    `humidity: float

`    `gas: float

`    `wind: float (optional)

`    `last\_update: float

Validated via Pydantic.

-----
**3️⃣ Sensor Staleness Guardrail**

If:

current\_time - last\_update > 5 seconds

**🔁 Timestamp Anchor Rule (Sensor Fusion)**

current\_time must always be derived from the incoming frame timestamp:

current\_time = refined\_result.timestamp

It must NOT use system clock (time.time() or perf\_counter()).

Reason:

Sensor staleness evaluation and ΔGas logic must remain synchronized with the vision acquisition timeline to prevent cross-clock drift.


Then:

effective\_W\_env = 0

FinalScore = Vision\_Conf

Log WARNING.

Prevents zombie sensor influence.

-----
**4️⃣ 30-30-30 Calibration Rule**

**Industry Reference**

Extreme wildfire conditions when:

- Temperature > 30°C
- Humidity < 30%
- Wind > 30 km/h
-----
**Calibration Requirement**

Normalization thresholds in config.yaml must ensure:

If:

Temp ≥ 30°C

Humidity ≤ 30%

Wind ≥ 30 km/h

Then:

Sensor\_Risk ≥ 0.8

This ensures:

- Scientifically credible thresholding
- Industry-aligned logic
- Explainable design in review
-----
**5️⃣ Environmental Normalization**

All values normalized to [0,1].

-----
**Temperature**

Linear normalization between configured min/max.

Higher temp → higher risk.

-----
**Humidity**

Inverse linear normalization.

Lower humidity → higher risk.

-----
**Wind**

Linear normalization.

Higher wind → higher spread risk.

-----
**Gas (Logarithmic Normalization)**

normalized\_gas = log(1 + gas\_value) / log(1 + gas\_max)

Clamped to [0,1].

Purpose:

- Amplify early chemical signature
- Prevent flat linear scaling
-----
**6️⃣ VOC ΔGas (Derivative Logic)**

**Problem**

Gas baseline drifts naturally.

Absolute threshold unreliable.

-----
**Refinement Applied**

Track short-term previous gas reading:

Store:

previous\_gas\_value

previous\_timestamp

At each update:

delta\_ratio = (previous\_gas - current\_gas) / previous\_gas

delta\_time = current\_time - previous\_timestamp

If:

delta\_ratio ≥ 20%

AND

delta\_time ≤ 10 seconds

Then:

Sensor\_Risk = 1.0

Overrides normalized value.

Purpose:

- Detect fresh smoke arrival
- Trigger rapid elevation
- Prevent slow baseline drift issues
-----
**State Management**

Only store:

- Previous gas value
- Previous timestamp

No historical arrays.

Memory remains constant.

-----
**7️⃣ Sensor\_Risk Aggregation**

If no ΔGas spike:

Sensor\_Risk = Σ (sensor\_weight\_i × normalized\_value\_i)

Sensor weights:

- Defined in config.yaml
- Sum to 1.0

If ΔGas spike triggered:

Sensor\_Risk = 1.0

-----
**8️⃣ Graceful Sensor Fallback**

If:

SensorData is None

Then:

FinalScore = Vision\_Conf

Log WARNING.

System continues operating.

-----
**9️⃣ Final Fusion Logic**

If sensor valid and fresh:

FinalScore = (W\_vision × Vision\_Conf)

`           `+ (W\_env × Sensor\_Risk)

If stale or missing:

FinalScore = Vision\_Conf

Clamp result to [0,1].

-----
**🔟 Output Structure**

FinalRiskResult:

`    `frame\_id

`    `timestamp

`    `boxes

`    `final\_score

`    `vision\_conf

`    `sensor\_risk

`    `class\_label

Fully Pydantic validated.

No image data included.

-----
**1️⃣1️⃣ Logging Requirements**

Must log:

- Fusion engine initialized
- 30-30-30 calibration confirmation
- Logarithmic gas normalization mode
- ΔGas spike events
- Sensor stale events
- Sensor fallback events
- Elevated risk events (aggregate)

Must NOT log:

- Raw per-frame sensor stream
- Full calculation details

Logging uses:

- Absolute path
- RotatingFileHandler
-----
**1️⃣2️⃣ Performance & Stability Verification**

Before Phase G completion:

**30-30-30 Check**

- Config thresholds produce Sensor\_Risk ≥ 0.8
- Confirm deterministic behavior

**ΔGas Check**

- Rapid 20% drop triggers max risk
- Slow drift does not

**Staleness Check**

- Sensor older than 5s ignored
- Vision-only fallback working

**Fallback Check**

- SensorData None → FinalScore = Vision\_Conf

**Memory Check**

- Only previous gas stored
- No history growth

**CPU Check**

- Minimal arithmetic overhead
- No FPS degradation


**📘 PHASE H — Decision Engine (Deployment-Grade Risk Classification & Alert Control)**

-----
**Objective**

Implement a deterministic decision layer that:

- Converts FinalRiskResult into severity states
- Applies strict hysteresis with buffer zones
- Enforces persistence-based de-escalation
- Supports ΔGas-based force-alert override
- Prevents alert chatter
- Maintains constant memory and O(1) computation
- Produces structured DecisionResult

This phase transforms risk scoring into **stable, field-ready operational decisions**.

-----
**Architectural Position**

Pipeline:

VideoFileCamera

`    `→ MotionGater

`        `→ YoloDetector

`            `→ TemporalVerifier

`                `→ SecondaryClassifier

`                    `→ SensorFusionEngine

`                        `→ DecisionEngine   ← Phase H

`                            `→ (Phase I)

Responsibilities:

- Accept FinalRiskResult
- Classify severity state
- Apply hysteresis buffer zone
- Apply de-escalation delay
- Apply force-alert override
- Output structured decision result

Does NOT:

- Transmit alerts
- Interface with LoRa
- Modify upstream modules
- Store historical time series
-----
**1️⃣ Core Design Principles (Locked)**

**Deterministic Threshold Classification**

Thresholds defined in config.yaml:

low: 0.3

elevated: 0.6

critical: 0.8

hysteresis\_margin: 0.05

No probabilistic modeling.\
No dynamic threshold shifting.

-----
**Constant Memory**

Maintain only:

- previous\_state
- elevated\_counter
- deescalation\_counter
- Small bounded integers only

No arrays.\
No historical storage.

-----
**O(1) Per Frame**

Single-pass evaluation.\
Fixed number of comparisons.\
Negligible CPU impact.

-----
**2️⃣ Severity State Definitions**

Enumerated states:

- SAFE
- LOW\_RISK
- ELEVATED
- CRITICAL

Mapping driven by threshold + hysteresis logic.

-----
**3️⃣ Hysteresis Buffer Zone (Dead-Band Logic)**

**Purpose**

Prevent state oscillation near thresholds.

-----
**Transition Rules**

Let margin = hysteresis\_margin (e.g., 0.05)

**Escalation (Immediate)**

SAFE → LOW\_RISK       if FinalScore ≥ low\_threshold

LOW\_RISK → ELEVATED   if FinalScore ≥ elevated\_threshold

ELEVATED → CRITICAL   if FinalScore ≥ critical\_threshold

-----
**De-escalation (Buffered)**

LOW\_RISK → SAFE

if FinalScore < (low\_threshold - margin)

ELEVATED → LOW\_RISK

if FinalScore < (elevated\_threshold - margin)

CRITICAL → ELEVATED

if FinalScore < (critical\_threshold - margin)

This creates a “dead-band” zone preventing chatter.

-----
**4️⃣ Persistence-Based De-escalation (Sticky Alert Logic)**

**Problem**

Temporary smoke occlusion should not cancel alerts.

-----
**Refinement Applied**

When in:

CRITICAL

De-escalation to ELEVATED only occurs if:

FinalScore < (critical\_threshold - margin)

FOR Y consecutive frames

Y loaded from config (e.g., 30 frames @ 10 FPS ≈ 3 seconds).

Maintain:

deescalation\_counter

If counter < Y:

- Remain in CRITICAL

If counter ≥ Y:

- Transition to ELEVATED

Same logic may apply for:

ELEVATED → LOW\_RISK if desired (configurable).

-----
**5️⃣ Elevated Consecutive Trigger Logic**

To avoid false alerts:

If state == ELEVATED:

Maintain:

elevated\_counter

If:

elevated\_counter ≥ configured\_limit

Then:

alert\_trigger = True

Else:

alert\_trigger = False

Single-frame elevated spikes do not trigger alert.

-----
**6️⃣ Force-Alert Override (ΔGas Priority)**

**Condition**

If from Phase G:

Sensor\_Risk == 1.0

AND this is due to ΔGas spike,

Then:

- Immediately set state to CRITICAL
- Immediately set alert\_trigger = True
- Bypass elevated\_counter logic

Purpose:

- Rapid chemical spike must not wait
- Immediate response for fresh ignition
-----
**7️⃣ Decision Output Structure**

Return:

DecisionResult:

`    `frame\_id

`    `timestamp

`    `final\_score

`    `severity\_level

`    `alert\_trigger

`    `vision\_conf

`    `sensor\_risk

Requirements:

- Must not modify FinalRiskResult
- Fully Pydantic validated
- No image data included
-----
**8️⃣ Safe Fallback Behavior**

If:

- Sensor stale
- Sensor None

Decision operates solely on Vision\_Conf.

System must not crash.

-----
**9️⃣ Logging Requirements**

Must log:

- Initialization parameters
- Thresholds and hysteresis margin
- State transitions (only on change)
- Alert trigger events
- Force-alert override activations
- De-escalation confirmations

Must NOT log:

- Per-frame evaluations
- Raw comparison math

Logging uses:

- Absolute path
- RotatingFileHandler
-----
**🔟 Performance & Stability Verification**

Before Phase H completion:

**Hysteresis Check**

- Boundary hover does not flicker
- Dead-band working

**Persistence De-escalation Check**

- CRITICAL does not drop immediately
- Requires Y consecutive low frames

**Elevated Counter Check**

- Single elevated frame does not trigger
- Sustained elevated triggers

**Force-Alert Check**

- ΔGas spike triggers immediate alert
- No waiting for counters

**Memory Check**

- Only bounded counters stored
- No memory growth

**CPU Check**

- No FPS degradation
- O(1) evaluation confirmed


**📘 PHASE I — Alert Packaging & Communication (Binary LoRa Transmission Layer)**

-----
**Objective**

Implement a field-reliable alert communication layer that:

- Converts DecisionResult into a structured AlertPayload
- Serializes payload into compact binary format
- Uses explicit byte order (endianness-safe)
- Transmits via LoRa with long-range configuration (SF10–SF11)
- Prevents duplicate transmissions
- Supports resend interval for sustained CRITICAL states
- Maintains constant memory and deterministic behavior
- Remains fully deployable on Raspberry Pi 5

This phase produces **compact, hardware-safe LoRa alert packets** ready for forest deployment.

-----
**Architectural Position**

Pipeline:

VideoFileCamera

`    `→ MotionGater

`        `→ YoloDetector

`            `→ TemporalVerifier

`                `→ SecondaryClassifier

`                    `→ SensorFusionEngine

`                        `→ DecisionEngine

`                            `→ AlertManager   ← Phase I

`                                `→ LoRaTransmitter

Responsibilities:

- Accept DecisionResult
- Determine if alert must be sent
- Build AlertPayload
- Serialize to compact binary
- Transmit via LoRa
- Suppress duplicates
- Handle retries safely

Does NOT:

- Perform AI inference
- Modify upstream data
- Implement GSM/satellite fallback
-----
**1️⃣ Core Design Principles (Locked)**

**Event-Driven Transmission**

Transmit only when:

- alert\_trigger == True
- State transition occurs
- Sustained CRITICAL resend interval reached

No per-frame streaming.

-----
**Constant Memory**

Maintain only:

- last\_sent\_state
- last\_sent\_timestamp
- Small bounded retry counter

No alert history arrays.

-----
**Compact Binary Serialization (Mandatory)**

Do NOT use JSON.

Must use:

- Fixed binary struct
- Deterministic field order
- Tight numeric encoding

Target payload size:

- Preferably ≤ 30 bytes
- Always < 50 bytes
- Never > 255 bytes
-----
**2️⃣ AlertPayload (Logical Structure)**

Validated via Pydantic before serialization:

AlertPayload:

`    `node\_id: str

`    `timestamp: float

`    `severity\_level: int

`    `final\_score: float

`    `vision\_conf: float

`    `sensor\_risk: float

`    `latitude: float

`    `longitude: float

`    `battery\_level: float

-----
**3️⃣ Binary Serialization Strategy**

Create method:

serialize\_to\_binary(payload: AlertPayload) -> bytes

-----
**Numeric Packing Strategy**

- Convert severity to uint8
- Quantize confidence values (×100 → uint16)
- Scale GPS (e.g., ×1e6 → int32)
- Quantize battery (×100 → uint16)
- Use compressed timestamp (e.g., uint32)
-----
**Explicit Endianness (Mandatory)**

Must explicitly define byte order in struct.pack():

Example:

struct.pack('<B B H H H i i H I', ...)

Where:

- < → Little Endian\
  OR
- > → Big Endian

Byte order must be explicitly chosen and documented.

Purpose:

- Ensure cross-device consistency
- Prevent corrupted interpretation on ESP32 or other gateways
- Avoid architecture-dependent bugs

Endianness must remain fixed across all nodes and receivers.

-----
**4️⃣ Payload Size Constraint**

Final packet must:

- Remain < 50 bytes
- Preferably ~25–30 bytes
- Be verified before transmission

Log payload size during initialization (once).

-----
**5️⃣ LoRa Transmission Module**

File:

io/comms/lora\_transmitter.py

Class:

class LoRaTransmitter:

`    `def send(data: bytes) -> bool

Responsibilities:

- Accept raw binary bytes
- Send via configured interface (SPI/serial)
- Return success/failure

No JSON conversion here.

-----
**6️⃣ Radio Configuration (Range Optimization)**

**Spreading Factor (SF)**

Set LoRa to:

- SF10 or SF11

Because:

- Payload small (~25 bytes)
- Higher SF increases range and penetration
- Remains within 1% duty cycle limits

Purpose:

- Improve forest canopy penetration
- Improve valley transmission reliability
- Increase alert delivery probability

Radio parameters must be configurable via config.yaml.

-----
**7️⃣ Transmission Rules**

Send alert if:

- CRITICAL state transition
- Sustained ELEVATED state
- Resend interval exceeded during ongoing CRITICAL

Suppress transmission if:

current\_state == last\_sent\_state

AND

(current\_time - last\_sent\_timestamp) < resend\_interval

-----
**8️⃣ Duplicate Suppression**

Maintain:

last\_sent\_state

last\_sent\_timestamp

Prevents:

- Radio congestion
- Battery drain
- Redundant gateway alerts
-----
**9️⃣ Failure Handling**

If transmission fails:

- Log ERROR
- Increment retry counter
- Retry limited times
- Do not block main loop

If repeated failures:

- Log CRITICAL
- Continue operation

System must never crash due to LoRa failure.

-----
**🔟 Logging Requirements**

Must log:

- AlertManager initialized
- Node ID
- Selected endianness
- Payload size
- Radio SF setting
- Transmission success
- Transmission failure
- Retry attempts
- Duplicate suppression events

Must NOT log:

- Raw payload bytes each frame
- Per-frame serialized output

Logging uses:

- Absolute path
- RotatingFileHandler
-----
**1️⃣1️⃣ Performance & Stability Verification**

Before Phase I completion:

**Endianness Check**

- Packet decoded correctly on receiver
- No byte-order corruption

**Payload Size Check**

- Confirm size < 50 bytes
- Confirm struct packing consistent

**SF Range Check**

- SF10/SF11 configured
- No duty cycle violation

**Duplicate Suppression Check**

- No repeated rapid sends
- Resend interval functioning

**Failure Handling Check**

- LoRa unplugged → no crash
- Retry bounded

**Memory Check**

- Only small state variables stored
- No memory growth

**CPU Check**

- Serialization negligible overhead
- No FPS degradation



**📘 PHASE J — System Integration, Runtime Orchestration & Field Hardening**

-----
**Objective**

Integrate all system modules into a stable, deployment-ready runtime that:

- Executes the full wildfire detection pipeline deterministically
- Preserves zero-copy frame handling
- Maintains constant memory behavior
- Implements heartbeat monitoring
- Enforces FPS throttling for thermal stability
- Supports simulation and hardware modes
- Performs atomic, kernel-safe shutdown
- Verifies 30-30-30 calibration at startup
- Is ready for Raspberry Pi 5 field deployment

This phase ensures the system operates as a **robust, production-grade service**.

-----
**Architectural Position**

Full pipeline (unchanged):

Camera

`    `→ MotionGater

`        `→ YoloDetector

`            `→ TemporalVerifier

`                `→ SecondaryClassifier

`                    `→ SensorFusionEngine

`                        `→ DecisionEngine

`                            `→ AlertManager

`                                `→ LoRaTransmitter

Phase J orchestrates this pipeline without altering module responsibilities.

-----
**1️⃣ Runtime Orchestrator (main.py)**

Responsibilities:

- Load config.yaml
- Initialize logging
- Validate configuration
- Initialize modules
- Register signal handlers
- Execute deterministic main loop
- Apply FPS governor
- Handle graceful shutdown
-----
**2️⃣ Execution Order (Locked)**

Per frame:

1. Acquire FrameContext
1. MotionGater
1. YoloDetector (if motion)
1. TemporalVerifier.update() (always)
1. SecondaryClassifier (if verified)
1. SensorFusionEngine
1. DecisionEngine
1. AlertManager
1. Heartbeat check
1. FPS governor sleep

No changes to earlier-phase logic.

-----
**3️⃣ FPS Governor (Thermal Stability)**

Maintain fixed loop frequency:

frame\_interval = 1 / target\_fps

sleep(max(0, frame\_interval - elapsed\_time))

Purpose:

- Prevent thermal throttling
- Maintain stable temporal behavior
- Keep CPU usage predictable

Target FPS defined in config.yaml.

-----
**4️⃣ 30-30-30 Calibration Startup Verification**

This is a **startup confirmation log only**.

At boot:

System validates that config thresholds satisfy:

- Temperature ≥ 30°C
- Humidity ≤ 30%\
  → Sensor\_Risk enters at least ELEVATED zone

If validated, log:

[INIT] 30-30-30 Rule Calibration Verified: Temp > 30C + Hum < 30% -> ELEVATED Risk

If misconfigured:

- Log WARNING
- Continue execution

No recalculation logic added.\
No additional runtime checks added.\
Calibration enforcement remains in Phase G.

-----
**5️⃣ Heartbeat Logging**

Every N frames (e.g., 600):

Log concise summary:

[HEARTBEAT] FPS: X.X | RAM: XXXMB | Temp: XX°C | State: CURRENT\_STATE

Purpose:

- Confirm system alive
- Avoid log flooding
- Provide ranger-readable status
-----
**6️⃣ Atomic Shutdown (Signal Handling)**

System must catch:

- SIGINT
- SIGTERM

Using Python signal module.

-----
**graceful\_exit() Procedure**

On shutdown:

1. Stop main loop
1. camera.release()
1. time.sleep(0.5) ← Kernel release stabilization delay
1. lora.close()
1. Flush logs
1. sys.exit(0)

Purpose of 0.5s delay:

- Allow /dev/video0 to fully unbind
- Prevent device busy error on rapid restart
- Ensure systemd restarts cleanly

No lock-files introduced.\
No persistent flags created.

-----
**7️⃣ Configuration Loading with Safe Defaults**

- Use safe fallback strategy for non-critical parameters
- Log missing keys
- Fail fast only for critical configuration (e.g., model path)

No repeated validation of upstream module logic.

-----
**8️⃣ Error Isolation**

System must continue operation if:

- Sensor unavailable → Vision-only fallback
- Secondary classifier inactive → Use YOLO confidence
- LoRa failure → Retry and continue
- Camera temporary failure → Log and retry

No cascading crashes.

-----
**9️⃣ Zero-Copy Enforcement**

Ensure:

- FrameContext.image remains reference
- No full-frame duplication
- Memory remains stable over long run

No duplicate memory verification layers introduced.

-----
**🔟 Long-Run Stability Test**

Minimum validation:

- 60-minute continuous run
- No memory growth
- Stable FPS
- Heartbeat active
- Clean shutdown verified
- Restart verified without camera lock

**💡 Final "Lead" Implementation Guardrail: The Loop Timer**

To ensure your **Feb 14 Review** shows a perfectly stable 10 FPS, I have one final technical implementation tip for main.py.

- **The Refinement:** Use time.perf\_counter() rather than time.time() for your FPS Governor.
- **Why:** time.time() can be affected by system clock updates (NTP), which can cause jitter. perf\_counter() is a monotonic clock specifically designed for measuring duration, ensuring your loop timing remains rock-solid even if the Pi syncs its clock via cellular or LoRa.





**📘 PHASE K — Model Optimization & Raspberry Pi 5 Edge Deployment (TFLite INT8 Finalization)**

-----
**Objective**

Transition the system from development FP32 models to production-ready TFLite INT8 models on Raspberry Pi 5 by:

- Performing full INT8 post-training quantization
- Using a histogram-balanced representative dataset
- Enabling XNNPACK multi-core acceleration
- Using tflite-runtime lightweight package
- Implementing correct INT8 de-quantization logic
- Preserving full compatibility with upstream pipeline

This phase ensures seamless laptop-to-Pi deployment with stable 10 FPS performance.

-----
**Architectural Scope (Locked)**

Affected components:

- YoloDetector
- SecondaryClassifier

Unaffected components:

- MotionGater
- TemporalVerifier
- SensorFusionEngine
- DecisionEngine
- AlertManager
- LoRaTransmission
- Phase J orchestration logic

No upstream logic modifications allowed.

-----
**1️⃣ Quantization Strategy (Final)**

Use:

**Full INT8 Post-Training Quantization**

Requirements:

- Representative dataset provided
- Full integer input/output tensors
- No FP16
- No dynamic quantization

Expected outcome:

- 3–5× FPS improvement
- ~50–60% reduced CPU load
- Lower power consumption
- Stable thermals
-----
**2️⃣ Representative Dataset Requirements**

Calibration dataset must include:

- 100–500 images
- Balanced lighting (day, dusk, overcast)
- Early-stage smoke
- Thick smoke
- ≥20% negative samples (fog/dust/mist)

Purpose:

- Preserve weight sensitivity
- Prevent quantization bias toward bright scenes
- Maintain smoke vs fog discrimination

Used only during conversion phase.

-----
**3️⃣ TFLite Conversion Workflow**

**Step 1 — Export FP32 Model**

- Convert YOLO and MobileNetV3 to TensorFlow-compatible format
- Verify input/output shapes
-----
**Step 2 — TFLite Full INT8 Conversion**

Enable:

- Full integer quantization
- Representative dataset calibration
- INT8 input and INT8 output tensors
-----
**Step 3 — Validate Converted Model**

Verify:

- Model loads successfully
- Input/output tensor indices mapped correctly
- Metadata contains scale and zero-point
-----
**4️⃣ Runtime Library (Mandatory)**

Use:

tflite-runtime

Do NOT install full TensorFlow package.

Reasons:

- Reduces disk footprint dramatically
- Faster boot time
- Lower SD card wear
- Sufficient for inference-only workload
-----
**5️⃣ XNNPACK Multi-Core Acceleration (Mandatory)**

When initializing TFLite interpreter:

- Enable XNNPACK delegate
- Set num\_threads=4

Configured via:

config.yaml:

`  `tflite:

`    `num\_threads: 4

`    `use\_xnnpack: true

Purpose:

- Utilize all four Cortex-A76 cores
- Prevent single-core bottleneck
- Distribute computation evenly
- Maintain stable 10 FPS

Initialization must occur inside detector/classifier backend setup.


**6️⃣ INT8 Output De-Quantization (Critical)**

Full INT8 models output quantized integers.

Before passing outputs upstream, convert using:

F = S **X** (q−Z) f = S **X** (q - Z)f = S **X** (q−Z) 

Where:

- fff = real-valued float probability (0.0–1.0)
- qqq = quantized tensor output
- SSS = scale (from tensor metadata)
- ZZZ = zero-point (from tensor metadata)

Implementation must:

- Retrieve scale and zero-point from TFLite tensor metadata
- Apply transformation to all output confidence values
- Return normalized float outputs

Purpose:

- Maintain compatibility with:
  - SecondaryClassifier
  - SensorFusionEngine
  - DecisionEngine
- Prevent pipeline logic break

No upstream module should know INT8 is being used.

-----
**7️⃣ Backend Abstraction**

Add backend selector in config:

backend: "pytorch" | "tflite"

Detector and classifier must:

- Preserve same method signatures
- Preserve return structure
- Preserve bounding box coordinate format
- Preserve confidence float range

No logic change permitted beyond backend switch.

-----
**8️⃣ Accuracy Validation**

After conversion:

Compare:

- Bounding box IoU (FP32 vs INT8)
- Classification outputs
- Final risk decisions

Acceptable:

- Minor confidence shifts
- No catastrophic failure
- Temporal + classification layers absorb small drift
-----
**9️⃣ Performance Benchmark (Pi 5 Target)**

Measure:

- Stable 10 FPS under throttle
- CPU utilization distributed across cores
- RAM stable
- No jitter

Confirm:

- XNNPACK active
- Threads utilized
- No overheating
-----
**🔟 Power & Thermal Validation**

Confirm:

- Reduced CPU load vs FP32
- Stable operation inside enclosure
- No thermal throttling
- FPS governor remains effective
-----
**1️⃣1️⃣ Deployment Packaging**

Prepare Pi-specific environment:

- Remove PyTorch
- Remove training dependencies
- Keep base runtime only
- Lock versions
- Confirm ARM64 compatibility
-----
**1️⃣2️⃣ End-to-End Regression Test**

Run full pipeline using TFLite backend:

- Motion gating functional
- Temporal verification stable
- Secondary classification correct
- Sensor fusion intact
- Decision logic unchanged
- LoRa binary alerts working

System behavior must match FP32 logic.

**💡 Final "Senior Lead" Hardening Refinements**

**1. The XNNPACK Multi-threading Guardrail**

**The Problem:** In some Python tflite-runtime versions, the interpreter might default to 1 thread even if num\_threads=4 is set, unless the XNNPACK delegate is explicitly initialized first.

- **The Refinement:** In your backend implementation, verify thread utilization during the first 100 frames.
- **The Action:** If CPU load is concentrated on a single core, ensure the interpreter is initialized using the load\_delegate API for XNNPACK to force parallelization across the Pi 5's quad-core architecture.

**2. The "Representative" Diversity Rule**

**The Problem:** Quantization "noise" is most dangerous in low-contrast scenes (like thin smoke at dawn).

- **The Refinement:** Your 100–500 image calibration set **must** include "histogram-stretched" images that simulate low-light conditions.
- **Why:** This forces the INT8 tensors to preserve the dynamic range necessary to "see" the difference between a gray cloud and a thin smoke wisp in suboptimal lighting.

**3. Endianness Consistency (< vs >)**

While not strictly a model issue, as you move to the Pi 5 (ARM64), ensure you struct.pack calls for the **LoRa Binary Transmissions** (Phase I) remain consistent with the receiver.

- **The Action:** Stick to **Little Endian (<)** for the entire binary pipeline to match the Pi 5's native architecture, minimizing CPU overhead during packet packing.










|**Phase**|**Input Contract**|**Output Contract**|**Key Safeguard Applied**|
| :- | :- | :- | :- |
|**Phase B**|Raw Video|**FrameContext**|Timestamp & FrameID are "born" here .|
|**Phase C**|FrameContext|Motion Decision|Zero-copy proxy-scaling (saves 90% CPU) .|
|**Phase D**|FrameContext|**DetectionResult**|<p>**Timestamp copied** from Phase B (No drift) .</p><p>+1</p>|
|**Phase E**|DetectionResult|**VerifiedResult**|<p>**Anchor:** current\_time = detection.timestamp .</p><p>+1</p>|
|**Phase F**|VerifiedResult|**RefinedResult**|<p>**Geometric Mean** creates Final Vision Score .</p><p>+1</p>|
|**Phase G**|RefinedResult|**FinalRiskResult**|<p>**Anchor:** current\_time = refined.timestamp .</p><p>+1</p>|
|**Phase H**|FinalRiskResult|**DecisionResult**|<p>Hysteresis & 3s Sticky De-escalation .</p><p>+1</p>|
|**Phase I**|DecisionResult|**AlertPayload**|<p>Binary packing (<30 bytes) for LoRa range .</p><p>+1</p>|

