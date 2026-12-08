# FindIt — AI Campus Lost & Found

FindIt is an AI-powered campus Lost & Found platform built with FastAPI, Firebase, Google ADK, and Gemini, designed from 11 Google Stitch screens and deployed on Vercel.

---

## Problem-to-Feature Mapping

| Campus Problem | FindIt Feature |
|---|---|
| Manual lost & found forms are slow and inconsistent | **IntakeAgent** extracts category, color, brand, and visible text from a photo |
| Students miss matches across buildings and days | **MatchingAgent** scores description/image (60%), time (20%), and location (20%) to surface top 3 matches |
| Public listings leak private details or invite false claims | **VerificationAgent** generates 3 questions from the finder's hidden details (`private_details`) and grades answers (max 3 attempts) |
| Honest owners sometimes forget small details | Optional **proof photo**: Gemini vision compares it with the finder's photo; a strong match (≥80% confidence) can make up for one missed answer. The photo is never stored |
| AI outages should not lose reports | If Gemini is unavailable, a deterministic 60/20/20 rule-based matcher takes over; verification returns `503` without using up an attempt |
| Owners don't know when an item is found or how to pick it up | **NotificationAgent** + **Handover** scheduling with pickup location, time slot, and confirmation code |
| Staff need oversight without exposing private clues | **Admin Dashboard** (role-protected `403`) with recovery metrics, status updates, and agent activity logs |

---

## Architecture

```mermaid
flowchart LR
    U["Browser (Stitch UI + Firebase Auth)"] -->|HTTPS + Bearer ID Token| V["Vercel Python Runtime (FastAPI)"]
    V --> Auth["Firebase Admin Auth (401/403)"]
    V --> GCS["Firebase Cloud Storage (Validated Photos)"]
    V --> FS["Cloud Firestore (Backend-Only, Rules Deny Client)"]
    V --> Coord["Google ADK Coordinator"]
    Coord --> IA["IntakeAgent (Gemini)"]
    Coord --> MA["MatchingAgent (Gemini)"]
    Coord --> VA["VerificationAgent (Gemini)"]
    Coord --> NA["NotificationAgent (Firestore)"]
```

---

## Google Services Used

| Service | Role in FindIt |
|---|---|
| **Gemini (`gemini-2.5-flash`)** | Vision + text reasoning for intake, matching, and verification |
| **Google ADK (`google-adk`)** | Multi-agent orchestration (`Coordinator`, `IntakeAgent`, `MatchingAgent`, `VerificationAgent`, `NotificationAgent`) |
| **Firebase Authentication** | Google Sign-In + Email/Password; ID tokens verified on every `/api/*` route |
| **Cloud Firestore** | Persistent backend-only storage (`users`, `items`, `private_details`, `matches`, `verifications`, `handovers`, `notifications`, `agent_logs`) |
| **Firebase Cloud Storage** | Private item photo storage (JPEG/PNG/WebP, max 5 MB), served through the backend at `/media/...` |
| **Google Stitch** | UI/UX source of truth across 11 screens and `findit_design_system.md` |
| **Antigravity** | AI-assisted full-stack implementation and verification |

---

## Local Setup

1. **Create a virtual environment & install dependencies:**
   ```powershell
   python -m venv venv
   .\venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
2. **Configure environment variables:**
   Copy `.env.example` to `.env` and fill in:
   - `GEMINI_API_KEY`
   - `FIREBASE_SERVICE_ACCOUNT_JSON` (single-line JSON string, never committed)
   - `ADMIN_EMAILS` (comma-separated admin emails)
   - Public Firebase web config (`FIREBASE_API_KEY`, `FIREBASE_AUTH_DOMAIN`, `FIREBASE_PROJECT_ID`, `FIREBASE_STORAGE_BUCKET`, `FIREBASE_MESSAGING_SENDER_ID`, `FIREBASE_APP_ID`)
   - Optional `GOOGLE_MAPS_API_KEY` (campus building dropdown works without it)
3. **Run the server locally:**
   ```powershell
   .\venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
   ```
4. **(Optional) Seed demo data:**
   ```powershell
   .\venv\Scripts\python.exe scripts\seed_demo.py
   ```

---

## Running Tests

All 32 tests mock Gemini and Firebase so they run fast and offline (API flows, agent logic, proof photo, AI-outage fallbacks, page rendering):
```powershell
.\venv\Scripts\python.exe -m pytest -v
```

---

## Deploying to Vercel

1. Push the repository (single `main` branch, under 10 MB) to GitHub.
2. Import the repository in **Vercel**.
3. Vercel automatically detects `api/index.py` and `vercel.json`.
4. Add all variables from `.env.example` in **Vercel Project Settings → Environment Variables**.
5. Deploy! Add your Vercel domain to **Firebase Console → Authentication → Settings → Authorized domains**.
6. Deploy `firestore.rules` (`allow read, write: if false;`) to your Firebase project.

---

## Security & Accessibility

- **Zero direct client DB access:** `firestore.rules` denies all client reads/writes; every `/api/*` route verifies the Firebase ID token (`401` missing/invalid, `403` non-admin).
- **Private details isolation:** `private_details` (finder's hidden details and owner's private clues) is stored in a backend-only collection and never returned by any API endpoint.
- **Upload & rate limits:** Photos are validated by MIME type and byte size before Cloud Storage upload; the bucket stays private and only app-generated paths can be served; item `photo_url` values are restricted to FindIt-hosted images; endpoints are rate-limited.
- **Resilience:** Every Gemini call is wrapped so an AI failure never turns into a `500` after a report is saved.
- **Accessibility:** Semantic HTML landmarks, `aria-live="polite"` status regions, keyboard focus rings, `44px` minimum tap targets, and `4.5:1+` WCAG AA contrast tokens.
