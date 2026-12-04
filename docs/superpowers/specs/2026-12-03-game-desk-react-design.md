# Game Desk React UI design · 2026-12-03

## Intent

Replace the current tall Streamlit presentation with a desktop-first, one-screen trading workspace. The user chose React plus a Python API, asked for Apple-style craft and Bloomberg-like information density, and specified exactly two top-level views: **Game Desk** (monitoring and scenario simulation together) and **Research & Review** (RAG).

## Screen and interaction

- The page itself stays within the desktop viewport; long research evidence may scroll inside its own panel. At narrow widths, panels can stack and scroll so controls remain usable rather than clipping.
- A compact top bar holds the product name, two-view switch and Bridge status. Game Desk presents score, game identity, period/clock, offense and replay controls in one strip.
- The main Game Desk grid keeps five Trader weights, team/horizon, reason and hypothetical spread beside current baseline/scenario outcomes and two compact distributions. The forecast path count, compute time/status, uncertainty warning and achieved rates remain visible.
- Manual replay and 1× playback continue to use confirmed possession starts. Draft controls do not change the active scenario until **Run comparison**; baseline/scenario still use one start, model and seed.
- Research & Review provides source-filtered local keyword/semantic retrieval, explicit opt-in generation with citations (OpenAI credits), and the source passage/original document. Historical evidence remains marked retrospective.
- Visual style uses system typography, a deep neutral surface, thin borders, restrained amber/blue data accents, aligned numerals, and small, high-contrast controls. The design borrows density and polish without using Apple or Bloomberg logos.

## Architecture

- `web/game-desk/` contains a Vite/React app. It reads only same-origin `/api/*` endpoints and contains no AWS or OpenAI credentials.
- `scripts/game_monitor/web_api.py` serves the built app on localhost and reuses the existing accepted replay cache, confirmed-start request builder, S3/HTTP EMR client and RAG functions. The UI needs no new model or warehouse. A replacement EMR Step was submitted on the cluster the user created because the previous cluster had terminated.
- The API validates scenario input, generates request IDs, and returns only responses belonging to the requested forecast. The RAG search endpoint is free of OpenAI generation; the separate answer action makes paid generation explicit.
- Existing Streamlit code remains available during migration. The current EMR bridge is reused for local testing, so only one interactive client should send requests at a time.

## Verification

- Offline API tests cover game snapshot, scenario validation, forecast ownership, and RAG separation from generation.
- Build the React app, launch the localhost API, and check both views at 1366×768 and 1280×720. Narrow layouts stack panels and allow scrolling.
- The live browser smoke verifies 500 baseline paths and 500 paths on each side after a Trader comparison through the user-created replacement cluster. No claim of the 1× 178/222 timing gate follows from this UI work.
