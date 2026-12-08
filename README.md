# MediStock — Rural Medicine Stockout & Supply Intelligence Platform

MediStock is an AI-powered supply-chain decision intelligence platform built to solve "The Last-Mile Healthcare Crisis: Preventing Essential Medicine Stockouts Before They Happen" for rural clinics, PHCs, Sub-Centres, and ASHA workers.

**Live Demo:** https://medicine-stockout-predictor.onrender.com

*Note: All clinic inventory, consumption, transfer, and procurement data in MediStock is simulated for decision support only. No physical intervention is performed.*

---

## Problem Statement Alignment

| Challenge Requirement | MediStock Feature | Implementing Files |
| --- | --- | --- |
| Predict essential medicine stockouts before they happen | Feature 1: Predictive Stockout Intelligence (Days Left, 4/7/14-day risk chart, projected stockout date, < 7-day red alerts) | services/predictions.py, templates/predictions.html |
| Reduce medicine wastage and expired stock dispensing | Feature 2: Medicine Expiry Intelligence (FEFO ranking, 30-day & expired badges, wastage estimation) | services/expiry.py, templates/inventory.html |
| Identify surplus inventory and recommend redistribution | Feature 3: Smart Resource Redistribution (surplus formula, expiry + distance ranking, atomic SQLite transfer approval) | services/redistribution.py, templates/redistribution.html |
| Plan timely supplier replenishment across lead times | Feature 4: Intelligent Procurement Planning (lead-time + 7-day safety stock, pack rounding, cost calculation) | services/procurement.py, templates/procurement.html |
| Provide explainable AI guidance for clinic staff | Feature 5: AI Decision Intelligence (3 live recommendation cards with reason, impact, confidence) | services/insights.py, templates/dashboard.html |
| Secure, accessible, fast rural clinic operation | Security hardening, WCAG AA accessibility, single-query SQLite efficiency | security.py, validators.py, db.py, static/style.css |

---

## Problem
In rural healthcare networks, an ASHA worker, Sub-Centre, or Primary Health Centre (PHC) often tracks essential medicines such as ORS, Paracetamol, IFA, and antibiotics on paper registers. Without predictive visibility across nearby facilities, one clinic runs out of stock while another clinic a few kilometres away holds surplus inventory that expires unused.

## Solution
MediStock transforms daily stock and consumption numbers into an automated supply-chain early-warning system to prevent before they happen:
- Predicts exact depletion windows (`Days Left = Stock / Daily Use`) across all facilities.
- Surfaces surplus inventory and recommends safe inter-facility redistribution prioritized by earliest expiry and shortest distance.
- Calculates pack-rounded procurement orders accounting for supplier lead times and safety buffers.
- Presents explainable AI recommendations in a high-contrast, mobile-friendly interface designed for slow rural connections.

---

## Core Features

### Feature 1 — Predictive Stockout Intelligence
- **Formula:** Days Left = Stock / Daily Use. If Stock is 0, Days Left = 0. If Daily Use is 0, Days Left = 999.
- **Status Thresholds:** RED - Danger if Days Left < 7 or Stock = 0 (or already expired); YELLOW - Warning if Days Left is 7 to 14 or expiring within 30 days; GREEN - Safe otherwise.
- **Example:** Facility A holds 5 units of Medicine X with a daily use of 1.25 units/day, giving 5 / 1.25 = 4 days left (RED - Danger) and an automatic red alert banner.

### Feature 2 — Medicine Expiry Intelligence
- **Formula:** Wastage Units = max(0, Stock - Daily Use x Days to Expiry).
- **FEFO & Badges:** Automatically marks earliest-expiring usable batches as "Use First" (FEFO), flags "Expiring within 30 days", flags "Already Expired", and recommends "Use first (FEFO)", "Transfer out surplus", or "Discard safely".
- **Example:** Facility B has 100 units of Medicine X at 2.5 units/day expiring in 25 days. Expected consumption before expiry is 62.5 units, so 37.5 units would expire unused without redistribution.

### Feature 3 — Smart Resource Redistribution
- **Formula:** Surplus = Stock - Daily Use x (Lead Time + Safety Days), where Lead Time = 3 and Safety Days = 7.
- **Transfer Rule:** When a facility has Days Left < 7 and another facility holds the same medicine with Days Left > 30 and Stock > 50, MediStock proposes transferring 50% of the donor's surplus rounded up to PACK_SIZE (50), capped by available surplus and stock. Donors are ranked by earliest expiry first, then shortest road distance.
- **Example:** Facility B holds 100 units of Medicine X (40 days left, surplus = 100 - 2.5 x 10 = 75 units, expires in 25 days) and is 18 km from Facility A (4 days left). MediStock proposes transferring 50 units of Medicine X from Facility B to Facility A. Approving updates both facilities atomically in one SQLite transaction.

### Feature 4 — Intelligent Procurement Planning
- **Formula:** Reorder Quantity = Daily Use x Lead Time + Safety Stock - Current Stock, where Safety Stock = Daily Use x 7, floored at 0 and rounded up to PACK_SIZE (50).
- **Example:** Facility B holds 10 units of Medicine Y with daily use 20/day and lead time 3 days: 20 x 3 + 20 x 7 - 10 = 190, rounded up to 200 units.

### Feature 5 — AI Decision Intelligence
- Computes three live explainable cards from the current database state (Prevent Stockout, Redistribute Resources, and Procurement Suggestion), each displaying a plain-English Reason, Impact, Confidence rating (High/Medium/Low) with derivation explanation, and affected facilities.

---

## Demo Data and Expected Results
- **Facilities:** Facility A, Facility B (18 km from A), Facility C (32 km from A, 25 km from B).
- **Seeded Medicines:** Medicine X, Medicine Y, Medicine Z, ORS (out of stock at Facility A), Paracetamol, Iron-Folic Acid (IFA, expiring within 30 days), Amoxicillin (antibiotic, expired sample), and Vitamin A (daily use 0, Days Left = 999).
- **Expected Outputs Computed Live:**
  1. Facility A will run out of Medicine X in 4 days.
  2. Facility B has ~40 days of Medicine X with stock expiring in 25 days; proposal: Transfer 50 units of Medicine X from Facility B to Facility A.
  3. Procurement: Order 200 units of Medicine Y at Facility B, Lead Time 3 days.

---

## Tech Stack
- Backend: Python 3, Flask, SQLite (WAL mode, parameterized queries)
- Frontend: Semantic HTML5, pure CSS3 (responsive cards & CSS bar charts), vanilla JavaScript (no external CDNs)
- Deployment: Gunicorn, Render

---

## Project Structure
- app.py — Flask application factory (create_app) and server entry point
- config.py — Domain constants, validation bounds, and distance matrix
- db.py — SQLite connection lifecycle, indexes, and idempotent demo seeding
- validators.py — Input validation and sort-column whitelisting
- security.py — CSRF protection, CSP/security headers, rate limiting, and safe error handlers
- routes.py — Page routes and POST action endpoints
- services/predictions.py — Feature 1 pure calculations
- services/expiry.py — Feature 2 pure calculations
- services/redistribution.py — Feature 3 pure calculations
- services/procurement.py — Feature 4 pure calculations
- services/insights.py — Feature 5 pure explainable recommendations
- templates/ — base.html plus dashboard, inventory, predictions, redistribution, procurement, reports, settings, 404, 500
- static/ — style.css and app.js
- tests/ — Python unittest suite (predictions, expiry, redistribution, procurement, validators, routes, security)

---

## Security
- Parameterized SQL queries only (? placeholders) with zero string interpolation.
- Session-bound CSRF tokens validated on every POST using hmac.compare_digest.
- Strict Content-Security-Policy (default-src 'self', no inline scripts/styles), X-Frame-Options: DENY, X-Content-Type-Options: nosniff, Referrer-Policy: no-referrer.
- Input validation on all names, numbers, dates, facilities, and settings; in-memory POST rate limiting; custom error handlers without stack traces. See SECURITY.md for details.

---

## Testing
- Run the full unittest suite with: python -m unittest discover tests -v
- Covers prediction math and status thresholds, expiry and wastage estimates, redistribution constraints and priority ordering, procurement rounding, input validation and SQLi pattern rejection, route/CSRF/atomic transaction integration tests, and static security scans.

---

## How to Run Locally
1. Clone the repository and open the medistock directory.
2. Create a Python virtual environment and activate it.
3. Install dependencies using: pip install -r requirements.txt
4. Start the server using: python app.py
5. Open http://127.0.0.1:5000 in your browser.

---

## Deploy on Render
1. Push the repository to GitHub (Procfile and requirements.txt are included).
2. Create a Web Service on Render connected to the repository.
3. Set Build Command to: pip install -r requirements.txt
4. Set Start Command to: gunicorn app:app
5. Add an environment variable SECRET_KEY with a strong random secret value.

---

## Who Is It For
- ASHA workers managing village medicine kits
- Rural Sub-Centres and Primary Health Centres (PHCs)
- Rural pharmacists and supply-chain managers
- District Health Officers overseeing inter-clinic redistribution

---

## Future Scope
1. ML demand forecasting incorporating seasonal disease patterns (monsoon diarrhea, vector-borne peaks).
2. SMS and WhatsApp alerts for low-connectivity ASHA workers when Days Left drops below 7.
3. Multi-clinic district dashboard with regional heatmaps and warehouse batch tracking.
4. GPS-based routing to optimize ambulance or courier dispatch across rural roads.
