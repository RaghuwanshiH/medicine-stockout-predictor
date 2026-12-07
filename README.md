# MediStock — Medicine Stockout Predictor for Rural Clinics

**MediStock** is a lightweight, mobile-friendly web application built with **Python Flask, HTML, CSS, and JavaScript** to help **ASHA workers** and rural health clinics prevent medicine stockouts and reduce medicine wastage.

---

## Problem
Rural health sub-centres and primary clinics often rely on paper registers to track essential medicines like ORS, Paracetamol, Iron-Folic Acid (IFA), and antibiotics. Because consumption rates vary day to day, workers frequently discover too late that a life-saving medicine has run out or quietly expired on the shelf.

## Solution
MediStock turns simple daily counts into clear, color-coded early warnings:
- Automatically calculates **`Days Left = Stock / Daily Use`** for every medicine.
- Flags critical medicines in **Red** and raises an **Auto Alert when Days Left < 7 days**, giving clinic staff time to reorder before running out.
- Highlights medicines expiring within **30 days** in **Yellow** so older stock is used first or replaced safely.
- Uses **big touch-friendly buttons**, clear **Red / Yellow / Green** indicators, and one-tap **-1 Day Use** and **+ Restock** actions designed for mobile phones used by ASHA workers.

---

## Features
1. **Dashboard Summary Cards** — Live counts for **Total Medicines**, **Low Stock (< 7 days)**, **Out of Stock**, and **Expiring Soon (<= 30 days)** (tap any card to filter the table).
2. **Medicine Stock Table** — Displays **Name**, **Stock**, **Daily Use**, **Days Left (`Stock / Daily Use`)**, **Status (`Green / Yellow / Red`)**, **Expiry Date**, and quick action buttons.
3. **Auto Alert (< 7 Days Left)** — Prominent red banner listing every medicine at risk of running out in under 7 days.
4. **Add New Medicine Form** — Easy form with a live **Days Left** preview before saving.
5. **30-Day Expiry Alert** — Dedicated warning banner and row badge for medicines expiring within 30 days (or already expired).
6. **Search Bar & Status Filters** — Instant search by medicine name plus one-tap `All`, `Red — Danger`, `Yellow — Warning`, and `Green — Safe` filters.

---

## Project Structure
```text
medistock/
├── app.py                # Flask backend, SQLite storage, and prediction logic
├── templates/
│   └── index.html        # Mobile-friendly dashboard & interactive JS
├── static/
│   └── style.css         # High-contrast, big-button responsive styling
├── tests/
│   └── test_app.py       # Automated pytest suite
├── requirements.txt      # Python dependencies
├── Dockerfile            # Container configuration for Google Cloud Run
└── README.md
```

---

## How to Run Locally

1. **Create and activate a virtual environment** (recommended):
   ```bash
   python -m venv venv
   # Windows PowerShell:
   .\venv\Scripts\Activate.ps1
   # macOS / Linux:
   source venv/bin/activate
   ```

2. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

3. **Start the Flask server**:
   ```bash
   python app.py
   ```

4. Open your browser to `http://localhost:8080`.

---

## Running Tests
```bash
pytest -v
```

---

## Deploying to Google Cloud Run
The included `Dockerfile` listens on `$PORT` (default `8080`) using `gunicorn`:

```bash
gcloud run deploy medistock \
  --source . \
  --platform managed \
  --region asia-south1 \
  --allow-unauthenticated
```
