- d03b caption: 'Changing the scope of Sprint 1' -> Sprint 3
- d30-import-more item 4: Conflicts = rows changed in the hub after the preview, not applied
- FINDING: Plan > Estimation > Edit estimates: at 1280px the Save/Undo of a changed row are cut off (table scrolls sideways)
- FINDING: narrow dropdowns cut text: 'in this projec' (similar items), Parent 'epic: DDMD-', Sprint 'Sprint 3 (act', effort category 'developmen'
FINDING: Delivery forecast headline 'likely done …' is green while the health pill says RED
FINDING: Import upload: placeholder 'Name of the source (default: fi' is cut
FINDING: Add a connector form labels are raw setting names: 'repo *', 'job *', 'weeks_ahead', 'component *'
d29-connectors-more: swap items (1 = HR connector every day, 2 = Jenkins by hand) and renumber the marks to match
FINDING: Import > Sources lists the connectors (Code quality, Deployments, HR, Jenkins) as 'not mapped' / ID 'none' in warning colour
FINDING: Leave kind from the HR system shows 'Vacation' while manual leave shows 'vacation'
FINDING: DevOps and release > Deployments lists ~70 rows with no paging (other long tables page at 10)
FINDING: Release readiness > Security gate shows Needed '0%' for a count of findings (result 2)
FINDING: Meetings list says '1 decisions · 1 risks' (plural for one)
FINDING (bug): Meetings 'Ask the local model' titles are copied from the prompt examples ('Ben will add tests', 'Anya to check with the client'); owner 'demo.q:qa' left unassigned
d29-finance item 3: add '(shown only when some effort has no rate; not in the picture)'
FINDING: Finance rate form placeholder 'Cost per' is cut ('Cost per h')
FINDING: Platform > Delivery plans: the plans table scrolls sideways (only 8 modules visible); 'May use' lists copilot and knowledge, which are not built (Phase 6)
FINDING: report 'summary in words' passed the number check but says 'effort 28 h is less than the estimate 158 h for the work done' while 0 items are done: numbers are checked, meaning is not
FINDING: Assistant status forecast (Q4 2026: 126 h, 25 h per sprint, likely 2027-05-02) differs from Overview > Delivery forecast (134 h, 59 h per sprint, likely 21 Feb 2027)
assistant.md step 1: the sign-in page button is 'Ask the assistant', not 'Ask'
FINDING: a running pipeline step (e.g. step 13 writing) has no Stop button; the only way to stop it is to restart the backend
FINDING: approving Gate C starts step 13 at once with the project model; there is no chance to choose a faster model first
FINDING: Gate B FR-001 merges sentences from 'Event Hub Analytics' sources (suggested by title, left ticked) — the guide's advice to untick them matters
FINDING: step 1 readiness check with "All models" loads all 5 local models in parallel; on this 30 GB machine this likely caused the hang/reboot
DONE text: step 1 readiness hint, step 3 (All/Recommended/Choose), step 4 Discover sources + paragraph, step 7 rewritten
FINDING: step 1 'No model passed... Start Ollama and pull a model' shown when the model is reachable but fails the grounding probe (qwen3:4b, 203 s): misleading
FINDING (quality): SRS of Event Hub says 'Event Hub Analytics ... 15-minute notification window' although Gate B decided MOCK-101-FR-003 (5 minutes) is correct — writing does not respect the conflict decision when the other source stays included
FINDING: SRS editor lists the section 'Open questions' twice (both with the eye icon)
FINDING: step 6, feature on 'Uploaded files only': the 'Add documents' placeholder still says 'Confluence page links, or Jira keys or links' although Jira and Confluence are not read
FINDING (OCR): scan text 'from 08:00 to 20:00' read as 'from08:00to20:00' (spaces around times lost)
