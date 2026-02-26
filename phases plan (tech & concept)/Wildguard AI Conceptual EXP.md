**Phase A**: (Phase A contains zero AI inference or sensor hardware execution)

It is the **Project Foundation & Contracts** layer. Its primary goal is to build a hardware-incorporable, memory-safe, and ARM64-compatible skeleton before any AI or sensor logic is added. Think of this as the "civil engineering" phase: we are laying the pipes and electrical wiring so that the building (the AI) does not collapse later under its own weight.

Here is the detailed breakdown of Phase A in the correct logical order:

**1. Modular Project Structure**

The foundation starts with a specific directory layout designed for **swappability**.

- **The Folders**: The code is split into core/ (internal logic), io/ (hardware/simulation inputs), and system/ (management).
- **Why** \_\_init\_\_.py **matters**: Every directory contains this file to ensure it is treated as a Python package, preventing circular imports and making the code modular.
- **Example**: If you decide to change your LoRa module from a serial-based one to an SPI-based one later, you only change the file in io/comms/, and the rest of the system never knows the difference.

**2. Dependency Strategy (Locked & Versioned)**

WildGuard AI enforces a strict "no-surprises" policy for libraries to ensure it runs identically on your laptop and a Raspberry Pi 5.

- **Python 3.11 only**: This specific version is chosen for stability on ARM64 architectures.
- **The Three Requirements Files**:
  - requirements-base.txt: Core tools like NumPy and Pydantic.
  - requirements-dev.txt: AI training tools like PyTorch (CPU-only) and Ultralytics.
  - requirements-inference.txt: The lightweight tflite-runtime for actual field deployment.
- **Example**: We lock numpy==1.26.4 because NumPy 2.0 could break existing AI model compatibility.

**3. Externalized Configuration (**config.yaml**)**

No thresholds or settings are allowed inside the Python code. Everything lives in a single YAML file.

- **Runtime Parameters**: Settings for the camera (FPS), motion (thresholds), and sensor fusion (weights) are loaded at startup.
- **Example**: If you find the camera is too sensitive to wind in the forest, you can change the motion.threshold from 0.02 to 0.05 in the YAML file without re-deploying or editing the code.

**4. Robust Logging System**

Standard logging is dangerous for off-grid hardware; it can fill up an SD card and crash the system. Phase A implements a **Rotating File Handler**.

- **Rotation Policy**: The system only keeps 3 backup logs, and each log is capped at 5MB. Once it hits the limit, it deletes the oldest one automatically.
- **Path Safety**: It uses **absolute paths** (e.g., /home/pi/logs) rather than relative paths, ensuring the logger works whether you start the app manually or as a background service.
- **Example**: If the Pi loses power and reboots, the logger automatically recreates the directory if it was missing, preventing a crash.

  **NOTE** - one critical safeguard from the plan is:

**os.makedirs(log\_dir, exist\_ok=True)** at startup

This prevents boot-time crash if:

- The logs folder was deleted
- SD card was wiped
- Fresh OS install

**5. Pydantic Contracts & Zero-Copy Policy**

This is the most technically critical part of Phase A. It defines how data moves between modules.

- **The "Zero-Copy" Rule**: In a normal program, passing an image between modules often creates a "copy" in RAM. On a Pi 5, this would waste CPU and memory. Phase A mandates that we only pass a **reference** (the memory address) to the original image.
- **The Contracts**:
  - FrameContext: Carries the frame ID, timestamp, and the image reference.
  - SensorData: Carries environmental stats like temperature and humidity.
  - AlertPayload: The final structure sent over the radio.
- **Example**: When the MotionGater checks a frame, it reads the memory address of the image. When YOLO runs later, it reads that *exact same address*. No new memory is allocated.

  **NOTE** - Phase A specifically enforces:

- ConfigDict(arbitrary\_types\_allowed=True)
- Use of model\_construct() when necessary

This is to prevent:

- Pydantic coercing NumPy arrays (Pydantic iterates through the array to "validate" it or makes a copy to ensure the data is immutable.)
- Hidden validation copies

  If someone builds FrameContext normally without this rule, zero-copy can silently fail.

**6. Abstract Base Interfaces**

Phase A defines the "blueprints" for hardware before the hardware is connected.

- **The Interfaces**: Classes like BaseCamera and BaseSensor are created but have no code in them yet.
- **Swappability**: This ensures that when you write the AI logic later, it only knows it's talking to a "Camera"—it does not care if it's a real CSI camera or a video file.

**7. Main Orchestrator Stub**

Finally, a skeleton main.py is created to tie everything together.

- **The Init Sequence**: It loads the config, starts the logging, initializes the "stubs" (placeholders), and starts a basic loop.
- **Status**: At this stage, it will log "Foundation Active" and exit, proving the plumbing works before we add the complexity of AI.

**8. ARM64 & Pi Safety Verification**

Before moving to Phase B, the foundation must be verified on the target hardware or a similar environment.

- **Validation**: We check that there are no CUDA/GPU errors (since the Pi does not use them) and that the FrameContext successfully passes images without making copies.








**Phase B: (Video Input Layer + Adaptive Mock-Clock**)

It represents the primary input boundary of the WildGuard AI system. Its objective is to implement a simulation-based camera module that accurately mimics the behavior and timing of real-world CSI (Camera Serial Interface) hardware while ensuring the system remains efficient and drift-free.

Here is the detailed breakdown of Phase B in the correct conceptual and execution order:

**1. Architectural Role and Class Definition**

Phase B establishes the VideoFileCamera class, which inherits from the BaseCamera interface defined in Phase A.

- **The read () Method**: This is the heart of the layer, responsible for producing a FrameContext for every frame in the video stream.
- **The "No-Go" Zone**: To maintain strict modularity, this phase is forbidden from performing motion gating, AI inference, or modifying any image data.
- **Example**: If the main loop asks the camera for a frame, Phase B handles the file reading and timing, but it has no idea that the "smoke" in the frame will later be detected by YOLO.

**2. Video Initialization & FPS Logic**

Before reading frames, the system must determine the speed at which it should operate. This involves a three-tier fallback logic to ensure stability.

- **Step 1: Validation**: The system loads the video via OpenCV (cv2.VideoCapture) and validates that the file is open and readable.
- **Step 2: FPS Priority**:
  - **Metadata**: First, it tries to read the FPS from the video file itself.
  - **Config**: If metadata is missing, it looks for a target\_fps in config.yaml.
  - **Hard Fallback**: If both fail, it defaults to **10 FPS**, the industry standard for remote monitoring that balances motion fluidity with low power draw.
- **Example**: You load a 60 FPS high-speed video. To simulate the Raspberry Pi 5’s realistic limits, you set the config to 10 FPS. Phase B will then pace the simulation at 10 FPS, preventing the laptop from running "too fast" and giving a false sense of performance.

**3. Zero-Copy FrameContext Creation**

Every frame read is packaged into a FrameContext object. To maintain the system's "Zero-Copy" requirement, a specific construction method is used.

- **The model\_construct() Rule**: The system uses Pydantic’s .model\_construct() method instead of standard initialization.
- **Why?** This bypasses all validation and coercion logic, which ensures that the NumPy array (the image) is passed by **reference** rather than being copied or converted into a list.
- **NOTE -** Standard Pydantic initialization may trigger validation that coerces NumPy arrays.

  If someone replaces .model\_construct() with normal construction, the zero-copy guarantee may silently break.

  This is a foundational architectural constraint and should be emphasized as non-optional.

- **Example**: If the original frame is at memory address 0x123, the FrameContext.image will point to 0x123. No new memory is allocated for the image during this phase.

**4. High-Precision Mock-Clock (Accumulated Wait Logic)**

This is the most critical logic for long-term stability. It ensures the simulation does not drift over time due to small millisecond errors.

- **Ideal Next Time**: Instead of just sleeping for a fixed interval, the system calculates exactly when the *next* frame *should* occur based on the start time: ideal\_next\_time = start\_time + (n \* frame\_interval).
- **Drift Prevention**: By calculating the sleep time as ideal\_next\_time - current\_time, the system automatically corrects for any minor delays in previous frames.
- **Example**: If a 10 FPS video (100ms interval) has a slight delay in frame 1 causing it to take 105ms, the system will only sleep for 95ms for frame 2 to get back on track.

**5. Performance Guardrail (Catch-Up Behavior)**

Real-world hardware doesn't "wait" if the processor is slow; it just drops frames or lags. Phase B mimics this behavior.

- **Negative Sleep Rule**: If the processing of a frame takes *longer* than the frame interval (e.g., AI takes 150ms but the interval is 100ms), the calculated sleep\_time becomes negative.
- **The Action**: In this case, the system does **not** sleep; it immediately proceeds to the next frame.
- **Why?** This prevents simulation "stalling" and ensures the system behaves exactly like it would on the Raspberry Pi 5 under heavy load.

**6. Deterministic Frame Identity**

Every frame is stamped with a unique, monotonic frame\_id and a high-precision timestamp recorded at the moment of acquisition. This identity is "locked" and used throughout the rest of the 11-phase pipeline to ensure temporal consistency in verification and logging.

**NOTE** - The timestamp must be captured immediately after cap.read() and must represent acquisition time, not mock-clock time, or post-processing time.

This matters because:

- TemporalVerifier depends on acquisition time
- Sensor staleness logic depends on it
- Duplicate suppression later depends on it

If someone timestamps after sleep or after processing, time-floor logic breaks.

**NOTE -**

- No skipped IDs
- No reset mid-stream
- No reuse after failure

This matters because:

- Temporal deque logic assumes monotonic sequence
- Debug trace relies on deterministic order
- Persistence logic depends on consistent progression

Even small ID resets can corrupt temporal analysis.

**7. Failure Handling & Verification**

Phase B includes built-in resilience for field deployment:

- **Graceful Exit**: If the end of the video is reached or a frame read fails mid-stream, the system raises a controlled exception and logs the event clearly rather than crashing silently.
- **Verification**: Before the phase is complete, it must pass a **Zero-Copy Check** (ensuring memory addresses have not changed) and a **Timing Check** (running 1,000+ frames to confirm no cumulative drift). 

  **NOTE –**

  1\. The Log of Total Drift

  The system calculates the difference between the Ideal Time (the bus schedule) and the Actual Time (reality). At the end of the 1,000 frames, it logs a "Total Timing Drift".

- **Acceptable Result:** A drift of a few milliseconds is normal and shows the Accumulated Wait Logic is working perfectly.
- **Failure Result:** If the drift is several seconds, it tells the engineer that the "Catch-Up Behavior" could not keep up with the workload but just display a log and we can proceed.

**NOTE** - No per-frame verbose logging. If someone logs every frame:

- SD card wear increases
- Performance degrades
- Off-grid deployment becomes unstable

  This is a deployment-critical constraint.


**Phase C: (Motion Gating**. This is a masterclass in edge efficiency)

by placing a lightweight "gatekeeper" before the heavy AI inference, we ensure the Raspberry Pi 5 preserves its thermal headroom and battery life for when a real fire actually starts.

**1. The Architectural Role: The "Security Guard"**

Before any AI (YOLO) runs, the **MotionGater** acts as a filter. Its job is to look at every frame and answer one question: *"Has anything significant moved?"* \* **If Yes:** It hands the frame to the YoloDetector.

- **If No:** It skips the expensive AI processing entirely, saving massive amounts of CPU power.

  **(NOTE - Pipeline Continuity Rule (Critical Temporal Safeguard)**\
  Skipping YOLO does not mean the pipeline stops. Even when MotionGater returns False, the system must still invoke TemporalVerifier.update() with an empty DetectionResult. This ensures decay logic, stale-buffer flushing, and time-floor enforcement continue to function correctly. Motion gating is a compute gate — not a pipeline gate.**)**

- **Example:** Imagine a security guard sitting in a room with 10 monitors. Instead of staring at every screen with a magnifying glass all day (AI inference), he naps until an alarm rings (Motion Gating).

**2. Proxy Resolution Strategy (The CPU "Shortcut")**

Processing a full HD (1920x1080) frame for motion is a waste of resources. Phase C uses a **Proxy Resolution**—typically 320x240.

**(NOTE** - **Scaling Integrity Rule (Aspect Ratio Preservation)**\
When resizing to proxy resolution, the scaling must preserve aspect ratio or use consistent proportional scaling. Arbitrary resizing can distort motion\_ratio calculations and brightness analysis, leading to false triggers. Motion detection relies on percentage-based pixel change, so geometric distortion must be avoided.**)**

- **The Concept:** We downscale the frame to about 4% of its original size.
- **Why it works:** You don't need HD resolution to see if a massive smoke plume is rising; a "blurry" low-res version is more than enough.
- **Example:** It’s like glancing at a thumbnail on your phone to see if a photo is blurry, rather than downloading the 50MB raw file. This reduces the pixels the CPU has to "math" by over 90%.

  **(NOTE -** **Zero-Mutation Rule (Critical Architectural Constraint)**\
  The MotionGater must never modify FrameContext.image. It must not overwrite, convert, resize in-place, or attach new fields to the FrameContext. The proxy frame is derived from the original image but never replaces or alters it. Downstream AI modules (YOLO) depend on receiving the untouched original frame. Any in-place modification would violate the Zero-Copy policy and corrupt detection integrity.**)**



**3. C++ Optimized Motion Math**

To keep the Raspberry Pi 5 running cool, we avoid heavy Python-based calculations. We use **OpenCV C++ optimized operations** (absdiff and countNonZero).

- **The Process:**
  - Take the current proxy frame.
  - Compare it to the *previous* proxy frame using absdiff (find the difference).
  - Create a "mask" (a black and white image where white is what moved).
  - Count the white pixels (countNonZero).
- **Example:** Instead of checking every pixel one by one with a "for-loop" in Python (which is slow), we use these functions that act like a specialized industrial machine, doing the work in a single "burst".

**4. Global Illumination Filter (The "Cloud Guard")**

In a forest, a cloud passing overhead can change the brightness of the *entire* image. Standard motion sensors would freak out and think the whole forest moved.

- **The Logic:** If the motion\_ratio is high (e.g., 80% of the screen changed), but the *average brightness* of the whole frame shifted at the same time, the system realizes it’s just a lighting change.
- **The Action:** It returns False (no motion) and prevents the AI from waking up for a false alarm.

  **(NOTE -** **Configuration Rule (Externalized Thresholds)**\
  All motion thresholds (motion\_ratio limits, brightness change thresholds, illumination filters) must be loaded from config.yaml and must not be hardcoded. This preserves deployment flexibility across different forest environments and enforces the Phase A externalized configuration policy.**)**

- **Example:** If you’re in a room and someone turns the lights off, you don't think every piece of furniture just moved; you know the light changed. This filter gives that same "common sense" to the AI.

**5. Adaptive Background Update (Ghost Prevention)**

This is critical for long-term stability. The previous\_proxy\_frame is updated **every single frame**, regardless of whether motion was detected or not.

- **The Purpose:** If a car drives into the forest and parks, it shouldn't cause a "motion alert" forever. By updating every frame, the parked car quickly becomes part of the new "normal" background.
- **Example:** If you move a chair in your room, it looks "new" for a second, but after a moment, your brain accepts the chair’s new spot as the standard background. This prevents "ghost" motion artifacts from triggering the AI hours later.

**6. Constant Memory State Management**

Phase C is designed to never run out of memory. It only stores a tiny amount of data:

- The **single previous proxy frame** (very small).
- A few **counters** for stats (how many frames passed/skipped).
- **Example:** The system doesn't keep a 10-minute video in its head. It has the "short-term memory" of exactly one low-resolution frame ago. This guarantees the Pi 5 can run for months without its RAM filling up.

**7. Zero-Copy Check (Technical Integrity)**

During the verification step, we ensure the **original HD image** in the FrameContext was never touched or copied.

- **The Rule:** The MotionGater only "looks" at the original frame to create its tiny proxy, then it looks away. It never makes a duplicate of the big image.
- **Example:** It’s like looking at a map on a wall to draw a small sketch in your notebook. You didn't take the map off the wall or xerox it; you just took the information you needed and moved on.


**💡 Senior Lead Optimization Tip: The C++ Advantage**

When we implement the code, remember to strictly avoid NumPy subtraction for motion. cv2.absdiff is a direct pipeline to the CPU's hardware-accelerated math instructions. On an ARM64 processor like the Pi 5, this is the difference between a system that runs at 10% CPU and one that hits 50% for no reason.


**Phase D: (Primary Detection (YOLO Integration))**

It is the stage where the system transitions from simply noticing movement to identifying exactly what is moving. It integrates the YOLO (You Only Look Once) model into the pipeline to detect smoke and fire while strictly adhering to the performance limits of the Raspberry Pi 5 .

Here is the detailed breakdown of Phase D in the correct operational order:

**1. Objective and Architectural Position**

The goal of this phase is to establish a reliable vision detection layer that is "fail-safe." It sits between the **MotionGater** (Phase C) and the **TemporalVerifier** (Phase E).

- **The Rule**: It only runs if the MotionGater triggers it .

  **(NOTE** - **Compute Gate Clarification (Architectural Guardrail)**\
  Motion gating controls whether YOLO inference runs, but it does not halt pipeline execution. If MotionGater returns False, Phase D must still return an empty DetectionResult. The downstream pipeline (especially Phase E) must continue executing for temporal decay and stale buffer management.**)**

- **The Output**: It produces a structured DetectionResult containing coordinates and confidence levels .

  **(NOTE** - **Pipeline Continuity Rule (Mandatory Contract)**\
  Phase D must always return a valid DetectionResult object — even when:

• motion = False

• the model is inactive (is\_active = False)

• no detections are found

Returning None is not allowed. An empty DetectionResult preserves pipeline continuity and ensures Phase E (TemporalVerifier) executes on every frame without freezing decay logic.**)**

- **Example**: If the MotionGater sees a pixel change in the trees, Phase D wakes up the YOLO model to check if those changing pixels look like smoke.

**2. Execution Mode (CPU-Only Development)**

Because the Raspberry Pi 5 does not have a dedicated NVIDIA GPU, Phase D is locked to **CPU-only execution** using PyTorch (FP32) .

- **Constraint**: No CUDA or TensorRT code is allowed, ensuring the code written on your laptop will run identically on the Pi .
- **Example**: Even if your development laptop has a powerful GPU, we force the code to use the CPU so we can accurately measure how long the detection takes.

**3. Deployment-Safe Model Loading**

To prevent the system from crashing if a file is moved or renamed, Phase D uses specific loading rules:

- **Path Resolution**: The model path must be an **absolute path** loaded from config.yaml .
- **Exception-Safe Loading**: The loading process is wrapped in a try-except block.
- **The "Is\_Active" Flag**: If the model fails to load (e.g., the file is missing), the system sets self.is\_active = False . The rest of the pipeline (sensors, logging) stays alive, and the detector simply returns an empty result instead of crashing the whole node .

**4. Input Contract & Zero-Copy Enforcement**

Phase D receives the FrameContext and must follow the strict memory rules established in Phase A .

- **No Duplication**: The detector must never call .copy() on the full-resolution image .

  **(Note - Immutable FrameContext Rule (Boundary Protection)**\
  Phase D must never modify FrameContext.image, frame\_id, or timestamp. Any required color conversion or preprocessing must operate on a derived view or temporary tensor. In-place mutation of the original frame violates the Zero-Copy policy and corrupts downstream integrity.**)**

- **Slice Only**: If it needs to look at a specific part of the image, it must use a NumPy "view" or "slice".
- **Example**: If the camera provides a 1080p image, YOLO "looks" at it directly in memory without making a second 1080p copy, saving valuable RAM on the Pi 5.

**5. ROI-Based Inference & Coordinate Remapping**

To save speed, the system can run inference on just a **Region of Interest (ROI)**.

- **The Problem**: If you detect smoke in a small 300x300 crop, the "local" coordinates (e.g., x=10) won't match the "global" 1080p frame.
- **The Solution (Remapping)**: Phase D automatically adds the crop offsets back to the detection.
  - **Formula**: global\_x = local\_x + offset\_x .

**(NOTE** - **Global Coordinate Contract (Mandatory Output Rule)**\
The DetectionResult must contain only global frame coordinates. Local ROI coordinates must never propagate downstream. Temporal matching (Phase E) and IoU tracking rely exclusively on globally consistent spatial references.**)**

- **Example**: If the AI finds smoke at position 10 inside a crop that starts at pixel 500, it reports the smoke's true location as pixel 510 in the full image.

**6. Model Warm-Up**

Modern AI libraries are slow on the very first detection because they have to "initialize" the CPU math kernels.

- **The Action**: During startup, the system runs one "dummy" detection using an empty black image .
- **The Benefit**: This prevents the first real frame from "freezing" for half a second, which would cause the system clock to drift .

**7. NMS and Wildfire Class Filtering**

To keep the data clean, Phase D applies two filters after detection:

- **Non-Maximum Suppression (NMS)**: If YOLO sees five overlapping boxes for the same smoke plume, NMS consolidates them into one single, accurate box .
- **Class Filtering**: The system is strictly limited to detecting **"smoke"** and **"fire"** . Any other objects (like cars or birds) are immediately discarded so they don't waste energy in later phases .

  **(NOTE** - **Confidence Normalization Rule (Scale Integrity)**\
  All confidence values stored in DetectionResult must be floating-point values normalized between 0 and 1. Raw logits or percentage integers (e.g., 85 instead of 0.85) are not permitted. Downstream phases (geometric mean in Phase F and risk fusion in Phase G) assume a normalized confidence domain.**)**

**8. Timestamp Source Consistency (The "Master Clock" Rule)**

This is a critical rule for temporal integrity. The DetectionResult must copy its timestamp directly from the FrameContext .

- **Why?** If YOLO takes 300ms to think, and you generate a *new* timestamp *after* it's done, the data will look like it's 300ms newer than it actually is .
- **The Result**: By using the original acquisition time, the **TemporalVerifier** in Phase E can calculate exactly how long the fire has been burning in the real world, regardless of how slow the computer is .

**9. Performance & Stability Verification**

Before Phase D is considered "done," it must pass several tests:

- **NMS Check**: Overlapping boxes must be consolidated .
- **ROI Remap Check**: Boxes must appear in the correct global location .
- **15-Minute Stress Test**: The system must run for 15 minutes without "leaking" tensors or increasing RAM usage . (It is a **verification step**, not a runtime feature of the deployed node.

  It belongs to:

  - Development / Testing validation checklist and NOT production execution flow
- **Motion Integration**: It must be proven that YOLO only wakes up when the MotionGater gives the signal.

**Phase E**: (**Temporal Verification**, is the "Confirmation Layer")

It of the system. While YOLO (Phase D) sees a single moment in time, the Temporal Verifier looks at the *history* of those moments to prove that what we are seeing is a real, persistent fire and not just a passing glitch or a bird.

Here is the detailed breakdown of Phase E in the correct logical order:

**1. The Architectural Role: The "Filter of Time"**

The Temporal Verifier sits between the AI detector and the Sensor Fusion engine . Its job is to take raw, messy bounding boxes from every frame and turn them into "Time-Validated Events".

- **The Rule**: It does not look at images; it only looks at the math (coordinates and timestamps).

  **(NOTE** - **Input Contract Rule (Mandatory Behavior)**\
  The TemporalVerifier must accept a DetectionResult object — including empty results. Even when YOLO was skipped or no objects were detected, an empty DetectionResult must still be passed into update(). This ensures stale flush logic, decay timers, and time progression continue operating correctly during motion-gating gaps.**)**

- **Example**: If YOLO sees "smoke" for exactly one frame (0.1 seconds), Phase E will block it. If YOLO sees smoke for 20 frames in a row, Phase E confirms it as a verified event.

**2. Constant Memory via Deques**

To prevent the Raspberry Pi 5 from running out of RAM, we use a collections.deque with a fixed maxlen .

- **The Concept**: As new detections come in, the oldest ones are automatically pushed out the other side.
- **Why it matters**: This ensures the system only "remembers" the last few seconds of history, keeping memory usage perfectly flat.

  **(NOTE** - **No Image Storage Rule (Memory Safety Guarantee)**\
  The deque must store metadata only: frame\_id, timestamp, bounding boxes, confidence, and class\_label. It must never store image data or NumPy arrays. Storing image references would violate constant-memory guarantees and compromise long-term stability on the Raspberry Pi 5.**)**

- **Example**: If your "window" is 30 frames, and Frame #31 arrives, Frame #1 is instantly forgotten.

**3. The Continuous update() Rule**

This is the most critical operational rule: **update() must be called every single frame**, even if the camera is idle or YOLO was skipped .

- **The Reason**: Time doesn't stop just because there's no motion. The system needs to know that time is passing so it can "expire" old detections .
- **Example**: If smoke disappears, the system needs to keep checking its clock to realize, "Okay, it's been 5 seconds and I haven't seen smoke—I should reset the alert now" .

**4. The Master Clock Anchor**

To prevent drift caused by CPU lag, the "current time" used for all math is taken **only** from the incoming DetectionResult.timestamp .

- **The Logic**: It ignores the system clock (time.time()) and uses the "Master Clock" born at the moment the frame was captured .
- **Example**: Even if the CPU freezes for 1 second, when it wakes up and processes the next frame, the Temporal Verifier sees the timestamp from 1 second ago and realizes exactly how much real-world time has passed .

**5. Stale Buffer Flush**

Before checking for a fire, the system performs a "House Cleaning" . It looks at the oldest detection in the buffer; if it's older than our time window (e.g., 3.0 seconds), it pops it out .

- **Example**: This ensures that a cloud seen 10 minutes ago isn't accidentally mixed with a smoke plume seen 1 second ago .

**6. Spatial Matching (Tracking the Plume)**

Smoke moves and grows. Phase E uses **Intersection over Union (IoU)** and **Center-Distance** to track a plume as it drifts .

- **The Rule**: If a new box overlaps an old one by 30%, or if their centers are very close, the system considers them the "same" object .
- **Example**: As smoke rises and expands, its bounding box gets bigger. Spatial matching "links" these growing boxes together into a single continuous event.

  **(NOTE** - The VerifiedResult must contain only global frame coordinates. Local intermediate spatial values used during matching must never propagate downstream. Subsequent phases rely exclusively on globally consistent bounding box references.**)**

**7. The Time-Floor (The Final Test)**

A detection is only "Verified" if it passes three tests:

1. **Count**: It must appear in enough frames .
1. **Window**: Those frames must be recent .
1. **Persistence (The Floor)**: It must have existed for a minimum real-world time (e.g., 2.0 seconds) .
- **Example**: A camera flash or a bird flying by might look like smoke for 0.2 seconds. YOLO detects it, but Phase E sees it didn't last for 2.0 seconds and rejects it.

  **(NOTE** - **Deterministic Confidence Aggregation Rule**\
  When a detection passes verification, its confidence must be aggregated deterministically across persistent frames. This is done either by:

  • Taking the mean confidence across matched frames\
  OR

  • Using the most recent stable confidence value

  No probabilistic weighting or dynamic scaling is allowed. Downstream phases assume a stable, normalized confidence value.**)**

**8. Decay Logic (The "Sticky" Alert)**

Forest fires flicker. Sometimes smoke is briefly hidden by a tree or a gust of wind.

- **The Logic**: Once a fire is verified, the system stays in a "Verified" state for a short **Decay Window** (even if YOLO misses a few frames) .
- **Example**: If YOLO loses the smoke for 0.5 seconds because of a tree branch, the alert doesn't "flicker" off. It stays active until the smoke is gone for a long, sustained period .


**💡 Senior Lead Optimization: The Early Exit**

To save CPU power on the Pi 5, if the incoming detection is empty and our buffer is already empty, the system exits the function immediately . Why do complex math on nothing? This keeps the "idle" CPU usage near zero.

**(note**  - **Correct Execution Order (Critical Ordering Rule)**\
The Early Exit condition must occur only after:

1. Anchoring current\_time from DetectionResult.timestamp
1. Running the Stale Buffer Flush
1. Updating decay timers

Only then, if:

• DetectionResult is empty\
• Buffer is empty\
• No active verified state is in decay

may the function return early.\
This ordering ensures decay logic and stale cleanup never freeze.**)**


**Phase F** (**Secondary Classification)**

It is the "Semantic Refinement" layer of the WildGuard AI system. While the Temporal Verifier (Phase E) confirms that an object is persistent in time, Phase F uses a specialized AI model to confirm if that object "looks" like real smoke or something else entirely (like fog or dust) .

Here is the detailed breakdown of Phase F in the correct logical and execution order:

**1. Architectural Position and Role**

Phase F sits between the Temporal Verifier (Phase E) and Sensor Fusion (Phase G) .

**(NOTE** - **Input Boundary Rule (Strict Contract)**\
Phase F accepts only VerifiedResult from Phase E. It must never process raw DetectionResult from YOLO. It does not re-run spatial matching, temporal validation, or store history. It strictly refines detections that have already passed temporal verification.**)**

- **The "Double-Check":** It acts as a second opinion. Even if YOLO and the Temporal Verifier are 90% sure, this phase provides a specialized "texture" check .
- **Stateless Processing:** It does not store images or history; it only processes the specific detections it is handed for the current frame.
- **Example:** If YOLO detects a white, blurry shape and the Temporal Verifier confirms it's been there for 3 seconds, Phase F looks closer to determine if it is "Wispy Smoke" or "Dense Morning Fog" .

**2. Core Principles: Efficiency & Zero-Copy**

To remain compatible with the Raspberry Pi 5, Phase F follows strict resource rules:

- **CPU-Only:** Like Phase D, this avoids all GPU/CUDA dependencies .
- **ROI-Only:** It never looks at the full image again; it only processes small "Regions of Interest" (ROIs) where smoke was already found .
- **Zero-Copy Slicing:** It uses NumPy slicing to "look" at the specific pixels in the original frame without making a new copy of the full image .

**3. Contextual Padding (The "Bigger Picture" Rule)**

When YOLO finds smoke, its bounding box might be too tight, clipping the edges of the plume .

- **The Logic:** Phase F adds 10–20% extra space (padding) around the detected box before cutting it out .
- **The Purpose:** This gives the model "context," allowing it to see the contrast between the smoke and the trees behind it .

  **(NOTE** - **Spatial Integrity Rule (Geometry Preservation)**\
  Padding and resizing are used only for classification input. The global bounding box coordinates from VerifiedResult must remain unchanged in the output. No coordinate recomputation, scaling adjustment, or local coordinate propagation is permitted.**)**

- **Example:** If YOLO detects smoke in a 100x100 box, Phase F might actually cut out a 120x120 box to make sure the edges of the smoke are included.

**4. Texture-Preserving Resizing**

Smoke is identified by its unique, wispy texture. Standard resizing can blur these details .

- **The Rule:** Phase F uses specific mathematical interpolation methods :
  - **Downscaling:** Uses cv2.INTER\_AREA.
  - **Upscaling:** Uses cv2.INTER\_CUBIC.
- **Example:** Think of it like using a high-quality scanner versus a cheap photocopier. These settings ensure the fine "texture" of the smoke is preserved for the AI to analyze .

**5. Adaptive Small-Batch Classification**

If there are three different smoke plumes in one frame, processing them one by one is slow .

- **The Logic:** Phase F stacks all detected ROIs into a single "batch" and sends them to the model in one go
- **The Benefit:** This is significantly faster for the CPU than calling the model multiple times .

  **(NOTE -** Batch size must remain small and bounded (typically ≤ 2-6 ROIs per frame). There must be no dynamic or unbounded batch growth. This protects CPU memory stability on Raspberry Pi 5 and preserves constant-memory guarantees.**)**

**6. The MobileNetV3 Classifier**

Phase F uses the **MobileNetV3** model, which is designed specifically for fast performance on mobile and edge devices.

- **Goal:** Differentiate between wildfire smoke and "look-alikes" like dust, fog, or low-hanging clouds .
- **Fail-Safe:** If the model fails to load or crashes, it uses an is\_active flag to "pass through" the detections rather than stopping the system .

  **(NOTE -** **Rejection Rule (Critical Output Contract)**\
  If all classified ROIs are rejected as non-wildfire (fog, dust, cloud, etc.), Phase F must return an empty RefinedResult. It must not pass through previously verified detections if the classifier explicitly rejects them. Phase G must be prepared to receive empty results.**)**

  **(NOTE - Failure Handling Rule (System Survival Guarantee)**\
  If the classifier fails to load or encounters runtime errors:

• Log a CRITICAL error\
• Set is\_active = False\
• Pass through the incoming VerifiedResult unchanged\
• Continue pipeline execution

Phase F is refinement-only. It must never bring down the node.**)**

**7. Confidence Re-Normalization (Geometric Mean)**

This is the most critical logic step in Phase F . Instead of just picking one score, it combines the YOLO score and the MobileNet score .

- ![](Aspose.Words.92e4db3f-2f15-409c-b104-2fb9a8432310.001.png)**The Formula:** 
- **Why?** This prevents one model from causing a false alarm.
- **Example:** If YOLO is 90% sure it's smoke, but MobileNet is only 20% sure (thinking it's actually fog), the Geometric Mean will "tank" the final score, preventing a false alert.

**8. RefinedResult Structure**

The output of this phase is a RefinedResult .

- **Contents:** It carries forward the original frame\_id, timestamp, and global coordinates, but it updates the confidence score and class\_label based on the secondary check .

  **(NOTE -** Phase F must not modify the VerifiedResult object. Instead, it must construct a new RefinedResult, copy required fields, and update only the refined confidence and class label. This preserves pipeline immutability guarantees.**)**

- **Integrity:** It ensures that only detections confirmed by *both* AI models are passed to the Sensor Fusion engine.

**Phase G**: (**Sensor Fusion**, is the "Intelligence Hub" of the WildGuard AI system) 

While earlier phases focused on "seeing" smoke, this phase adds the ability to "feel" and "smell" the environment. It combines AI vision results with live sensor data to produce a single, scientifically-backed wildfire risk score.

Here is the detailed breakdown of Phase G in its correct operational order:

**1. Objective and Architectural Position**

The goal is to create a **FinalRiskResult** by blending what the AI sees with what the sensors measure. Phase G sits between the **Secondary Classifier** (Phase F) and the **Decision Engine** (Phase H).

- **The Logic:** If the AI sees smoke and the air is also extremely hot and dry, the risk is much higher than if the AI sees a "suspicious cloud" on a cold, humid day.
- **Example:** Think of a doctor. They use their eyes to look at a patient (Vision), but they also take the patient's temperature (Sensor). They combine both to give a final diagnosis.

**2. Core Design Principles (The Fusion Math)**

The system uses a **Deterministic Weighted Fusion** formula to calculate the final score:

- **The Formula:** FinalScore = (W\_vision × Vision\_Conf) + (W\_env × Sensor\_Risk).

  **(NOTE -** **Weight Integrity Rule (Fusion Constraint)**\
  The fusion weights must satisfy:

  **W\_vision + W\_env = 1.**

  This guarantees that FinalScore remains mathematically bounded within [0,1], prevents accidental overweighting, and preserves deterministic scaling across all environmental conditions.**)**

- **Vision Confidence:** This comes directly from the "RefinedResult" produced in Phase F. It is treated as a final, normalized score (0 to 1).
- **Constant Memory:** To keep the Raspberry Pi 5 stable, the engine does not store long history arrays; it only remembers the very last gas reading for comparison.

**3. The "SensorData" Contract**

This phase accepts a structured package of environmental information:

- **Fields:** Temperature, Humidity, Gas (VOCs), and Wind (if available), along with a last\_update timestamp.
- **Example:** A sensor reading might look like: Temp: 32°C, Humidity: 25%, Gas: 450kΩ, Updated: 1 second ago.

**4. Sensor Staleness Guardrail & Timestamp Anchor**

Because hardware sensors can fail or lag, Phase G implements a strict "freshness" check.

- **The 5-Second Rule:** If the sensor data is older than 5 seconds, it is considered "stale" and its influence is set to zero (W\_env = 0). The system then relies 100% on the Vision score.
- **🔁 The Timestamp Anchor Rule:** To prevent the system from getting "confused" by CPU lag, the "current time" used for this check is **always** taken from the frame's acquisition timestamp, not the computer's clock.
- **Example:** If the AI is processing a frame captured 10 seconds ago (perhaps due to a heavy workload), it compares the sensor data to *that* moment in time to stay perfectly synchronized.

**5. The 30-30-30 Calibration Rule**

This is the scientific foundation of the engine. Forestry experts use the "30-30-30" rule to identify extreme wildfire danger.

- **The Rule:** Danger is extreme if **Temperature > 30°C**, **Humidity < 30%**, and **Wind > 30 km/h**.
- **System Calibration:** The system is calibrated so that if these three conditions are met, the Sensor\_Risk automatically reaches at least **0.8 (ELEVATED)**, even before smoke is seen.

**6. Environmental Normalization (Scaling Data)**

Raw numbers like "25% humidity" or "35°C" must be converted into a shared 0.0 to 1.0 "Risk Scale".

**(NOTE** - Sensor Weight Normalization Rule (Internal Consistency Constraint)\
When computing Sensor\_Risk, the internal sensor weights (temperature, humidity, wind, gas) must sum to 1.0. This ensures Sensor\_Risk remains bounded within [0,1] before it enters the final weighted fusion stage.**)**

- **Temperature:** Higher temp = Higher risk (Linear).
- **Humidity:** Lower humidity = Higher risk (Inverse Linear).
- **Gas (Logarithmic):** Chemical changes are normalized using a logarithm to amplify tiny, early chemical signatures while preventing huge spikes from "breaking" the scale.

**7. VOC ΔGas (The "Chemical Spike" Logic)**

Absolute gas levels are unreliable because they drift as the weather changes. 

**(NOTE -** Constant Memory Rule (ΔGas State Constraint)\
The ΔGas logic must store only two state variables:

• previous\_gas\_value\
• previous\_timestamp

No historical arrays, smoothing buffers, or rolling windows are permitted. Memory must remain O(1) to preserve long-term stability on Raspberry Pi 5.**)**

Instead, Phase G looks for **sudden changes** ΔGas).

- **The Rule:** If gas resistance drops by **20% or more** within **10 seconds**, it signifies a "Fresh Smoke Arrival".

  **(NOTE -** **ΔGas Validation Constraint (Dual Condition Requirement)**\
  The override to Sensor\_Risk = 1.0 must occur only when BOTH conditions are satisfied:

• delta\_ratio ≥ 20%\
• delta\_time ≤ 10 seconds

Ignoring the time constraint could cause slow baseline drift or environmental shifts to falsely trigger maximum risk.**)**

- **The Override:** When this spike is detected, the Sensor\_Risk is immediately forced to **1.0 (MAX)**. This forces the system to pay attention even if the smoke isn't clearly visible yet.
- **Example:** It’s like a person smelling smoke in their sleep. They don't need to see the fire yet; the sudden change in the air is enough to wake them up.

**8. Fallback & Final Output**

Phase G is designed to be resilient. If the sensor hardware is unplugged or fails (SensorData is None), the system doesn't crash; it logs a warning and uses only the Vision score.

The final output is the **FinalRiskResult**, which includes:

**(NOTE** - **Clamping Rule (Numerical Stability Safeguard)**\
After fusion, FinalScore must be explicitly clamped to the range [0,1]. This protects against floating-point rounding errors, misconfigured weights, or override edge cases (such as ΔGas spikes) that could otherwise push the score slightly outside the valid domain.**)**

- The original frame identity and bounding boxes.
- The **Final\_Score** (the fusion of eyes and sensors).
- Individual breakdowns of **Vision\_Conf** and **Sensor\_Risk** for transparency.**)**

**9. Logging and Verification**

Phase G logs critical events like the **30-30-30 verification** at startup, **ΔGas spikes**, and **sensor stale/fallback events**. To protect the SD card, it never logs raw, per-frame sensor streams. Verification includes stress-testing the ΔGas logic and ensuring the 30-30-30 thresholds produce the correct risk levels.


**Phase H**: (**Decision Engine (Deployment-Grade Risk Classification & Alert Control)**

It is the "Brain" of the system. While earlier phases calculate risk scores, this phase determines exactly what action to take based on those scores. It ensures that the system is stable, avoids "chattering" (flipping between states too fast), and reacts instantly to critical chemical spikes.

**1. Objective and Architectural Position**

The Decision Engine sits at the end of the data processing chain, just before the communication layer (LoRa).

- **The Job**: It takes the FinalRiskResult from the Sensor Fusion Engine and converts it into a stable "Operational State".

  **(NOTE** - **Input Contract Rule (Structured Input Requirement)**\
  The Decision Engine accepts the full FinalRiskResult object — not just a numeric risk score. This includes frame\_id, timestamp, final\_score, vision\_conf, and sensor\_risk. These fields must propagate unchanged into the final DecisionResult.**)**

- **The Constraint**: It is strictly deterministic. It does not use "guessing" or complex AI for this final step; it uses clear, hardcoded thresholds to ensure 100% predictability in the field.
- **Example**: If the Fusion Engine says the risk is 0.75, the Decision Engine decides, "This is Elevated—I need to prepare an alert but not sound the full alarm yet."

**2. Core Design Principles**

To survive on a Raspberry Pi 5 for months, the engine follows three strict rules:

- **Deterministic Thresholds**: All limits (Low, Elevated, Critical) are loaded from the config.yaml file.
- **Constant Memory**: It only stores the "current state" and a few small counters. It never stores a history of previous frames, which keeps memory usage flat.

  **(Note** - **Bounded State Rule (Constant Memory Guarantee)**\
  The Decision Engine may store only:

• previous\_state\
• elevated\_counter\
• deescalation\_counter

All counters must be small bounded integers. No arrays, timestamps, sliding windows, or historical storage are permitted.**)**

- **O(1) Speed**: It performs a single pass of "if/else" checks every frame, so it takes almost zero CPU time.

**3. Severity State Definitions**

The system identifies four clear levels of danger:

1. **SAFE**: No threat detected.
1. **LOW\_RISK** : Potential activity, but not confirmed.
1. **ELEVATED**: High suspicion of fire; system is "on edge."
1. **CRITICAL**: Fire confirmed; immediate alert required.

**4. Hysteresis Buffer Zone (Dead-Band Logic)**

In the real world, a risk score might hover right at a threshold (e.g., 0.79, 0.81, 0.79). Without Hysteresis, the system would flip between "Elevated" and "Critical" every second, causing "Alert Chatter".

- **Escalation is Immediate**: If you cross a line going UP, the system reacts instantly.
- **De-escalation is Buffered**: To go back DOWN, the score must drop *well below* the threshold by a specific "margin" (e.g., 0.05).
- **Example**: If the Critical threshold is **0.80**, the system enters CRITICAL at 0.80. But it will not go back down to ELEVATED until the score drops below **0.75**.

**(NOTE - Full Downward Hysteresis Rule**\
The hysteresis margin must apply to all downward transitions:

• LOW\_RISK → SAFE\
• ELEVATED → LOW\_RISK\
• CRITICAL → ELEVATED

Each downward transition must use (threshold - hysteresis\_margin) to prevent state oscillation**.)**

**5. Persistence-Based De-escalation (Sticky Alert Logic)**

Wildfire smoke is often hidden briefly by trees or wind. This logic ensures that if the fire is still there, the alert doesn't turn off just because the AI lost sight of it for a split second.

- **The Rule**: To drop from CRITICAL to ELEVATED, the score must stay below the threshold for a set number of **consecutive frames** (e.g., 30 frames or 3 seconds).
- **Example**: If a bird flies in front of the camera and the risk score drops to zero for 1 second, the system stays in CRITICAL because the 3-second "cooldown" hasn't finished yet.

**6. Elevated Consecutive Trigger Logic**

Before sending an alert in the ELEVATED state, the system makes sure it isn't just a "glitch".

- **The Counter**: It maintains an elevated\_counter.
- **The Trigger**: The alert is only triggered if the system stays in the ELEVATED state for a sustained period.

  **(NOTE** - **State vs Alert Separation Rule**\
  The transition into the ELEVATED state occurs immediately when thresholds are crossed. The elevated\_counter gates only the alert\_trigger, not the severity state itself. State transitions must remain strictly threshold-driven and deterministic.**)**

- **Example**: A single frame of sunlight reflecting off a window might look like a fire and hit "Elevated" for 0.1 seconds. The system sees this is only 1 frame, not the required 10, and keeps the radio quiet.

**7. Force-Alert Override (ΔGas Priority)**

This is the "Emergency Button." Chemical sensors can "smell" smoke arriving at the device even if the camera is blocked.

- **The Logic**: If Phase G detects a sudden **ΔGas spike** (fresh smoke arrival), it sends a signal to Phase H.

  **(NOTE** - **Strict Override Condition (Safety Constraint)**\
  The override must occur only if:\
  **Sensor\_Risk == 1.0** AND **the value is explicitly flagged as originating from a ΔGas spike**.

  High environmental risk (e.g., 30-30-30 conditions) alone must not trigger automatic CRITICAL escalation.**)**

- **The Action**: The Decision Engine immediately forces the state to **CRITICAL** and triggers an alert, bypassing all counters and de-escalation delays.
- **Example**: At midnight, the camera sees nothing. Suddenly, smoke hits the sensor. The system instantly wakes up, goes to CRITICAL, and sends the alert.

**8. Decision Output Structure**

The output is a DecisionResult package:

**(NOTE - Immutability Rule (Pipeline Integrity)**\
The Decision Engine must not modify the incoming FinalRiskResult. It must construct a new DecisionResult object. Upstream results remain immutable to preserve deterministic pipeline behavior.)

- **frame\_id & timestamp**: Preserved from the original acquisition.
- **severity\_level**: One of the four enumerated states.
- **alert\_trigger**: A boolean (True/False) telling the next phase whether to actually send a radio message.

**9. Safe Fallback & Verification**

If sensors fail, the engine defaults to using only the Vision score so it can still detect fire. Verification involves "Stress Tests" to ensure that hovering near a threshold doesn't cause state flicker and that the ΔGas override reacts in less than one frame. Memory and CPU usage are also confirmed to be stable over a 60-minute run.


**Phase I**: (**Alert Packaging & Communication (Binary LoRa Transmission Layer))**

It is the "Messenger" of the WildGuard AI system. Its job is to take the final decision from Phase H, shrink it into a tiny "secret code," and send it over long-distance radio waves (LoRa) to the forest rangers.

**1. Architectural Position: The "Radio Dispatcher"**

Phase I sits at the very end of the pipeline . It acts like a dispatcher who only picks up the radio when there is a real emergency to report.

- **The Job**: It builds the final alert package, turns it into binary (zeros and ones), and handles the radio hardware .

  **(NOTE** - I**nput Contract Rule (Structured Decision Input)**\
  Phase I accepts the full DecisionResult object — not just a severity label. This includes frame\_id, timestamp, final\_score, vision\_conf, sensor\_risk, and alert\_trigger. These fields must propagate into the AlertPayload without alteration.**)**

- **Example**: After all the AI and sensors have agreed there is a fire, Phase I is the one that actually "presses the button" to send the message.

**2. Core Design Principles: Event-Driven & Lean**

To save battery and keep the radio waves clear, this phase follows strict rules:

- **Event-Driven Transmission**: The system **never** streams video or data constantly. It only talks if there is a state change (e.g., SAFE to CRITICAL) or if a fire has been burning for a long time and needs a "reminder" alert .
- **Constant Memory**: It only remembers the very last alert it sent so it doesn't repeat itself. It never stores a long history of alerts in RAM.

  **(NOTE** - Phase I may store only:

• last\_sent\_state\
• last\_sent\_timestamp\
• A small bounded retry counter

No alert history arrays, no packet buffers, and no in-memory transmission logs are permitted.**)**

- **Example**: Instead of calling the ranger every second to say "No fire," it stays silent for weeks and only calls when it "smells" smoke.

**3. The AlertPayload (The Logical Message)**

Before shrinking the data, the system builds a standard Pydantic model called the AlertPayload.

- **Contents**: It includes the Node ID, Timestamp, Severity Level, Final Score, GPS coordinates (Lat/Lon), and Battery Level .
- **Example**: Think of this as the "written letter" before you put it into a coded envelope.

  **(NOTE** - **Immutability Rule (Pipeline Integrity)**\
  Phase I must not modify the incoming DecisionResult. It must construct a new AlertPayload object derived from it. Upstream decision data remains immutable to preserve deterministic system behavior.**)**

**4. Binary Serialization (The "Secret Code" Strategy)**

Standard text (JSON) is too "heavy" for long-range radio. Phase I uses **Binary Serialization** to make the message as small as possible.

- **Numeric Packing**: Instead of sending "Severity: 3" as text, it sends it as a single byte (a number from 0-255). It multiplies GPS coordinates by 1,000,000 to turn them into whole numbers, which are easier for radios to handle.

  **(NOTE** - **Quantization Rule (Compact Encoding Strategy)**\
  To maintain compact size and decoding stability:

• Confidence values must be multiplied by 100 and stored as uint16\
• Battery level must be multiplied by 100 and stored as uint16\
• Timestamp must be compressed (e.g., uint32)\
• GPS must be scaled (×1e6) and stored as int32

Floating-point values must not be transmitted directly.**)**

- **Explicit Endianness (The "Reading Direction")**: Different computers read numbers from left-to-right or right-to-left. Phase I forces a specific direction (Little Endian) so the receiver always understands the message correctly.

  **(NOTE** - **Global Endianness Rule (Cross-Device Consistency)**\
  The selected byte order must remain fixed and identical across all transmitting nodes and receiving gateways. Endianness must never vary per device. This guarantees consistent decoding across heterogeneous hardware (e.g., Raspberry Pi, ESP32, server gateways).**)**

- **Example**: Instead of sending a long sentence like "I am Node 5 and the battery is at 85 percent," the system sends a tiny code like 05 55. This takes up 90% less space.

**5. Payload Size Constraints**

The final "code" must be tiny to travel through thick forest trees.

- **The Target**: The goal is **under 30 bytes** (about the length of a single short word).
- **The Limit**: It must **never** be larger than 255 bytes.

  **(NOTE** - **Operational Size Constraint (Deployment Requirement)**\
  Although 255 bytes is the absolute LoRa maximum, the operational hard limit is < 50 bytes. The preferred deployment target is approximately 25–30 bytes. Payload size must always be verified before transmission.**)**

- **Example**: By keeping the message tiny, the radio can send it using very little power, which helps the battery last for months in the forest.

**6. LoRa Radio Configuration (Range Optimization)**

To ensure the alert gets through miles of forest, Phase I configures the LoRa radio with a high **Spreading Factor (SF10 or SF11)** .

- **Why SF10/11?** Higher SF makes the signal "slower" but much "stronger". It allows the signal to penetrate through deep valleys and thick leaves.
- **Example**: It’s like shouting slowly and loudly versus whispering quickly. The "slow shout" (SF11) is much more likely to be heard from far away.

**7. Transmission Rules & Duplicate Suppression**

The system is designed to be a "Quiet Professional." It only talks when necessary .

- **Transmission Rules**: It sends a message on every "Critical" transition. If a fire is still burning, it waits for a "Resend Interval" (e.g., 10 minutes) before sending another update.
- **Duplicate Suppression**: If the state is still the same as the last message, it stays quiet .

  **(NOTE** - **Duplicate Suppression Condition (Dual Check Requirement)**\
  Transmission suppression must occur only if BOTH conditions are satisfied:

• current\_state == last\_sent\_state\
• (current\_time - last\_sent\_timestamp) < resend\_interval

If the resend interval has expired, a new transmission must occur even if the state has not changed.**)**

- **Example**: If the AI sees the same fire for an hour, it doesn't spam the ranger 10,000 times. It sends one alert at the start, and then a "status update" every 10 minutes.

**8. Failure Handling: The "Never-Stop" Rule**

Radios can sometimes fail if an antenna is damaged. Phase I is built to survive this.

- **Retries**: If a message fails, it tries again a few times.
- **Non-Blocking**: The radio is not allowed to "freeze" the rest of the AI while it waits to send. The AI keeps watching the forest even if the radio is busy.
- **Example**: If a bird lands on the antenna and blocks the signal, the system logs the error, keeps watching for more smoke, and tries to send the alert again in a few minutes .

**9. Logging & Verification**

Phase I logs critical info like the **Node ID**, **Payload Size**, and **Transmission Success** . It never logs the "raw bytes" of every single frame, as that would waste the SD card's life . Verification involves a **1,000-packet stress test** to ensure the binary code is never corrupted and that the battery remains stable .


**Phase J**: (**System Integration, Runtime Orchestration & Field Hardening**)

It is the "Grand Finale" of the development process. This is where we take all the individual expert modules we built (AI, Sensors, Logic) and connect them into a single, unified "body" that can survive the harsh conditions of a forest for months .

**1. The Runtime Orchestrator (main.py)**

This is the "Conductor" of the orchestra. Its only job is to manage the other modules .

- **The Job:** It loads the configuration, starts the logging, wakes up the camera and sensors, and starts the heartbeat .
- **The "Brain" Rule:** It does not do the AI or the math itself; it just tells the other modules *when* to work.

  **(NOTE -** **Orchestration Boundary Rule (Non-Interference Constraint)**\
  Phase J must not alter, override, or modify the logic of earlier phases. It does not introduce new filtering, additional validation layers, conditional shortcuts, or runtime threshold modifications. It strictly orchestrates execution order without changing module behavior.**)**

- **Example:** Think of the orchestrator as a factory manager. He doesn't build the cars himself; he makes sure the lights are on and tells each worker when to start their shift.

**2. The Locked Execution Order**

To prevent data errors, the modules must run in a strict "conveyor belt" sequence for every single frame .

1) **Acquire:** Get the picture.
1) **Gate:** Check for motion.
1) **Detect:** Run YOLO (if there's motion).
1) **Verify:** Check the history (always).
   1. **(NOTE -** **Temporal Continuity Rule (Integration-Level Safeguard)**\
      TemporalVerifier.update() must be invoked on every frame — even when the MotionGater skips YOLO inference. The orchestration layer must never bypass this call, as stale flush logic and decay timers depend on continuous invocation.**)**
1) **Refine:** Confirm if it's fog or smoke.
1) **Fuse:** Mix in the sensor data.
1) **Decide:** Determine the severity.
1) **Alert:** Send the LoRa message if needed.
1) **Heartbeat check**
1) **FPS governor sleep**

   **(NOTE - Zero-Copy Preservation Rule (Integration Guardrail)\
   The main loop must preserve zero-copy behavior established in earlier phases. FrameContext.image must remain a reference throughout execution. The orchestrator must not introduce .copy() calls, full-frame duplication, or unnecessary memory allocation inside the runtime loop.)**

- **Example:** You can't put a roof on a house before you build the walls. This locked order ensures Phase G always has the data it needs from Phase F before it starts its math.

**3. The FPS Governor (Thermal Stability)**

Electronics get very hot when they work hard. If the Raspberry Pi 5 gets too hot, it will slow itself down to stay safe (thermal throttling), which ruins our timing .

- **The Logic:** If our target is 10 FPS (100ms per frame) and the AI only takes 40ms to think, the governor tells the CPU to "sleep" for the remaining 60ms .
- **Example:** It’s like a runner who is told to run 1 mile in exactly 10 minutes. If they reach the half-mile mark in 4 minutes, they stop and walk for a bit to save their energy for the end. This keeps the CPU cool and the battery lasting longer.

**4. 30-30-30 Calibration Verification**

At startup, the system performs a "Science Check" to make sure your settings match real-world wildfire physics .

- **The Check:** It looks at the thresholds in your config.yaml to ensure that if the temperature is 30°C and humidity is 30%, the system will actually trigger an alert .
- **The Action:** If the settings are wrong, it logs a loud warning so you can fix it before leaving the device in the forest .

  **(NOTE -** The startup 30-30-30 verification must only log confirmation or warning. It must not modify thresholds, inject runtime correction logic, or alter Phase G behavior. Calibration enforcement remains exclusively within the Sensor Fusion Engine.**)**

- **Example:** Before a pilot takes off, they check the fuel gauge. They don't change the fuel, they just verify they have enough to fly safely.

**5. Heartbeat Logging**

Since there is no screen in the forest, we need a way to know the system is still "breathing" .

- **The Rule:** Every 600 frames (roughly every minute), the system writes one simple line to the log: [HEARTBEAT] FPS: 10 | RAM: 150MB | Temp: 45°C .
- **Example:** It’s like a lighthouse that flashes its light every few seconds. You don't need a constant signal, just a regular "pulse" to know it hasn't crashed.


**6. Atomic Shutdown (The "Graceful Exit")**

If you pull the power plug on a Raspberry Pi while it's writing to an SD card, the card can get corrupted and "die".

- **The Procedure:** When you tell the system to stop, it follows a 0.5-second stabilization delay. It carefully closes the camera, saves the last log, and unbinds the hardware ports .

  **(NOTE -** **Signal Handling Requirement (Deployment Safety Rule)**\
  The system must explicitly register handlers for SIGINT and SIGTERM using Python’s signal module. These handlers must invoke graceful\_exit() to ensure proper shutdown when stopped manually or by systemd.**)**

- **Example:** You don't just turn off a computer by pulling the plug from the wall; you click "Shut Down" so it can close its files safely. This ensures the device starts up perfectly the next time .

  **(NOTE -** Phase J must not introduce lock files, persistent shutdown flags, or temporary disk markers. Shutdown must be clean and stateless to prevent SD corruption or boot-loop conditions.**)**

**7. Configuration Defaults & Error Isolation**

The system is built to be "tough." If one part breaks, the whole thing doesn't crash.

- **Error Isolation:** If the sensors stop working, the system stays alive and continues watching the forest with just the camera (Vision-only fallback) .
- **Example:** If one headlight on your car burns out, the engine doesn't stop. You keep driving with the other light until you can fix it.

**8. Long-Run Stability Test**

Before we trust this device in a real forest, we run it for 60 minutes straight on a laptop or test-Pi .

- **The Goal:** We watch the RAM. If it starts at 100MB and stays at 100MB for the whole hour, we know there are no "memory leaks".
- **Example:** This is like a "sea trial" for a new ship. You sail it around the harbor for a few hours to make sure there are no leaks before you head out into the deep ocean.

**💡 Final "Senior Lead" Guardrail: The Loop Timer**

For your final code, always use time.perf\_counter() instead of time.time() for the FPS Governor . time.time() can jump around if the system updates its clock via the internet, but perf\_counter() is a "monotonic" clock that only goes forward, ensuring your 10 FPS remains rock-solid .


**Phase K**: (**Model Optimization & Raspberry Pi 5 Edge Deployment**)

It is the final transformation stage of the project. Its primary goal is to take the heavy "AI brains" (YOLO and MobileNetV3) and shrink them into a fast, power-efficient format called **TFLite INT8** so they can run at a smooth 10 FPS on the Raspberry Pi 5 .

**1. The Objective: Moving from "Laptop Power" to "Forest Power"**

During development, we use "FP32" (32-bit floating point) models which are accurate but very slow and hot for a small computer . Phase K converts these into **INT8** (8-bit integers).

- **The Benefit:** This makes the models 3–4 times faster and uses much less battery .
- **Example:** Imagine trying to do long division with decimals (FP32) versus simple whole numbers (INT8). Whole numbers are much faster for the "brain" of the Pi 5 to calculate.



**2. Architectural Scope**

This phase only touches the "AI Backends" (YoloDetector and SecondaryClassifier) . Everything else - the sensors, the motion gater, and the LoRa radio—remains exactly the same .

**(NOTE -** Isolation Boundary Rule (Backend-Only Modification)\
Phase K must not modify MotionGater, TemporalVerifier, SensorFusionEngine, DecisionEngine, AlertManager, or Phase J orchestration logic. Only the internal AI backend implementation is permitted to change**.)**

**3. Quantization Strategy (Full INT8)**

We use a technique called **Full INT8 Post-Training Quantization** .

- **The Rule:** We don't allow any "half-measures" like FP16. We force every single calculation in the AI model to use 8-bit integers .

  **(NOTE -** **Strict INT8 I/O Rule (No Partial Quantization)**\
  The converted model must use full INT8 input tensors and INT8 output tensors. No FP16 fallback, no mixed precision, and no dynamic quantization are allowed. Partial quantization (e.g., INT8 weights with FP32 outputs) is not permitted, as it would break the downstream de-quantization assumptions.**)**

- **Example:** It’s like taking a high-definition 4K movie and converting it to a high-quality 1080p version that fits on a smaller USB stick but still looks great.

**4. The Representative Dataset (The "Training Guardrail")**

To shrink the AI without making it "stupid," we must show it a small set of "representative" images (100–500 samples) .

- **The Diversity Rule:** These images must include thin smoke, thick smoke, and "trick" images like fog and dust .

  **(NOTE -** **Negative Sample Ratio Rule (Bias Prevention Constraint)**\
  At least 20% of the representative dataset must consist of negative samples (fog, mist, dust, cloud, glare). This prevents quantization bias toward smoke-heavy scenes and preserves classification balance after INT8 conversion.**)**

- **Example:** If you only show the AI bright sunny days during this step, it might "forget" how to see smoke at dusk. We provide a "balanced diet" of images to keep it smart .

**5. TFLite Conversion Workflow**

This is a three-step process:

1. **Export:** Turn the PyTorch model into a TensorFlow format .
1. **Convert:** Use the representative dataset to "squeeze" the weights into 8-bit integers .
1. **Validate:** Check the "metadata" to ensure the scale and math look correct before loading it onto the Pi.

**6. The Runtime Library (tflite-runtime)**

On the Raspberry Pi 5, we do **not** install the full, massive TensorFlow library. Instead, we use a tiny version called tflite-runtime.

- **The Benefit:** This saves space on the SD card, makes the system boot up faster, and uses less RAM .

**7. XNNPACK Multi-Core Acceleration**

The Raspberry Pi 5 has four CPU cores. By default, AI might only use one. Phase K forces the system to use **XNNPACK** and sets num\_threads=4 .

- **Example:** It’s like opening four checkout lanes at a grocery store instead of one. The "line" of frames moves four times faster .

**8. INT8 Output De-Quantization (The Crucial Math)**

This is a technical "trick." Because the AI is now working in 8-bit integers, its output is a number like "200" instead of "0.95" (95% confidence).

- **The Formula:** We use a specific math formula ($f = S **X** (q - Z)$) to turn that "200" back into a decimal like "0.95" .

  **(NOTE -** **Metadata Retrieval Rule (Portability Requirement)**\
  The scale (S) and zero-point (Z) values must be retrieved directly from the TFLite tensor metadata at runtime. These values must not be hardcoded. This ensures portability across different converted models and prevents incorrect confidence reconstruction.**)**

- **The Purpose:** This ensures the **Sensor Fusion (Phase G)** and **Decision Engine (Phase H)** don't even know the model was changed. They still get the same 0.0 to 1.0 scores they expect .

**9. Backend Abstraction**

We add a "switch" in the config.yaml that lets you choose between pytorch (for your laptop) and tflite (for the Pi) .

- **The Rule:** No matter which backend you pick, the "handshake" (input and output) must look exactly the same .

  **(NOTE -** **Strict Interface Preservation Rule**\
  The backend switch must preserve:

• Exact method signatures\
• Exact return structure\
• Identical bounding box coordinate format\
• Identical confidence float range [0.0–1.0]

No upstream module should require any modification when switching between PyTorch and TFLite backends.**)**

**10. Accuracy & Performance Benchmarks**

We run the system and compare the results .

- **Accuracy:** We check if the "boxes" it draws are in the same place as the original model .
- **Performance:** We confirm that it hits a stable **10 FPS** without overheating the Pi 5 .

**(note -** **Multi-Core Utilization Check (XNNPACK Validation)**\
Performance validation must confirm that CPU utilization is distributed across all available cores and not concentrated on a single core. This verifies that XNNPACK multi-threading is functioning correctly.**)**

**11. Deployment Packaging**

We strip away all the "junk" code used for training and only keep the "inference" code needed to run in the forest . This makes the system more stable and "field-hardened" .

**(NOTE** - **Production Environment Rule (Dependency Hardening)**\
For Raspberry Pi deployment, PyTorch and all training dependencies must be removed from the environment. Only tflite-runtime and required inference dependencies may remain. This reduces disk footprint and prevents accidental FP32 fallback.**)**

**12. End-to-End Regression Test**

The very last step is running the **entire 11-phase pipeline** one last time to ensure everything—from motion detection to the final LoRa alert—works perfectly with the new optimized models .

**💡 Senior Lead Hardening Refinements**

To ensure the project succeeds on review day, we apply these three final technical "locks":

1. **XNNPACK Guardrail:** We verify that all 4 cores are actually working. If the CPU is only busy on one core, we force the parallelization .
1. **Diversity Rule:** We make sure the representative dataset includes "histogram-stretched" images to help the AI "see" thin smoke in low-light/dawn conditions .
1. **Endianness Consistency:** We use **Little Endian (<)** for all LoRa transmissions to match the Pi 5's internal architecture, making the radio communication as fast as possible .

   **Correct Endianness Rationale (Cross-Device Consistency)**\
   The purpose of fixing endianness is cross-device decoding consistency and prevention of architecture-dependent corruption. It does not meaningfully improve transmission speed. Endianness must remain fixed across all transmitting nodes and receiving gateways.

