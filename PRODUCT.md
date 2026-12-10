# Product

<!-- impeccable:product-schema 1 -->

## Platform

Desktop application. The current development target is Windows; the PySide6 client and local API are intended to run on the same machine.

## Users

The primary operator is a teacher taking classroom attendance from a laptop on a desk. Small-office and event check-in operators are secondary users.

## Product Purpose

FaceLog registers people from camera samples and marks recognized people present once per named attendance session. Success means an operator can register a class, run a check-in session, and retrieve its attendance records without an internet connection.

## Positioning

FaceLog keeps its face processing and attendance records on the local machine. It uses camera-based face recognition to make attendance check-in hands-free while keeping a normal manual session workflow available.

## Operating Context

One operator uses the laptop and its webcam at a desk, starts a named session, and watches people approach or face the camera. The interface needs to make camera availability, session state, registration progress, and successful marks easy to read at a glance.

## Capabilities and Constraints

- The phase 3 target is a PySide6 desktop client with a sidebar, camera preview, and adjacent controls.
- The frontend owns webcam capture; a loopback-only FastAPI process owns face detection, recognition, SQLite, and CSV files.
- The frontend sends at most one recognition request at a time, targeting about four frames per second from a worker thread.
- Registration requires at least ten samples and exactly one face in each sample.
- Attendance is stored in SQLite and exported to one CSV file per session. Each person can be marked once per session.
- The app must state when the camera is unavailable, the API cannot be reached, or no people are registered.
- FaceLog does not currently provide authentication, network access, anti-spoofing, packaged installers, or recognition-accuracy guarantees.

## Brand Commitments

Keep the name **FaceLog** and the product's direct, practical language. No logo, color palette, or visual identity is established in the repository.

## Evidence on Hand

- The working product is a Python desktop application using OpenCV DNN face detection, LBPH recognition, SQLite, and per-session CSV exports.
- The current registration, session, and attendance workflows are implemented in the repository. The phase 3 screen layout and error states are defined in `docs/IMPLEMENTATION_PLAN.md`.
- No approved customer imagery or demo face image is available; the interface must not imply that sample people or camera feeds are real.

## Product Principles

- Keep biometric samples and attendance records on the user's computer.
- Make the camera, backend, and session states explicit.
- Treat one attendance mark per person per session as a data rule.
- Recover from camera and backend failures with a clear next step.
