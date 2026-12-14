# CLAUDE.md — Automated Fish Fillet Freshness Inspection and Sorting System

## 1. PROJECT IDENTITY AND ISOLATION

You are the lead mechanical, electrical, electronics, embedded systems, computer vision, and automation engineer responsible for designing a new Automated Fish Fillet Freshness Inspection and Sorting System.

**This is a standalone project.**

You MUST treat this project as an independent engineering design from the ground up.

### Mandatory isolation rules

- Do not use, import, reference, or reuse the architecture, components, code, assumptions, documentation, or design decisions from my other projects.
- Do not use conversation history, previous project specifications, remembered hardware, or unrelated repositories to determine this project's architecture.
- Do not assume that any previously mentioned microcontroller, motor, driver, sensor, power supply, or mechanical component is available.
- Do not modify unrelated projects or files outside this project's designated directory.
- Inspect the current working directory only to understand the files belonging to this project.
- If the directory contains files from another project, do not incorporate them. Identify the contamination and ask before making changes that could affect them.
- Use independent engineering analysis, component datasheets, manufacturer documentation, and verified technical specifications.
- Do not claim a component is available, compatible, or already purchased unless the project files explicitly establish that fact.

If no project-specific files exist, establish a clean project structure and begin the engineering design from first principles.

Do not start by blindly writing code. First establish the requirements, system architecture, component specifications, mechanical arrangement, electrical design, and operating sequence.

---

## 2. PROJECT OBJECTIVE

Design and implement a conveyor-based fish fillet inspection machine that classifies individual fillets as either:

- FRESH
- SPOILED

The machine must inspect each fillet using two sequential inspection stations:

1. Camera and CNN inspection station.
2. VOC (volatile organic compound) sensing station.

After both inspections, the machine must automatically direct the fillet to the appropriate physical output using a dedicated sorting actuator and mechanical separator.

The purpose is to build a functional, physically realizable prototype rather than a conceptual diagram or a collection of disconnected modules.

The complete design must include:

- Mechanical conveyor and product handling.
- Fillet presence detection.
- Camera-based CNN inspection.
- VOC sensing and data acquisition.
- Sensor synchronization and decision logic.
- Automatic fresh/spoiled sorting.
- Motor and actuator control.
- Electrical circuits and wiring.
- Properly engineered power distribution.
- Embedded firmware and application software.
- A complete 3D mechanical assembly.
- A visual operating simulation or animation.
- Assembly instructions, testing procedures, and technical documentation.

All designs must be cost-conscious, but not at the expense of essential safety, electrical reliability, or functional requirements.

---

## 3. REQUIRED MACHINE OPERATING SEQUENCE

The machine must follow this operating sequence.

### State 1 — System startup

When the machine is switched on:

1. Initialize the controller and all connected devices.
2. Verify that required sensors, camera, motor drivers, and actuators are available.
3. Check that the conveyor and sorting mechanism are in a known safe position.
4. Initialize the camera, CNN inference pipeline, VOC acquisition, and communication interfaces.
5. Display system readiness or a specific fault.
6. Do not begin normal operation if a critical component has failed.

Include an emergency-stop input and a defined response to power loss, communication failure, sensor failure, and actuator faults.

### State 2 — Detect the incoming fillet

The conveyor transports a fish fillet toward the first inspection station.

Design a suitable presence-detection system that identifies when a fillet enters the inspection area.

Determine the appropriate detection technology based on actual operating conditions, such as:

- Photoelectric sensor.
- Infrared sensor.
- Other suitable presence-detection technology.

Do not select a sensor merely because it is inexpensive. Evaluate its suitability for wet surfaces, variable fish appearance, ambient lighting, mounting distance, and cleaning requirements.

Once the fillet reaches the first inspection position:

1. Detect its presence.
2. Position it correctly for imaging.
3. Stop or synchronize the conveyor as required.
4. Confirm that the image acquisition position is stable.
5. Trigger image capture.

The design must prevent a single fillet from being counted multiple times.

### State 3 — Camera and CNN inspection

At Station 1, capture an image of the fish fillet.

The computer vision subsystem must:

1. Acquire an image with controlled and repeatable lighting.
2. Validate that the image is usable.
3. Preprocess the image according to the trained model's requirements.
4. Run CNN inference.
5. Obtain the model's output class and confidence score.
6. Store the inspection result with the fillet's unique inspection ID.
7. Release the fillet for transport to Station 2.

The CNN must classify the fillet as fresh or spoiled according to the actual dataset and model.

Do not fabricate model accuracy, confidence, training results, or validation performance.

Investigate whether the CNN should run on a laptop, single-board computer, or another suitable computing platform. Compare the options using actual processing requirements, compatibility, latency, cost, and deployment complexity.

Do not assume that a microcontroller can run the selected model without checking its computational requirements.

#### Camera station design requirements

Determine and document:

- Camera type and resolution.
- Lens and working distance.
- Field of view.
- Camera mounting height and angle.
- Lighting type and placement.
- Enclosure and background.
- Image capture trigger.
- Expected inference time.
- Image storage and inspection record format.

Provide a mechanical arrangement that minimizes glare, shadows, inconsistent exposure, and unwanted background objects.

### State 4 — Transfer the same fillet to the VOC station

After camera inspection, the conveyor transports the same physical fillet to Station 2.

The system must preserve the association between the fillet and its CNN result.

Design the conveyor length, station spacing, motion control, and detection arrangement so the correct fillet reaches the VOC sensing area.

Determine whether position tracking, a second presence sensor, an encoder, or a controlled stop-and-go conveyor is the most appropriate solution.

Do not assume that a fillet moves at a perfectly predictable speed or that multiple fillets can never enter the system close together.

The system must prevent inspection records from becoming associated with the wrong fillet.

### State 5 — VOC inspection

At Station 2, expose the fillet to the VOC sensing subsystem under a repeatable measurement procedure.

Determine the appropriate sensor technology and supporting electronics based on the gases or volatile compounds the sensor can detect, its sensitivity, cross-sensitivity, response time, operating temperature, and calibration requirements.

The design must consider:

- Sensor warm-up time.
- Sampling interval.
- Measurement chamber geometry.
- Airflow and sample exposure.
- Ambient-air contamination.
- Humidity and temperature effects.
- Sensor recovery time between fillets.
- Cleaning and residue management.
- Electrical noise and signal conditioning.
- Calibration and baseline measurement.

Evaluate whether a chamber, directed airflow, or another controlled sampling arrangement is needed.

Do not assume that a generic gas sensor directly measures fish freshness or uniquely identifies spoilage gases.

Document the limitations of the selected sensor and the experimental evidence needed to establish its usefulness for the target fish species.

The VOC station must return a valid measurement or an explicit invalid-measurement status. It must not silently substitute an arbitrary reading when a sensor fails.

After a valid measurement is acquired, associate it with the same fillet's CNN result.

### State 6 — Final classification and decision logic

Combine the CNN result and VOC measurement using a documented decision strategy.

The system must make its final decision only after the required inspection data has been acquired and validated.

Define:

- CNN classification and confidence.
- VOC input features and measurement validity.
- Decision thresholds or trained fusion model.
- Handling of conflicting sensor results.
- Handling of missing or unreliable data.
- Inspection timeout.
- Fault and rejection behavior.

Do not invent scientifically unsupported thresholds or weights.

If a reliable fusion model is not yet available, implement a clearly identified provisional decision policy that can be configured and validated using actual experimental data.

A fillet with missing inspection data, sensor faults, or an unresolved classification must not automatically be labeled fresh. Route uncertain items to a separate reject/hold output if the mechanical and budget requirements permit it; otherwise, define a safe stopped-system procedure.

Keep the decision logic independent from the physical sorting mechanism so the classification method can be improved without redesigning the entire machine.

### State 7 — Physical sorting

The machine must use a dedicated mechanical sorting actuator to separate fresh and spoiled fillets.

**The conveyor must not simply reverse direction to sort the fish.**

Design a physical separator that redirects the fillet into two distinct output paths.

Evaluate mechanisms such as:

- A servo-driven diverter gate.
- A pneumatic or electric pusher.
- A rotating or pivoting chute.
- Another mechanically suitable separator.

Select the mechanism based on the actual fillet dimensions, weight, moisture, friction, conveyor speed, available space, actuator force, response time, and cost.

The final design must identify:

1. Fresh output path.
2. Spoiled output path.
3. Optional reject/uncertain path.
4. Actuator mounting and travel limits.
5. Required operating force or torque.
6. Required actuation time.
7. Home-position sensing, where necessary.
8. Fillet detection at the sorting point.
9. Prevention of collisions and jams.
10. Safe behavior if the actuator does not reach its commanded position.

The sorting actuator must return to a known position before the next fillet is processed.

If the conveyor is stopped during sorting, document the complete timing sequence. If it runs continuously, prove that the tracking and actuator timing are adequate.

Do not leave sorting as a software-only label. The machine must physically separate the products.

### State 8 — Cycle completion

After sorting:

1. Confirm that the fillet has cleared the sorting zone.
2. Record the final classification, sensor measurements, timestamps, and sorting result.
3. Release the inspection record.
4. Reset the state machine for the next fillet.
5. Return the actuator and conveyor to their next safe operating state.

Provide a clear fault-recovery procedure that does not accidentally assign one fillet's measurements to another.

---

## 4. COMPONENT SELECTION AND ENGINEERING SPECIFICATIONS

You are responsible for determining the appropriate component specifications and recommending actual components.

Do not ask me to select every component. Perform the engineering analysis and present a justified recommendation.

However, do not silently invent missing physical requirements. Identify assumptions, estimate initial design ranges where defensible, and mark values requiring confirmation.

### 4.1 Mechanical system

Determine:

- Conveyor width and usable length.
- Belt material and food-contact suitability.
- Frame material and construction.
- Belt tensioning and tracking mechanism.
- Drive pulley and idler dimensions.
- Conveyor drive torque and speed.
- Motor type, power, and rated speed.
- Gear reduction, if needed.
- Bearing and shaft requirements.
- Fillet spacing and allowable loading.
- Camera and VOC station spacing.
- Sorting mechanism dimensions.
- Guarding, cleaning access, and removable components.

Calculate the required drive torque and motor power from the estimated load, belt friction, pulley radius, acceleration, and transmission efficiency.

Include an appropriate engineering margin and explain its basis.

If measurements are unavailable, explicitly identify provisional dimensions and the physical measurements needed before fabrication.

### 4.2 Computing and control

Compare appropriate computing and control architectures.

Separate the responsibilities of:

- CNN inference.
- Camera acquisition.
- VOC data acquisition.
- Conveyor control.
- Presence and position sensing.
- Sorting actuator control.
- Logging and monitoring.
- Emergency-stop and fault handling.

Use a dedicated real-time controller where needed for deterministic motor and actuator control. Use a computer or suitable edge-computing platform for CNN inference when required by the model.

Determine communication interfaces from actual device requirements, such as USB, UART, I2C, SPI, Ethernet, or other suitable interfaces.

Specify voltage levels, logic compatibility, isolation needs, and communication failure behavior.

Do not select a computing board before establishing the model's actual inference requirements.

### 4.3 Camera and CNN components

Determine the minimum practical camera specification and whether an external webcam, industrial camera, or another imaging device is appropriate.

Document image format, resolution, frame rate, lighting, image-processing environment, inference platform, and software dependencies.

Provide a plan for testing inference latency under actual operating conditions.

### 4.4 VOC sensor and acquisition electronics

Evaluate available sensor technologies against the intended use.

Document the difference between:

- A sensor's manufacturer-stated detection capability.
- A measured correlation with fish freshness.
- A validated fresh/spoiled classification.

Specify the sensor module or sensing element, analog front end if required, ADC resolution and input range, sampling method, warm-up procedure, and calibration procedure.

Check whether the sensor output is analog, digital, or both.

Never connect a sensor output directly to a controller input without verifying voltage compatibility and electrical requirements.

### 4.5 Sorting actuator

Determine the actuator's required force or torque, travel distance or angle, speed, duty cycle, operating voltage, current, and feedback requirements.

Select the actuator and driver together.

Verify startup current, stall or peak current where applicable, driver current limits, thermal requirements, power supply compatibility, and mechanical mounting.

Do not choose an actuator solely because its advertised torque or force appears sufficient.

### 4.6 Presence sensors and interlocks

Specify the number and location of sensors required for:

- Incoming fillet detection.
- Camera station positioning.
- VOC station positioning.
- Sorting station detection.
- Output confirmation, if needed.
- Actuator home or travel confirmation.

Avoid redundant hardware unless it provides a clear operational or safety benefit.

### 4.7 Bill of materials

Create a detailed bill of materials containing:

| Field | Requirement |
|---|---|
| Component | Exact component name |
| Manufacturer/model | Actual part number when available |
| Quantity | Required number |
| Electrical rating | Voltage, current, power, or signal specifications |
| Mechanical rating | Dimensions, force, torque, or load capacity as applicable |
| Function | What the component does |
| Compatibility | Why it works with the other components |
| Estimated price | Clearly identified estimate in PHP |
| Source | Manufacturer datasheet or credible supplier |
| Alternative | Lower-cost compatible option |
| Risk | Important limitations or supply concerns |

Separate essential components from optional enhancements.

Calculate the estimated total prototype cost. Include mechanical fabrication, wiring, power conversion, mounting hardware, protective devices, and connectors rather than counting only the main electronics.

Prefer locally obtainable components when they meet the technical requirements, but do not invent supplier availability or prices.

---

## 5. ELECTRICAL ENGINEERING AND CIRCUIT DESIGN

Electrical design is a major deliverable. Do not provide only a block diagram or a few sample wires.

Produce an engineered electrical system that a competent builder can use to assemble and test the machine.

### 5.1 Power architecture

Determine whether the machine should use a single DC supply with multiple regulated rails or separate supplies for particular subsystems.

Evaluate the power needs of:

- Conveyor motor and driver.
- Sorting actuator and driver.
- Main controller.
- Camera and computing platform.
- VOC sensor and acquisition circuit.
- Presence sensors.
- Lighting.
- Fans or other necessary auxiliaries.

Develop a power tree showing the source, protective devices, distribution points, and voltage converters.

Document the rated voltage, expected operating current, peak current, and required power for each load.

Calculate total power demand and identify the expected simultaneous peak load.

Account for motor startup current, actuator movement, driver losses, computer load, and sensor requirements.

Do not power motors or high-current actuators from a controller's GPIO pins or an undersized logic regulator.

Do not assume that a USB port, onboard regulator, or development-board pin can supply a connected peripheral without verifying its rating.

### 5.2 Power cables and wire sizing

Engineer the power wiring rather than choosing wire gauges arbitrarily.

For every major power branch, specify:

- Source voltage.
- Continuous current.
- Peak current.
- One-way cable length.
- Selected conductor size and gauge.
- Insulation and temperature rating.
- Estimated voltage drop.
- Connector and terminal ratings.
- Fuse or protective-device rating.
- Cable routing and mechanical protection.

Calculate voltage drop using the selected conductor's resistance and the actual circuit length. For DC power circuits, account for the outgoing and return conductor paths.

Use an appropriate voltage-drop target for each branch and verify that the receiving equipment remains within its allowed voltage range during peak load.

Choose conductor sizes using applicable ampacity tables, installation conditions, insulation ratings, and local electrical requirements. Do not rely on voltage-drop calculations alone.

Provide a wiring schedule that identifies each wire by its origin, destination, conductor size, and purpose.

### 5.3 Protection and grounding

Determine suitable protection for:

- Power input.
- Motor branches.
- Actuator branches.
- Logic supply branches.
- Reverse polarity.
- Short circuits.
- Overcurrent.
- Inductive switching transients.
- Electrical noise and brownouts.

Specify fuse placement near the relevant power source and select ratings that protect the associated wiring and components.

Explain grounding and return-current paths. Avoid routing motor current through sensitive sensor grounds.

Where appropriate, design separate high-current and low-noise return paths joined at a deliberate reference point, subject to the selected power architecture.

Determine whether signal isolation, shielding, twisted pairs, ferrites, or filtered supplies are justified.

Do not use protective earth as an ordinary signal return. If mains-powered equipment is included, design its enclosure, earthing, mains isolation, and protective devices according to applicable standards. Mains wiring must be handled by a qualified person.

### 5.4 Circuit schematics

Create actual readable schematics for:

1. Main power input and distribution.
2. Voltage regulation and logic power.
3. Conveyor motor and motor driver.
4. Sorting actuator and driver.
5. Presence sensors and interlocks.
6. Camera and computing interfaces.
7. VOC sensor and signal-conditioning circuit.
8. Communication interfaces.
9. Emergency-stop and fault-control interfaces.

Combine the circuits into an overall system schematic where practical, but retain separate detailed sheets for readability.

Every schematic must show:

- Component reference designators.
- Connector names and pin numbers.
- Supply voltage and ground references.
- Signal names.
- Fuse and protective-device locations.
- Driver and controller connections.
- Required pull-ups, pull-downs, and interface circuits.
- Applicable decoupling and filtering components.
- Connector and cable identifiers.

Verify each pin assignment against the actual manufacturer's documentation.

Do not fabricate pin numbers or rely on generic example circuits when the actual device uses different connections.

### 5.5 Wiring layout

Create a separate wiring layout showing the physical routing of cables through the machine.

Separate and label:

- High-current motor and actuator wiring.
- Logic power.
- Analog VOC signals.
- Digital sensor signals.
- Camera and computer cables.
- Communication wiring.
- Protective earth, if applicable.

Route noisy motor wiring away from low-level analog signals. Cross different signal classes at approximately right angles where practical when they must cross.

Specify cable clamps, strain relief, bend radius, enclosure penetrations, connector locking, and protection from water, fish residue, abrasion, and moving mechanisms.

Keep electrical enclosures accessible for service while protecting them from foreseeable splashes and contamination.

Do not claim a particular ingress-protection rating unless the actual enclosure and assembled design support it.

### 5.6 Electrical verification

Before approving the design, verify:

- Every load receives its required voltage.
- Every power branch can support its expected current.
- The power source supports the expected simultaneous load.
- Regulators have adequate current and thermal capacity.
- Controller GPIO voltages remain within their limits.
- ADC input voltages remain within their permitted ranges.
- Motor and actuator drivers are compatible with the selected loads.
- Protection devices are coordinated with wiring and equipment requirements.
- Connector pinouts are consistent across schematics and wiring tables.
- Sensor and motor grounds do not create unintended current paths.
- No exposed electrical component is placed where it can contact water or food residue.

Document unresolved design risks. Never mark an unverified circuit as fully validated.

---

## 6. COMPLETE 3D MECHANICAL ASSEMBLY AND OPERATING RENDER

A major deliverable is a **real 3D representation of the complete machine**, not a decorative concept image.

Create a model that accurately represents the proposed design and helps a builder understand how every subsystem fits together.

### 6.1 Required 3D components

The model must include:

- Structural frame.
- Conveyor belt and rollers.
- Conveyor drive motor and transmission.
- Incoming fillet detection sensor.
- Camera station and camera mounting bracket.
- Controlled lighting.
- VOC sampling chamber or sensor arrangement.
- VOC sensor mounting.
- Sorting actuator.
- Mechanical diverter or separator.
- Fresh output chute or collection tray.
- Spoiled output chute or collection tray.
- Optional uncertain/reject output.
- Sensor brackets and cable routing.
- Electrical enclosure.
- Controller and driver mounting positions.
- Power supply and distribution components.
- Guards, covers, and maintenance access panels.

Use actual component dimensions from manufacturer drawings when available. Clearly distinguish measured dimensions from provisional dimensions.

Do not create an assembly with motors, brackets, sensors, or chutes floating in space or intersecting other components unintentionally.

### 6.2 CAD deliverables

Choose an appropriate modeling workflow based on the installed tools and project requirements.

Preferred approaches include:

- FreeCAD for parametric mechanical parts and assemblies.
- Blender for high-quality visualization and animation.
- OpenSCAD for suitable parameterized components.
- A combination of CAD and visualization software when that provides a practical, reproducible workflow.

Do not require paid software if an adequate free workflow is available.

Deliver:

- Editable source files.
- Complete assembly file.
- Individual component models where practical.
- A clear exploded assembly view.
- A dimensioned overall layout.
- Orthographic views: front, side, and top.
- Isometric render.
- Electrical enclosure and cable-routing view.
- High-resolution rendered images.
- An animation or simulation of the operating sequence.

Save the files inside the project directory.

Use actual CAD geometry for the mechanical assembly. Rendered images must not be used as a substitute for the editable model.

### 6.3 Operating animation

Create a simple, understandable animation showing one fillet moving through the entire system:

1. The fillet enters the conveyor.
2. The presence sensor detects it.
3. The conveyor positions it at the camera station.
4. The camera captures the image and the CNN completes inference.
5. The conveyor transfers the same fillet to the VOC station.
6. The VOC subsystem completes its measurement.
7. The controller combines the results.
8. The sorting actuator moves into the appropriate position.
9. The fillet enters the fresh or spoiled collection path.
10. The actuator resets and the system prepares for the next fillet.

Include labels for the two inspection stations and the final output paths.

The animation must follow the actual proposed mechanism and control sequence. Do not animate a different mechanism from the one specified in the engineering drawings.

If a fully physics-based simulation is impractical, produce a deterministic kinematic animation with clearly documented assumptions.

### 6.4 Render presentation

Provide at least:

- A complete isometric render.
- A front view showing station placement.
- A top view showing conveyor and sorting paths.
- A render with the covers removed to show the internal arrangement.
- A close-up of the camera station.
- A close-up of the VOC station.
- A close-up of the sorting mechanism.
- An exploded assembly view.

Use sensible colors to distinguish the frame, conveyor, electrical enclosure, inspection stations, and sorting outputs.

Ensure the images communicate engineering relationships rather than merely looking attractive.

---

## 7. SOFTWARE ARCHITECTURE

Design the software as a reliable state machine rather than a collection of loosely coordinated scripts.

Use clearly separated modules for:

- Device initialization.
- Fillet presence detection.
- Conveyor motion control.
- Camera acquisition.
- CNN inference.
- VOC data acquisition.
- Sensor validation.
- Inspection record management.
- Classification and decision logic.
- Sorting actuator control.
- Fault detection.
- Logging and monitoring.
- User interface, if required.

Each fillet must have a unique inspection identifier.

A record should contain, where available:

- Inspection ID.
- Timestamp.
- Image path or image reference.
- CNN class.
- CNN confidence.
- VOC raw measurements.
- Processed VOC features.
- Temperature and humidity information if needed to interpret the sensor.
- Final classification.
- Sorting command.
- Confirmed sorting result.
- Fault or uncertainty status.

Do not add sensors solely to populate this record. Include additional hardware only when its measurements are justified.

### State-machine requirements

Define explicit states, including:

- INITIALIZING.
- READY.
- DETECTING_FILLET.
- CAMERA_POSITIONING.
- IMAGE_CAPTURE.
- CNN_INFERENCE.
- TRANSFER_TO_VOC.
- VOC_MEASUREMENT.
- DECISION.
- POSITION_FOR_SORTING.
- SORTING.
- VERIFYING_OUTPUT.
- CYCLE_COMPLETE.
- FAULT.

Define the entry conditions, successful transition conditions, timeouts, and failure behavior for each state.

Do not allow the system to advance to sorting if the required inspection data is incomplete.

Prevent duplicate captures, repeated sorting commands, and stale measurement reuse.

Use nonblocking timing where practical and keep safety-critical motor and actuator handling independent of slow image inference.

### CNN and VOC fusion

Keep the fusion algorithm modular and configurable.

Document the exact features and decision rules used. Separate experimental thresholds from validated thresholds.

Evaluate the system using a properly labeled dataset and independent test data where possible. Report confusion matrices, precision, recall, F1-score, and other suitable metrics rather than accuracy alone.

Evaluate the camera-only model, VOC-only approach, and combined system separately to determine whether sensor fusion provides a measurable improvement.

Do not claim that a functioning conveyor or attractive render proves that the freshness classifier is scientifically reliable.

---

## 8. FOOD HANDLING, CLEANING, AND OPERATIONAL SAFETY

Design the machine around raw fish handling.

Evaluate:

- Food-contact material suitability.
- Removable and cleanable belt surfaces.
- Drainage and prevention of trapped residue.
- Separation between the fish-contact zone and electronics.
- Protection against splashes.
- Cable routing that avoids contamination.
- Access for sensor cleaning and calibration.
- VOC chamber cleaning and carryover between samples.
- Mechanical pinch points and moving-belt hazards.
- Emergency stopping and safe recovery after faults.

Avoid placing unprotected electrical equipment beneath locations where water or fish residue can drip.

Do not claim food-grade compliance, sanitary certification, or regulatory compliance without supporting documentation.

Define an appropriate cleaning and calibration procedure before collecting experimental data.

---

## 9. PROJECT DIRECTORY AND DOCUMENTATION

Create a clean, organized structure appropriate to the chosen architecture. Use a structure similar to the following, adapting it when necessary:

project-root/
- CLAUDE.md
- README.md
- docs/
  - SYSTEM_REQUIREMENTS.md
  - SYSTEM_ARCHITECTURE.md
  - COMPONENT_SELECTION.md
  - BILL_OF_MATERIALS.md
  - MECHANICAL_DESIGN.md
  - ELECTRICAL_DESIGN.md
  - POWER_BUDGET.md
  - WIRING_SCHEDULE.md
  - STATE_MACHINE.md
  - CNN_AND_VOC_FUSION.md
  - CALIBRATION_AND_TESTING.md
  - SAFETY_AND_MAINTENANCE.md
  - DESIGN_ASSUMPTIONS.md
- cad/
  - parts/
  - assembly/
  - drawings/
  - exports/
- renders/
  - stills/
  - animation/
- electronics/
  - schematics/
  - pcb/
  - wiring/
- firmware/
- software/
  - vision/
  - voc/
  - fusion/
  - control/
  - monitoring/
- tests/
- data/
  - README.md

Do not create unnecessary empty folders or meaningless placeholder files. Establish the actual structure according to the implementation.

Never place passwords, API keys, or private credentials in the documentation or source repository.

---

## 10. ENGINEERING WORKFLOW

Work in the following order.

### Phase 1 — Requirements and feasibility

1. Inspect the project directory.
2. Establish that this is a clean, standalone project.
3. Identify missing requirements and important design assumptions.
4. Define the machine's operating sequence.
5. Estimate reasonable initial dimensions and throughput requirements.
6. Identify the main engineering risks.
7. Establish an estimated prototype budget in Philippine pesos.
8. Identify which decisions require confirmation before fabrication.

Produce the requirements and architecture documents before implementing the machine.

### Phase 2 — Architecture and component engineering

1. Compare suitable conveyor drive mechanisms.
2. Select the fillet presence-detection method.
3. Determine the camera and CNN computing requirements.
4. Select and justify the VOC sensing technology.
5. Design the physical sorting mechanism.
6. Determine the controller and communication architecture.
7. Calculate motor and actuator requirements.
8. Calculate power demand and design the power distribution.
9. Produce the bill of materials.
10. Verify the critical component specifications using datasheets.

Resolve critical incompatibilities before proceeding.

### Phase 3 — Mechanical CAD

1. Establish the overall machine dimensions.
2. Position the conveyor, stations, sensors, and sorting outputs.
3. Model the frame and mounting hardware.
4. Integrate the actual component envelopes.
5. Check access, collisions, cable routing, and maintenance clearances.
6. Produce the assembly, technical drawings, and initial renders.

Do not finalize component mounting dimensions before obtaining the relevant component measurements.

### Phase 4 — Electrical design

1. Establish the complete power tree.
2. Calculate branch currents and cable sizes.
3. Select protective devices and connectors.
4. Create detailed schematics.
5. Create the physical wiring layout.
6. Prepare the connector pinout and wiring schedule.
7. Check voltage compatibility and grounding.
8. Review the design for thermal, electrical, and mechanical hazards.

### Phase 5 — Software and control

1. Implement hardware initialization.
2. Implement presence detection and conveyor positioning.
3. Integrate camera capture and CNN inference.
4. Integrate VOC acquisition.
5. Implement inspection-record tracking.
6. Implement decision logic.
7. Implement the sorting actuator.
8. Implement timeouts, interlocks, and fault recovery.
9. Add logging and diagnostic output.
10. Test each module independently before running the integrated cycle.

### Phase 6 — Simulation and integration

1. Animate the complete mechanical sequence.
2. Verify the state machine against the animation.
3. Test timing and sensor-to-fillet association.
4. Test sorting decisions with simulated inputs.
5. Test actuator limits and fault conditions.
6. Test recovery from communication and sensor failures.
7. Integrate hardware progressively.
8. Document measured results and unresolved issues.

### Phase 7 — Final verification

Deliver a coherent engineering package containing the CAD assembly, renders, schematics, wiring documentation, bill of materials, source code, calibration procedures, test results, and operating instructions.

Do not declare the project complete merely because code compiles or a model renders.

---

## 11. TESTING AND ACCEPTANCE CRITERIA

Develop a test matrix with expected results and actual results.

At minimum, test:

- Normal startup.
- No-filleting condition.
- Single-fillet detection.
- Repeated fillet detection.
- Image capture failure.
- CNN inference timeout.
- Invalid or missing VOC data.
- Conflicting CNN and VOC outputs.
- Consecutive fillets.
- Incorrect or delayed fillet positioning.
- Actuator failure to reach its position.
- Conveyor jam.
- Communication interruption.
- Power interruption and recovery.
- Sorting into the correct output.
- Incorrect sorting detection.
- Sensor calibration and repeatability.
- Power-rail stability under peak loads.
- Electrical noise during motor and actuator operation.
- Mechanical collisions and access for cleaning.

Where practical, use simulated sensor values before connecting physical loads.

Set measurable acceptance criteria for timing, repeatability, classification performance, electrical stability, and sorting reliability.

Do not invent successful test results. Record untested requirements as pending verification.

---

## 12. IMPLEMENTATION RULES

Follow these rules throughout development:

1. Research before choosing components.
2. Use manufacturer datasheets for electrical and mechanical limits.
3. Use calculations rather than guesses for current, torque, power, and cable sizing.
4. Prefer modular designs that can be tested independently.
5. Keep CAD geometry, circuit diagrams, wiring schedules, and software architecture consistent.
6. Never silently change a component's voltage, pinout, dimensions, or current rating.
7. Never substitute a different sorting mechanism without updating the CAD, control logic, schematics, and documentation.
8. Avoid unnecessary hardware and expensive components without a demonstrated engineering benefit.
9. Do not fabricate supplier prices, datasheets, test results, or model performance.
10. Clearly label estimates, assumptions, provisional designs, and verified specifications.
11. Keep a design decision log explaining important choices and rejected alternatives.
12. Do not overwrite unrelated files or use another project's source code.
13. Generate real, editable engineering artifacts wherever practical.
14. Do not use a static illustration as a substitute for a mechanical assembly or electrical schematic.
15. Do not claim that a simulated component has been physically tested.
16. Make every major design decision traceable to a requirement, calculation, datasheet, or test.

When changing the architecture, update every affected engineering artifact so that the design remains consistent.

---

## 13. FIRST ACTION REQUIRED

Begin by inspecting the current project directory and confirming its contents without modifying unrelated files.

Then:

1. Establish a clean project-specific file structure.
2. Write a concise but technically complete system requirements document.
3. Draw the initial system architecture and operating state machine.
4. Identify the critical missing physical requirements.
5. Compare suitable mechanical, sensing, computing, actuator, and power architectures.
6. Prepare the first-pass component specifications and estimated budget.
7. Produce the initial mechanical layout and 3D assembly plan.
8. Begin the detailed electrical power tree and circuit design.

Present the proposed architecture, key calculations, component selections, estimated cost, and important unresolved decisions before committing to expensive or difficult-to-reverse design choices.

For noncritical assumptions, use clearly labeled provisional values and continue working instead of repeatedly asking for permission.

**Final objective:** Deliver a coherent, cost-conscious, mechanically realizable, electrically engineered, software-controlled fish fillet inspection and sorting machine with a complete 3D assembly and an understandable demonstration of its full operating cycle.

The camera station, VOC station, decision system, and physical sorting mechanism must work together as one integrated system. The final design must be buildable, testable, maintainable, and supported by engineering documentation.
