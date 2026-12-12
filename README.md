<div align="center">

# C R O W D P U L S E

### From crowd signals to confident decisions.

An intelligent crowd analytics and decision-support platform for venue operations.
Turn CCTV and video into explainable risk insights, recommended actions, and a live digital twin.

<br />

`VISION` &nbsp; / &nbsp; `RISK` &nbsp; / &nbsp; `RESPONSE`

<br />

[Project](#the-project) &nbsp; · &nbsp;
[Run locally](#run-locally) &nbsp; · &nbsp;
[How the numbers are made](#how-the-numbers-are-made) &nbsp; · &nbsp;
[Known limits](#known-limits)

</div>

---

## The project

CrowdPulse is a crowd analytics and decision-support platform for venue operations. It turns CCTV or uploaded video into zone-level crowd insights, a Dynamic Crowd Risk Score (DCRS), explainable alerts, and recommended actions—so operators get more than a people count.

| OBSERVE | ASSESS | RESPOND |
|:--|:--|:--|
| Detect people in video and measure crowd conditions by zone | Calculate risk and explain alerts using crowd and venue signals | Recommend actions and support what-if exploration and incident reporting |

The dashboard brings the results together in a live venue digital twin. People detection uses YOLO (with an OpenCV HOG fallback) plus dense-crowd counting; actions come from an auditable response playbook, cross-checked by a Gradient Boosting model.

### The decision loop

```mermaid
sequenceDiagram
    participant Video as CCTV or uploaded video
    participant Analytics as Crowd analytics
    participant Risk as Risk and recommendations
    participant Operator as Operations dashboard

    Video->>Analytics: Video frames
    Analytics->>Risk: Zone-level crowd metrics
    Risk->>Operator: Risk score, explanation, and suggested actions
    Operator->>Risk: Review or what-if scenario
```

## Run locally

### Requirements

Install Python, Node.js, and npm. The API uses SQLite by default, so PostgreSQL and Redis are not required for local startup.

### 1. Start the backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
# strongly recommended: accurate YOLO person detector (+ PyTorch)
pip install -r requirements-ml.txt
uvicorn app.main:app --reload --port 8000
```

Without `requirements-ml.txt` the backend falls back to the much weaker OpenCV HOG detector, and every upload result says so.

**Windows PowerShell:** activate the environment with `.\.venv\Scripts\Activate.ps1` instead.

The backend creates its local data directory automatically. Optional settings can go in `backend/.env`; see [`.env.example`](.env.example).

### 2. Start the frontend

Open a second terminal from the repository root:

```bash
cd frontend
npm install
npm run dev
```

The frontend calls the API at `http://localhost:8000` by default. To use another address, set `NEXT_PUBLIC_API_URL` (PowerShell: `$env:NEXT_PUBLIC_API_URL = "http://localhost:8000"`) and delete `frontend/.next` before rebuilding.

On Windows you can also double-click `start_backend.bat` and `start_frontend.bat`.

### Tests

```bash
cd backend
pip install -r requirements-dev.txt
python -m pytest -q
```

Tests use a throwaway database. GitHub Actions runs them, plus a frontend type check and build, on every push.

The dashboard runs at `http://localhost:3000`; the sign-in page is at `http://localhost:3000/login`.

### Demo accounts

The backend seeds these accounts for local walkthroughs:

| Username | Password | Role |
|:--|:--|:--|
| `tsp.operator` | `Operator@TS2026` | Operator |
| `tsp.admin` | `Admin@TS2026` | Admin |
| `stadium.ops` | `Stadium@TS2026` | Operator |

These are demo credentials only. Override them with `DEMO_OPERATOR_PASSWORD`, `DEMO_ADMIN_PASSWORD` and `DEMO_STADIUM_PASSWORD`, or turn them off with `SEED_DEMO_USERS=false`. With `ENVIRONMENT=production` the backend refuses to start on the default `SECRET_KEY` or the published demo passwords. After 5 wrong passwords in 5 minutes, sign-in for that user is paused.

## How the numbers are made

Every value on the dashboard comes from the video or from saved history. Nothing is filled in with demo constants.

| Value | How it is measured |
|:--|:--|
| People in frame | Confirmed tracks seen in this frame, or missed for at most one frame (occlusion), then a 3-frame rolling median to remove one-frame spikes. Large frames are also scanned in overlapping tiles so small, distant people are found (`YOLO_TILING=auto`). |
| Density (people/m²) | People count divided by the area the camera sees of the zone. |
| Walking speed | Movement in pixels converted to metres using each person's own box height (adult ≈ 1.7 m). It is not measured across gaps longer than 1 s. |
| Counter-flow | Share of moving people who have someone within 3 m walking the opposite way. |
| Group cohesion | Share of moving people walking with a neighbour within 1.5 m at a matching speed and direction. |
| Abnormal motion | Share of people moving at running pace (over 2.5 m/s). |
| Risk score (DCRS, 0–100) | Logistic score of the factors above. Speed drop and counter-flow only count once the zone is actually crowded (above about 0.5 people/m²). An empty zone scores Normal, and a zone with no video shows No data. |
| Forecast rise | The zone's measured density trend in the clip, damped over 10 minutes, plus spill-over from zones above 3.5 people/m². A rise that stays below 0.5 people/m² is not counted. |
| Action "match" % | How far the reading is past that action's playbook threshold: 50% means just at the threshold, and it never reaches 100%. Each action shows what triggered it. |
| Hotspot history | Average of the zone's saved risk scores, or "—" until it has some. |

Every alert and every Accept or Dismiss is saved to the database. The audit trail is on the Risk page and at `GET /api/v1/decisions/log`.

## Known limits

- With the HOG fallback, small, seated or partly hidden people are missed, so install `requirements-ml.txt`.
- Camera calibration (homography) isn't done yet, so metres come from person height, which is approximate for very tilted cameras.
- The forecaster is a transparent trend and spill-over model, not a trained deep model.
- The Gradient Boosting model is trained on synthetic samples labelled by the playbook, so it is only a consistency check.
- Login throttling lives in memory. That is fine for a single backend process; multiple workers need Redis.

<div align="center">

---

**CrowdPulse** &nbsp; · &nbsp; FastAPI + Next.js &nbsp; · &nbsp; YOLO + explainable risk scoring

</div>
