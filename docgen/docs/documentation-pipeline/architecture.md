# iGOT documentation pipeline: architecture

This application turns approved sources (Jira, Confluence, files, code, Swagger and Postman) into reviewed documents for each feature of a platform, and publishes the versions that people release.

This folder describes the first vertical, the documentation pipeline. It does not describe the features it documents. The second vertical, Delivery Intelligence, is in [../delivery-intelligence/](../delivery-intelligence/README.md); both together are in [../README.md](../README.md).

| File | Contents | Read it when you want to know |
|---|---|---|
| [requirements.md](requirements.md) | Roles, functional and non-functional requirements, constraints, limits, and where each one is implemented and tested | What it must do |
| [context-diagrams.md](context-diagrams.md) | The system and its neighbours, trust boundaries, and what data leaves the server | What it is connected to |
| [hld.md](hld.md) | Parts, main flows, data, deployment, security, and the main design decisions | How it is built, in general |
| [lld.md](lld.md) | Modules, states, sequences, tables, API, checks, files, settings | How to change it |
| [enterprise-readiness.md](enterprise-readiness.md) | The pilot with a checklist for its approval, the work after it, and the state of real Jira, Confluence and GitHub, scans and company sign-in | What is missing for enterprise use |

## The whole application in one picture

```mermaid
flowchart LR
  subgraph IN["Sources"]
    J["Jira and Confluence"]
    G["Code on GitHub"]
    S["Files, Swagger, Postman"]
  end
  subgraph APP["iGOT documentation pipeline"]
    P["19 steps with 5 approval gates"]
    M["Models with a check of every answer"]
    X["GAP analysis and Playwright, optional"]
    D["Documents with versions"]
    P --> M
    P --> D
    X --> D
  end
  subgraph OUT["Where readers find them"]
    T["Docs site of the project"]
    U["Public site"]
    C["Confluence"]
    R["Pull request in the docs repository"]
  end
  IN --> P
  D --> T
  D --> U
  D --> C
  D --> R
```

## Requirement runs (Requirement Intelligence)

The same engine runs a second kind of run, *requirements*, for the product team (`PipelineRun.kind`, migration 0042). It needs no code: steps 11 and 12 are passed over, and the 17 remaining steps are shown as 11 stages (`app/pipeline/stages.py`, `_REQUIREMENT_STAGES`). Between *Consolidate the requirements* (step 9) and *Approve the requirements* (step 10) people record the answers to the open questions (*Clarify open questions*, `app/requirements/clarify.py`, migration 0043); no model is asked there.

```mermaid
flowchart LR
  I["Inputs: meetings, Word and PDF,<br/>Confluence, Jira"] --> A["Approve the inputs<br/>(gate)"] --> R["Read and consolidate:<br/>requirements, contradictions,<br/>open questions"]
  R --> C["Clarify open questions:<br/>answer, who, when, how;<br/>may add a requirement"]
  C --> B["Approve the requirements<br/>(gate): baseline"]
  B --> W["Write BRD, PRD, FRS<br/>and check them"] --> S["Sign off (gate)"] --> H["Hand over: backlog proposal<br/>in the Decision register"]
  C -. "answers kept when step 9 runs again" .-> R
```

What changed after a discussion (reworded or added requirements, answered questions, decided contradictions) is marked in the documents and listed above them from the run's records (`frontend/src/components/DiscussionLog.tsx`), so documents written before also show it.

## Five ideas behind the design

1. **People approve, the app prepares.** Sources, requirements, the analysis, documents and publication each have a gate.
2. **Later steps read only what was approved.** An approved baseline is a frozen copy with a fingerprint, and code is read at a pinned commit.
3. **No statement without a source.** Every answer of a model is checked before it is stored. What no source says is marked as not stated.
4. **Nothing is lost.** Each change of a step is saved at once. After a restart, finished work is kept and the interrupted step can be run again.
5. **Readers never see drafts.** The public site is a separate folder of plain files, with no way back into the app.

## How these files were made

They were written from the code, its settings and its tests, as of 17 December 2026. No approved requirement document for this application exists, so the requirements are **derived from what it does**. A product owner should confirm them before they are used as a contract.

When the code changes, change the file that describes it in the same pull request. The words used for roles, steps and states are the same as in `backend/app/pipeline/stages.py`, `backend/app/pipeline/engine.py` and `backend/app/roles.py`.

Guides for users are elsewhere: [what it can do](../../frontend/src/guide/what-it-can-do.md), [how to use it](../../frontend/src/guide/how-to-use.md), [deployment](../../frontend/src/guide/deployment.md).
