"""Mock code repositories and docs repository, for trying steps 11-19 without GitHub.

mock-org/event-service is a small Express API, mock-org/igot-portal a React front end. Their code is written so
the pipeline has something real to find: two endpoints the Postman collection covers, two it does not, a
notification delay that disagrees with the approved requirement, and a front end that calls the API.

`simulate_change()` (only reachable when mock integrations are on) moves the develop branches forward and edits
a Confluence page, so step 19 has changes to detect: one relevant code change, one irrelevant one, one relevant
requirement change and one Jira update that does not touch cited text.
"""
from __future__ import annotations

import hashlib
import json

STATE: dict = {"tick": 0, "prs": {}, "refs": {}, "commits": {}}

EVENT_SERVICE = {
    "package.json": json.dumps({"name": "event-service", "dependencies": {"express": "^4.19.2", "mongoose": "^8.4.0"}}, indent=2),
    "README.md": "# event-service\n\nBackend for Event Hub: lists, publishes and removes events.\n",
    "src/app.js": """const express = require('express');
const app = express();
app.use(express.json());
app.use('/api/events', require('./routes/events'));
module.exports = app;
""",
    "src/routes/events.js": """const router = require('express').Router();
const Event = require('../models/event');
const { requireRole } = require('../middleware/auth');
const { queueNotification } = require('../services/notify');

// List events, optionally filtered by the learner's department.
router.get('/', async (req, res) => {
  const filter = req.query.dept ? { dept: req.query.dept } : {};
  const events = await Event.find(filter).limit(500);
  res.json(events);
});

// Publish an event. Only department administrators may publish.
router.post('/publish', requireRole('dept_admin'), async (req, res) => {
  if (!req.body.title) {
    return res.status(400).json({ error: 'title is required' });
  }
  const event = await Event.create({ ...req.body, status: 'published', publishedAt: new Date() });
  await queueNotification(event);
  res.status(201).json(event);
});

router.get('/:id', async (req, res) => {
  const event = await Event.findById(req.params.id);
  if (!event) return res.status(404).json({ error: 'not found' });
  res.json(event);
});

router.delete('/:id', requireRole('dept_admin'), async (req, res) => {
  await Event.findByIdAndDelete(req.params.id);
  res.status(204).end();
});

module.exports = router;
""",
    "src/models/event.js": """const mongoose = require('mongoose');

const EventSchema = new mongoose.Schema({
  title: { type: String, required: true },
  dept: { type: String, index: true },
  status: { type: String, enum: ['draft', 'published'], default: 'draft' },
  publishedAt: Date,
});

module.exports = mongoose.model('Event', EventSchema);
""",
    "src/services/notify.js": """// Subscribers are notified by a background job.
const NOTIFY_DELAY_MS = 15 * 60 * 1000; // notifications are sent within 15 minutes of publishing

async function queueNotification(event) {
  return jobs.schedule('notify-subscribers', { eventId: event.id }, { delay: NOTIFY_DELAY_MS });
}

module.exports = { queueNotification };
""",
    "src/middleware/auth.js": """function requireRole(role) {
  return (req, res, next) => (req.user && req.user.roles.includes(role) ? next() : res.status(403).end());
}
module.exports = { requireRole };
""",
}

EVENT_SERVICE_TICK1 = {
    "src/routes/events.js": EVENT_SERVICE["src/routes/events.js"].replace(
        "module.exports = router;",
        """// Archive an event instead of deleting it.
router.patch('/:id/archive', requireRole('dept_admin'), async (req, res) => {
  const event = await Event.findByIdAndUpdate(req.params.id, { status: 'archived' }, { new: true });
  res.json(event);
});

module.exports = router;"""),
}

PORTAL = {
    "package.json": json.dumps({"name": "igot-portal", "dependencies": {"react": "^18.3.1", "axios": "^1.7.2"}}, indent=2),
    "README.md": "# igot-portal\n\nLearner and administrator web portal.\n",
    "src/api/client.js": """import axios from 'axios';
export const api = axios.create({ baseURL: process.env.API_URL });
""",
    "src/pages/EventHub.jsx": """import { api } from '../api/client';

export async function loadEvents(dept) {
  const res = await api.get('/api/events', { params: { dept } });
  return res.data;
}

export async function publishEvent(event) {
  // Administrators publish from the Event Hub page.
  return api.post('/api/events/publish', event);
}
""",
    "src/pages/AiTutor.jsx": """import { api } from '../api/client';

export async function startTutorSession(topic) {
  return api.post('/api/tutor/sessions', { topic });
}
""",
}

PORTAL_TICK1 = {"README.md": PORTAL["README.md"] + "\nRun `npm start` to develop locally.\n"}

GENERIC = {
    "README.md": "# service\n\nMock service without feature code.\n",
    "app/main.py": """from fastapi import FastAPI

app = FastAPI()


@app.get("/health")
def health():
    return {"ok": True}
""",
}

DOCS_FILES = {
    "features/event-hub/overview.md": "# Event Hub\n\nEvent Hub lets learners see events from their department.\n",
    "features/event-hub/srs.md": "# Event Hub SRS\n\n## Requirements\n\n- Learners see a list of events.\n- Administrators publish events.\n",
    "features/event-hub/hld.md": "# Event Hub HLD\n\nThe portal calls the event service.\n",
    "features/event-hub/api.md": "# Event Hub API\n\n| Method | Path |\n|---|---|\n| GET | /api/events |\n",
    "features/ai-tutor/overview.md": "# AI Tutor\n\nAI Tutor answers learner questions.\n",
    "features/ai-tutor/user-manual.md": "# AI Tutor user manual\n\nOpen AI Tutor from the home page.\n",
}


def sha(*parts) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()


def files_for(repo: str, tick: int) -> dict[str, str]:
    if repo.endswith("/event-service"):
        return {**EVENT_SERVICE, **(EVENT_SERVICE_TICK1 if tick >= 1 else {})}
    if repo.endswith("/igot-portal"):
        return {**PORTAL, **(PORTAL_TICK1 if tick >= 1 else {})}
    if repo.endswith("/igot-docs"):
        return dict(DOCS_FILES)
    return dict(GENERIC)


def changed_at_tick1(repo: str) -> list[str]:
    if repo.endswith("/event-service"):
        return list(EVENT_SERVICE_TICK1)
    if repo.endswith("/igot-portal"):
        return list(PORTAL_TICK1)
    return []


def simulate_change() -> dict:
    STATE["tick"] = 1
    return {"tick": 1, "changed": [
        "mock-org/event-service develop: new PATCH /api/events/{id}/archive endpoint in src/routes/events.js",
        "mock-org/igot-portal develop: README edited only",
        "Confluence page 91011 (Event Hub PRD): notification time changed to 10 minutes, version 4",
        "Jira MOCK-103 (AI Tutor): updated date changed, cited text unchanged",
    ]}


def reset() -> None:
    STATE.update(tick=0, prs={}, refs={}, commits={})
