# CopyCheck
Peer-copy detection for typed assignments (PDF / DOCX / ZIP).

## Run
Backend (port 8000):
    cd backend && python -m venv .venv && source .venv/bin/activate
    pip install -r requirements.txt
    uvicorn main:app --reload

Frontend (port 5173, proxies /api to 8000):
    cd frontend && npm install && npm run dev

Open http://localhost:5173 and click "Load sample data".

Tunable thresholds sit at the top of backend/main.py (PAGE_MATCH, IMG_DIST, FLAG_TEXT).
Results are held in memory; restarting the server clears them.
