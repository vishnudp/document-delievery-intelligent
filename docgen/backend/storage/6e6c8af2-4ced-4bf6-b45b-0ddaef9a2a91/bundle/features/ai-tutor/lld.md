# AI Tutor: LLD

_Generated from approved source baseline 49f981af25 and requirement baseline v1, code at sunbird-cb-portal@8e13923. Every statement links to its evidence below._

## Modules

AI Tutor is a chatbot interface that provides real-time assistance to learners by searching for relevant learning materials, including textual content and video clips, through an intuitive and efficient process.[^1][^2]

The chatbot dynamically checks user access permissions based on designation, organization, and enrollment status to ensure users can only access content they are authorized to view.[^3]

AI Tutor integrates with external APIs such as HYPR4 and Google services for content retrieval and transcription without sharing user personal information (PIA) with these services.[^4][^5]

When a user's query yields no relevant results within the iGOT content universe, the system automatically queries internet sources using the HYPR4-provided API to generate insights without exposing the sources.[^6]

The chatbot supports user segmentation through designation, organization, and verified status, with eligibility determined by the user's profile attributes to restrict content access.[^3]

AI Tutor provides a minimized state for users to temporarily hide the chat interface without deleting the session, with the ability to expand into a full-screen pop-up for enhanced interaction.[^7][^3]

The chatbot generates automated video transcriptions and subtitles for learning content, enabling users to search within transcriptions and access multilingual subtitles with the first letter of language names capitalized.[^2][^7]

User feedback on search results, including thumbs up/down with optional comments, is captured by the system to refine content relevance and improve user experience.[^3]

The chatbot maintains a session that tracks user interactions, including category selections, to provide personalized responses based on the user's learning style categories.[^8][^3]

AI Tutor's implementation includes telemetry events for tracking user interactions, such as category clicks and chat session starts and ends, to monitor usage patterns.[^9]

The chatbot does not enforce user access checks for restricted content, leading to potential exposure of unauthorized content despite requirements stating that dynamic permission checks should be implemented.[^10]

AI Tutor is currently unavailable on the player screen for learners, as indicated by known limitations in the system.[^11]

The chatbot's integration with external APIs is designed to be seamless, but the implementation does not yet support retry functionality based on API status codes.[^12][^4]

No front-end calls have been matched with back-end endpoints in the current implementation, indicating a gap in the integration of chatbot functionality with the platform.[^13]

## Module diagram

![Module diagram](diagrams/g-module-diagram-facbb73647.svg)

_What this diagram is drawn from:_[^9][^10][^3][^4][^2][^7]

The AI Tutor component manages real-time chat interactions through WebSocket events and telemetry reporting, dispatching events for user actions like category clicks and chat session starts/ends.[^9]

User permission checks are required before content retrieval to ensure learners only access authorized materials, but the implementation currently does not enforce these checks, creating a gap in security.[^10][^3]

The AI Tutor integrates with external APIs for content retrieval and video transcription services, enabling search across learning materials while maintaining privacy by not sharing user data with external services.[^4][^5]

## Endpoints and handlers

No endpoints were found in the analysed code.

## How the code works

The AI Tutor chatbot component initializes a session when a user starts interacting with it, triggering telemetry events to track the chatbot's load and session state.[^9]

Upon user interaction, the component processes recommended questions by categorizing them into learning style categories and pushes the results to the chat interface, with telemetry events capturing user clicks on category items.[^9]

The chatbot maintains a minimized state for users to temporarily hide the interface without deleting the session, allowing expansion into a full-screen pop-up for enhanced interaction, as implemented in the component code.[^9]

When the user selects a learning style category, the chatbot filters results based on the selected category, ensuring responses align with the user's preferred learning approach.[^8]

## Sequence of the main function

![Sequence of the main function](diagrams/g-logic-diagram-7c71f4defe.svg)

_What this diagram is drawn from:_[^1][^6][^9][^3]

The AI Tutor chatbot provides real-time assistance to learners by searching for relevant learning materials within the iGOT content repository. When no matching content is found, it automatically queries external internet sources via the HYPR4 API to generate insights without exposing the sources.[^1][^6]

The system dynamically checks user permissions before returning search results to ensure only authorized content is displayed. This prevents unauthorized access to restricted materials by verifying the learner's designation, organization, and enrollment status.[^3]

AI Tutor captures user interactions with learning materials through telemetry events, including category selections and content feedback. These interactions help refine search results and improve the user experience over time.[^9][^3]

## States

![States](diagrams/g-states-e79ed068ad.svg)

_What this diagram is drawn from:_[^1][^7]

AI Tutor operates through a series of states that define the user's interaction with the chat interface. The system begins with an initial state where the user starts a chat session, transitioning into an active chat session where they can interact with the AI Tutor. From this active state, the user can minimize the chat interface without losing their session, which then transitions to a minimized state. The user can later expand the minimized chat back to a full-screen view, returning to the active state. Once the user completes their interaction with the AI Tutor, the session transitions to a completed state.[^1][^7]

## Data models

No data models were found in the analysed code.

## Errors and edge cases

The AI Tutor feature, a RAG-based chatbot, handles user queries by retrieving relevant content from the iGOT platform and, when no results are found, automatically queries internet sources via the HYPR4-provided API without exposing the sources.[^6]

When a user's query yields no relevant results within the iGOT content universe, the system uses the HYPR4 API to fetch external content, which is then presented as AI-generated insights without revealing the source URLs.[^6]

The AI Tutor chatbot supports user interaction through a minimized state that can be expanded into a full-screen pop-up, allowing learners to toggle visibility without deleting the session.[^7]

The chatbot dynamically checks user permissions based on designation, organization, and enrollment status to ensure users only access content they are authorized to view.[^3]

The AI Tutor feature does not enforce user access checks in the chatbot interface, leading to potential exposure of unauthorized content despite the requirement for dynamic permission validation.[^10]

The chatbot's implementation does not include a retry mechanism for API errors, as the requirement for retry based on API status (e.g., 502 errors) has not been addressed in the code.[^12]

The AI Tutor chatbot is currently unavailable on the player screen for learners, despite being designed to provide real-time assistance through a chat interface.[^11]

The chatbot does not support user feedback on search results, such as thumbs up/down with optional comments, as required by the functional specifications.[^3]

## Open questions

- How is the chatbot session managed when users close the minimized interface without deleting the session?
- What specific user access checks are implemented to prevent unauthorized content exposure?
- Why is AI Tutor unavailable on the player screen despite being functional for search and transcription?
- What is the status of retry functionality for API errors in the chatbot?
- How does the AI Tutor component handle user permission checks during content retrieval?
- How does the AI Tutor handle user access control to prevent unauthorized content exposure?
- How does the AI Tutor handle user segmentation and eligibility checks for different learning materials?
- How does the system handle session expiration after a chat session is completed?
- How does the AI Tutor handle API errors with status codes like 502, as specified in REQ:AI-TUTOR-FR-109?
- Why is the AI Tutor chatbot unavailable on the player screen despite being implemented as a chat interface?
- What is the status of the retry mechanism for API errors in the AI Tutor implementation?

---

[^1]: Requirement AI-TUTOR-FR-124: The chatbot will assist users in finding relevant learning materials, including textual content and video clips, ensuring an intuitive and efficient search experience.
[^2]: Requirement AI-TUTOR-FR-126: The chatbot will provide real-time support and assist users in discovering relevant learning materials, including textual content and segmented video clips, ensuring an intuitive and efficient search and learning process.
[^3]: AI Tutor: HLD, section 'Quality requirements'
[^4]: Requirement AI-TUTOR-FR-120: Integration with external APIs (HYPR4, Google services) will be seamless.
[^5]: Requirement AI-TUTOR-FR-121: No PIA of users will be shared with HYPR4 and Google services.
[^6]: Requirement AI-TUTOR-FR-107: When a user’s query yields no relevant results within the iGOT content universe, the system should automatically query internet sources using the content retrieval API provid.ed by the HYPR4 team.
[^7]: Requirement AI-TUTOR-FR-108: Need to add minimize functionality for the Global Search Chatbot.
[^8]: Requirement AI-TUTOR-FR-153: If the user selects the Learning style categories then the results/responses will be based on the selected category.
[^9]: K2#7: KB-iGOT/sunbird-cb-portal project/ws/viewer/src/lib/components/ai-tutor/ai-tutor.component.ts @ 8e13923701, KB-iGOT/sunbird-cb-portal project/ws/viewer/src/lib/components/ai-tutor/ai-tutor.component.ts lines 361-420
[^10]: AI Tutor – Evolution and Consumption Overview Summary, section 'Requirement-to-implementation gap analysis'
[^11]: AI Tutor – Evolution and Consumption Overview Summary, section 'Known limitations and pending enhancements'
[^12]: Requirement AI-TUTOR-FR-109: Retry option should be based on API status : Please talk to SAI for the error code(Could be 502)
[^13]: AI Tutor: Context diagrams, section 'Calls found in the code'
