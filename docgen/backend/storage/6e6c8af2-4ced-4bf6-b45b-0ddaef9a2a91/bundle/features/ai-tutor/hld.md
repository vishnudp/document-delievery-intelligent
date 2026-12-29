# AI Tutor: HLD

_Generated from approved source baseline 49f981af25 and requirement baseline v1, code at sunbird-cb-portal@8e13923. Every statement links to its evidence below._

## Architecture overview

AI Tutor is an AI-driven content-specific chatbot that integrates with the iGOT platform to provide users with seamless access to learning resources based on their queries, while ensuring compliance with access control policies and privacy standards.[^1]

The system dynamically checks user access permissions before returning search results to ensure only authorized content is displayed, as defined by the business requirements for content access control.[^2]

User feedback on search results, including thumbs up/down with optional comments, is captured by the system to refine content relevance and user experience, as specified in the functional requirements.[^2]

The chatbot supports minimize/maximize functionality, allowing learners to toggle visibility without deleting the session, with the ability to expand into a full-screen pop-up for enhanced interaction, as implemented in the component code.[^2]

## Architecture diagram

![Architecture diagram](diagrams/f-architecture-946615acce.svg)

_What this diagram is drawn from:_[^3][^4][^5][^6]

AI Tutor is an AI-driven chatbot that enables learners to interact with course-specific content through natural language queries, providing real-time clarifications and search results while ensuring access control policies are respected.[^1]

The system integrates with the sunbird-cb-portal frontend to display search results and handles user feedback through a thumbs up/down mechanism with optional comments, where thumbs down requires detailed comments.[^6][^1]

AI Tutor relies on Google for backend development and support, with seamless integration to HYPR4 for API interactions, while ensuring no user personal information is shared with external services.[^4][^5][^7]

The chatbot includes minimize/maximize functionality to toggle visibility without deleting the session, and supports full-screen expansion for detailed interaction, as implemented in the frontend code.[^8][^3]

## Components

| Component | Responsibility | Input | Output | Connected components | Sources |
|---|---|---|---|---|---|
| AI Tutor (RAG-based agentic chatbot) | Provides AI-driven content discovery and search for learning resources | User queries | Course-specific content summaries, clarifications, and search results | sunbird-cb-portal | [^3][^2] |
| Access Control Integration | Verifies user roles, course enrollments, and permission levels | User authentication and authorization data | Restricted content exclusion from search results | REQ:AI-TUTOR-CON-028 | [^3] |
| Feedback Mechanism | Provides thumbs up/down with optional comments for search results | User interaction with search results | Feedback data for content improvement | REQ:AI-TUTOR-FR-104 | [^3][^6] |
| Retry Logic | Handles API errors with retry based on specific status codes | API error responses | Retry attempts with specific error codes | REQ:AI-TUTOR-FR-109 | [^3] |

AI Tutor is a RAG-based agentic chatbot that integrates with the iGOT platform to provide users with AI-driven content discovery and search capabilities for learning resources, ensuring only authorized content is displayed based on user permissions.[^3][^2]

The system uses an Access Control Integration component to verify user roles, course enrollments, and permission levels before returning search results, ensuring restricted content is excluded from the search results.[^3]

Users can provide feedback on search results through a Feedback Mechanism that supports thumbs up/down with optional comments, where thumbs down requires additional comments for detailed feedback.[^2][^6]

The system includes a Retry Logic component that handles API errors with retry logic based on specific status codes, such as 502 errors, to ensure robustness during content retrieval operations.[^3]

## Components and calls found in the code

![Components and calls](diagrams/components-45f3c18685.svg)

## Data flow

AI Tutor dynamically checks user access permissions before returning search results to ensure only authorized content is displayed, as defined in the business requirements for content access control.[^2]

User feedback on search results, including thumbs up/down with optional comments, is captured by the system to refine content relevance and user experience, as specified in the functional requirements.[^2]

The chatbot maintains a minimized state for users to temporarily hide the interface without deleting the session, with the ability to expand into a full-screen pop-up for enhanced interaction, as implemented in the component code.[^2]

AI Tutor generates automated video transcriptions and subtitles for learning content, enabling users to search within transcriptions and access multilingual subtitles, as outlined in the functional requirements.[^2]

## Data flow diagram

![Data flow diagram](diagrams/f-data-flow-diagram-5f275e51a1.svg)

_What this diagram is drawn from:_[^2][^6][^5]

AI Tutor is an AI-driven chatbot that enables learners to ask course-specific questions and receive real-time clarifications through the iGOT platform. The system dynamically checks user access permissions before returning search results to ensure only authorized content is displayed, as defined by the access control policies.[^2]

When a learner initiates the AI Tutor chatbot, it first verifies their access permissions by checking roles, course enrollments, and permission levels. This ensures that only content the learner is authorized to view is included in the search results.[^2]

The AI Tutor chatbot then retrieves relevant course-specific content summaries and search results from the content repository. Learners can interact with these results by providing feedback through thumbs up/down with optional comments, where thumbs down requires additional comments for detailed feedback.[^6][^2]

For video content, AI Tutor integrates with Google services to generate automated transcriptions and multilingual subtitles, enabling learners to search within transcriptions and access subtitles in multiple languages without sharing user personal information.[^5][^7]

## Integrations

AI Tutor integrates with external services such as HYPR4 and Google through seamless API connections, as defined in the functional requirements, without sharing user personal information.[^5][^7]

The integration with Google is specifically handled by the backend development team, which manages the backend infrastructure and support for AI Tutor, as per the collaboration requirements.[^4][^9]

HYPR4 and Google services are integrated without sharing user personal information, ensuring compliance with privacy standards as specified in the functional requirements.[^7]

## Quality requirements

AI Tutor dynamically checks user access permissions before returning search results to ensure only authorized content is displayed, as defined in the business requirements for content access control.[^10][^2]

The chatbot maintains a minimized state for users to temporarily hide the interface without deleting the session, with the ability to expand into a full-screen pop-up for enhanced interaction, as implemented in the component code.[^2][^11]

User feedback on search results, including thumbs up/down with optional comments, is captured by the system to refine content relevance and user experience, as specified in the functional requirements.[^6][^2]

AI Tutor generates automated video transcriptions and subtitles for learning content, enabling users to search within transcriptions and access multilingual subtitles, as outlined in the functional requirements.[^12][^2]

The requirement states that the system must dynamically check user permissions before returning restricted content, but the code implementation shows that the chatbot does not enforce this check, leading to potential exposure of unauthorized content.[^10][^13]

AI Tutor's user segmentation and eligibility are determined by the user's designation, organization, and enrollment status. The system checks these attributes to ensure users can only access content they are authorized to view.[^14]

## Open questions

- Why is AI Tutor unavailable on the player screen for learners according to the known limitations?
- Is the AI Tutor chatbot available on the player screen for learners?
- Is the AI Tutor component available on the player screen for learners?
- Why is AI Tutor unavailable on the player screen for learners, as stated in DOC:A/limits?
- Is the AI Tutor chatbot available on the player screen for learners as mentioned in DOC:A/limits?
- What specific data is exchanged between AI Tutor and HYPR4 services during integration?
- How does the chatbot handle non-learning queries by providing an appropriate message?

---

[^1]: AI Tutor – Evolution and Consumption Overview Summary, section 'Feature scope'
[^2]: AI Tutor – Evolution and Consumption Overview Summary, section 'Data flow and reporting life cycle'
[^3]: AI Tutor – Evolution and Consumption Overview Summary, section 'Technical architecture and component interactions'
[^4]: Requirement AI-TUTOR-FR-115: Collaboration with External Partner: The project will be delivered in collaboration with Google, which will be responsible for backend development and support.
[^5]: Requirement AI-TUTOR-FR-120: Integration with external APIs (HYPR4, Google services) will be seamless.
[^6]: Requirement AI-TUTOR-FR-104: Users should be able to provide feedback on search results using thumbs up and down, with the option to add comments in AI global search and AI tutor.
[^7]: Requirement AI-TUTOR-FR-121: No PIA of users will be shared with HYPR4 and Google services.
[^8]: Requirement AI-TUTOR-FR-108: Need to add minimize functionality for the Global Search Chatbot.
[^9]: Requirement AI-TUTOR-FR-116: The project will be developed in collaboration with “Google” responsible for backend development and support.
[^10]: Requirement AI-TUTOR-CON-028: When a user queries the chatbot, it should dynamically check the user's content access permissions and return results only from content they are authorized to view.
[^11]: K2#4: KB-iGOT/sunbird-cb-portal project/ws/viewer/src/lib/components/ai-tutor/ai-tutor.component.ts @ 8e13923701, KB-iGOT/sunbird-cb-portal project/ws/viewer/src/lib/components/ai-tutor/ai-tutor.component.ts lines 181-240
[^12]: Requirement AI-TUTOR-FR-155: Once enrolled, the user can access both subtitling and transcription seamlessly.
[^13]: AI Tutor – Evolution and Consumption Overview Summary, section 'Requirement-to-implementation gap analysis'
[^14]: AI Tutor: Context diagrams, section 'User segmentation and eligibility'
