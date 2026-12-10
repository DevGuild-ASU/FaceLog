---
version: 1
slug: "src-frontend-main-window-py"
primary_target: "src/frontend/main_window.py"
related_targets: []
---

## Surface

Native desktop app · Operate.

## Audience and task

A teacher at a laptop on a classroom desk. Register students, run attendance, review session history, export session CSV, and rename or remove people. The visible proof is a recognized student appearing once in the live class register and in the saved session export.

## Constraints

FaceLog remains local and offline. PySide6 owns the interface and camera preview; the loopback API owns face processing and SQLite. Phase 3 covers attendance and registration. Phase 4 adds history and people management. Show clear camera, service, and empty-roster states. All demonstration content is labelled synthetic and never written as a student record.

## Direction contract

THESIS: FaceLog turns each recognition into one visible mark on a class register; it refuses anonymous summary cards that hide the names behind attendance.

OWN-WORLD: Blue register stock, pale blue heading bands, deep navy page binding and text, thin ruled columns, explicit green attendance words, and one amber check stamp. Use a readable workhorse sans face. Controls keep the register’s clear outlines, square corners, and generous click areas.

STORY: The teacher sees the camera and the class list together, starts a named session, and sees each recognized student marked once. Registration uses the same clear roll-call language while collecting ten single-face samples with visible progress and recovery messages. History and people views inherit the same ruled ledger.

FIRST VIEWPORT: Match `.impeccable/mocks/class-register.png` at 1586×992. A dark blue title strip spans the top; a 13% navy navigation rail holds Register and Attendance; a tall camera field takes the left 42% of the work area; the right side holds an amber session state and Stop session above a broad Name/Status register. Label the synthetic camera placeholder. Mark the present row with amber and green while the waiting row stays white.

FORM: The Class Register, the top-ranked grounded candidate; direction seed `7f19f75d`.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
