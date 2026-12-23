# Event Hub: SRS

_Generated from approved source baseline e68e73737f and requirement baseline v1. Every statement links to its evidence below._

## Introduction and scope

Event Hub is a feature that enables learners and administrators to work with event hub items in one place, addressing the need for centralized management of learning events and analytics.[^1][^2]

Originally, Event Hub was designed to allow learners to see a list of event hub items filtered by their department and administrators to create, edit, and publish event hub items, with the requirement that published items notify subscribed learners within 5 minutes.[^3][^4][^5]

Later, the Event Hub Analytics feature was introduced to handle analytics items, maintaining similar functionality but with a 15-minute notification window instead of 5 minutes for subscribed learners.[^6][^7][^8][^9]

The implementation includes an API that allows learners to list events and administrators to publish events, with the system ensuring that published items notify subscribed learners within the specified time frame.[^10][^11][^12][^5]

## Users and roles

Administrators can create, edit, and publish Event Hub items, but they cannot publish an item without a title.[^13][^14]

Learners can see a list of Event Hub items filtered by their department, with the list loading in under 2 seconds for 500 items.[^15][^16]

A published Event Hub item notifies subscribed learners within 5 minutes, though Event Hub Analytics items notify within 15 minutes.[^17][^8][^9]

## Access rules

| Role or group | What they see | What they can do | Condition | Status | Sources |
|---|---|---|---|---|---|
| Administrators | Event Hub items | Create, edit, publish | Must have ownership in the department | Implemented | [^18][^5][^4][^3][^19] |
| Learners | Event Hub items filtered by department | Subscribe to items | Must be in the department | Implemented | [^15][^5][^4][^3][^19] |
| Administrators | Event Hub Analytics items | Create, edit, publish | Must have ownership in the department | Implemented | [^6][^7][^8][^19] |
| Learners | Event Hub Analytics items filtered by department | Subscribe to items | Must be in the department | Implemented | [^7][^8][^19] |

Administrators can create, edit, and publish Event Hub items, but only if they own the department. This access is enforced through department-level ownership checks.[^18][^5][^4][^3]

Learners see Event Hub items filtered by their department and can subscribe to items, but only if they belong to that department. This ensures that learners only interact with relevant content.[^15][^5][^4][^3]

Event Hub Analytics items follow the same access rules as regular Event Hub items, with administrators able to create, edit, and publish items, and learners subscribing to items within their department.[^7][^8][^19]

## Use cases

![Use cases](diagrams/c-usecases-e6b9196efd.svg)

_What this diagram is drawn from:_[^5][^4][^3][^14][^19]

Learners can see a list of Event Hub items filtered by their department, subscribe to items, and receive notifications within 5 minutes after an Event Hub item is published.[^5][^4][^3]

Administrators can create, edit, and publish Event Hub items, but must provide a title before publishing.[^5][^4][^3]

## How the feature behaves

Event Hub enables learners and administrators to work with event hub items in one place, with learners able to see a list of items filtered by their department and administrators capable of creating, editing, and publishing items.[^5][^1][^3]

Administrators cannot publish an item without a title, as defined in the acceptance criteria.[^14][^19]

The list of Event Hub items loads in under 2 seconds for 500 items, ensuring responsive performance for learners.[^16][^14]

Event Hub Analytics is a separate feature that follows the same patterns as Event Hub but with its own notification timing and acceptance criteria.[^6][^7][^8][^19]

## Main process

![Main process](diagrams/c-process-6b7f53a8e1.svg)

_What this diagram is drawn from:_[^3][^2][^4][^8][^14][^19][^7]

Event Hub enables administrators to create, edit, and publish items within their department, which are then automatically notified to subscribed learners within 5 minutes.[^3][^4]

Learners can view a list of Event Hub items filtered by their department, with the list loading in under 2 seconds for 500 items.[^4][^16]

When an administrator publishes an Event Hub item, it immediately notifies subscribed learners within 5 minutes, ensuring timely delivery of updates.[^4][^8]

## Quality requirements and limits

Event Hub ensures that administrators can only publish items when they provide a title, as this requirement is explicitly stated in the acceptance criteria and documented in the Event Hub PRD.[^18][^14]

Administrators must be able to create, edit, and publish Event Hub items, which is a core functionality defined in the Event Hub PRD and acceptance criteria.[^3][^14]

Learners can view a list of Event Hub items filtered by their department, a requirement that is consistent across the Event Hub PRD and acceptance criteria.[^3][^14]

A published Event Hub item must notify subscribed learners within 5 minutes, as specified in the Event Hub acceptance criteria and functional requirements.[^17][^14]

The list of Event Hub items loads in under 2 seconds for 500 items, ensuring responsive performance for learners.[^16][^14]

Event Hub Analytics follows similar patterns but has its own notification timing of 15 minutes for published items, as documented in the Event Hub Analytics BRD.[^9][^8]

The Event Hub service interacts with the database through an API gateway, enabling learners to access items via the web portal.[^20][^10]

Event Hub Analytics uses a similar architecture but is isolated from the main Event Hub service, with its own API gateway and database interactions.[^21][^6]

## Requirements

> **Functional requirements** (3)

| ID | Requirement | Acceptance criteria | Sources |
|---|---|---|---|
| MOCK-101-FR-001 | Learners must be able to see a list of Event Hub items filtered by their department. | Administrators shall be able to create, edit and publish Event Hub Analytics items.; A published Event Hub Analytics item must notify subscribed learners within 5 minutes.; the list loads in under 2 seconds for 500 items. | [^15][^5][^4][^7] |
| MOCK-101-FR-002 | Administrators shall be able to create, edit and publish Event Hub items. | – | [^18][^5][^4][^7] |
| MOCK-101-FR-003 | A published Event Hub item must notify subscribed learners within 5 minutes. | – | [^17][^5][^4][^8] |

> **Constraints** (2)

| ID | Requirement | Acceptance criteria | Sources |
|---|---|---|---|
| MOCK-101-CON-001 | Administrators cannot publish an item without a title. | – | [^22][^14][^19] |
| MOCK-101-CON-002 | Only administrators of the owning department may publish items. | – | [^13][^23][^24] |

## Reviewer decisions

- The sources disagree: “A published Event Hub item must notify subscribed learners within 5 minutes.” and “A published Event Hub item must notify subscribed learners within 15 minutes.” (MOCK-101-FR-003, MOCK-101-FR-004): MOCK-101-FR-003 was kept; the other version was rejected.
- Rejected by the reviewer and not part of this specification: MOCK-101-FR-004.

## Open questions

None.

## Open questions

- What is the exact time window for notifications after publishing an event hub item in the production environment?
- What is the exact mechanism for notifying subscribed learners after publishing an Event Hub item?
- What is the exact time frame for notifications after publishing an Event Hub item? The sources mention 5 minutes and 15 minutes, but it's unclear which applies.
- What is the exact time frame for notifications after publishing an Event Hub item?
- What is the exact time interval for notifications after publication?
- What is the exact mechanism for notifying subscribed learners within the specified timeframes?

---

[^1]: D5#2: Event Hub PRD, Goals
[^2]: D2#2: MOCK-107 Event Hub Analytics, Description
[^3]: D5#3: Event Hub PRD, Functional requirements
[^4]: D10#1: Event Hub requirements.pdf, Page 1
[^5]: D1#2: MOCK-101 Event Hub, Description
[^6]: D11#2: Event Hub Analytics FRS, Goals
[^7]: D11#3: Event Hub Analytics FRS, Functional requirements
[^8]: D11#4: Event Hub Analytics FRS, Notifications
[^9]: D9#6: Event Hub Analytics BRD, Notifications
[^10]: D13#2: Learning portal API 1.0, Events / List events
[^11]: D13#3: Learning portal API 1.0, Events / Publish an event
[^12]: D13#4: Learning portal API 1.0, Events / Get an event
[^13]: Requirement MOCK-101-CON-002: Only administrators of the owning department may publish items.
[^14]: D12#1: Event Hub acceptance criteria.docx, Acceptance criteria
[^15]: Requirement MOCK-101-FR-001: Learners must be able to see a list of Event Hub items filtered by their department.
[^16]: D1#3: MOCK-101 Event Hub, Acceptance criteria
[^17]: Requirement MOCK-101-FR-003: A published Event Hub item must notify subscribed learners within 5 minutes.
[^18]: Requirement MOCK-101-FR-002: Administrators shall be able to create, edit and publish Event Hub items.
[^19]: D14#1: Event Hub Analytics acceptance criteria.docx, Acceptance criteria
[^20]: D15#1: Event Hub context diagram.png, Text read from image (read from a scan)
[^21]: D16#1: Event Hub Analytics context diagram.png, Text read from image (read from a scan)
[^22]: Requirement MOCK-101-CON-001: Administrators cannot publish an item without a title.
[^23]: D6#5: Event Hub BRD, Business rules
[^24]: D9#5: Event Hub Analytics BRD, Business rules
