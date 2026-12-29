# AI Tutor: Context diagrams

_Generated from approved source baseline 49f981af25 and requirement baseline v1, code at sunbird-cb-portal@8e13923. Every statement links to its evidence below._

## The feature and its surroundings

AI Tutor is a RAG-based agentic chatbot integrated into the iGOT platform that provides users with course-specific assistance, content summaries, and real-time learning support through natural language processing.[^1][^2][^3]

The feature is accessible via the Course TOC & Resources/player page and requires users to be enrolled in the platform to access full content, with enrollment triggering immediate access to transcriptions and subtitles for video content.[^4][^5][^6]

AI Tutor dynamically checks user permissions before returning search results, ensuring that only authorized users can access restricted content based on their roles, course enrollments, and organizational hierarchy.[^7]

The chatbot supports content discovery across the platform by allowing users to search based on titles, summaries, descriptions, meta tags, competencies, departments, designations, and video transcriptions, with results tailored to the user's enrollment status.[^8][^9]

## Context

![Context](diagrams/e-overview-diagram-12e8d3bfcb.svg)

_What this diagram is drawn from:_[^4][^10][^11][^12][^13]

The AI Tutor chatbot is a service integrated within the iGOT platform that provides users with real-time learning assistance through a RAG-based agentic chatbot. It leverages natural language processing to enable precise content discovery across the platform's courses and resources.[^1][^2]

Users access the AI Tutor chatbot directly from the Course TOC & Resources/player page within the iGOT platform, where it dynamically checks their content access permissions before returning results from authorized content.[^7][^4]

The AI Tutor service integrates with the sunbird-cb-portal frontend to render its UI components, ensuring seamless user interaction while maintaining compatibility with the iGOT platform's existing workflows.[^11][^13]

## Main interaction

![Main interaction](diagrams/e-interaction-360f05dd48.svg)

_What this diagram is drawn from:_[^14][^7]

The AI Tutor chatbot provides interactive learning support by allowing users to search for course content through natural language queries. When a user logs into the iGOT platform, they can access the AI Tutor chatbot from the Course TOC & Resources player page, where they enter queries to search for content based on titles, summaries, descriptions, meta tags, competencies, departments, and designations.[^4][^8]

The chatbot dynamically checks user permissions against the iGOT platform's access control system to ensure that only authorized users can view restricted content. This verification happens before the chatbot returns search results, preventing unauthorized access to course materials.[^7]

For enrolled users, the AI Tutor chatbot directly provides access to transcribed and subtitled content, while non-enrolled users must first enroll before accessing full content. The system handles queries related to learning content by returning segmented video clips and reference URLs for full content access.[^5][^6]

## Creation and publishing

![Creation and publishing](diagrams/e-creation-21fbefb44c.svg)

_What this diagram is drawn from:_[^14]

AI Tutor is a chatbot integrated into the iGOT platform that allows users to interact with course content through natural language queries. The system dynamically checks user access permissions to ensure they can only view content they are authorized to access, preventing unauthorized access to restricted materials.[^7]

When a user initiates the AI Tutor, they first log into the iGOT platform. After authentication, they access the iGOTSarthi chatbot from the Course TOC & Resources/player page, where they can enter a query to search for course-specific information or learn about content.[^14]

The system processes the query using natural language processing to refine and contextualize the request. It then searches vectorized content across the platform to retrieve the most relevant results, which may include segmented video clips for quick learning.[^14]

If the user is enrolled in the course, they are immediately redirected to the specific content. If not enrolled, they must first enroll before accessing the full content. The system also handles cases where no relevant content is found or the query is unrelated to learning, providing appropriate messages to guide the user.[^14]

## Access control

![Access control](diagrams/e-access-ef33075fc8.svg)

_What this diagram is drawn from:_[^14][^7][^15][^5]

AI Tutor access is controlled through a series of checks that ensure users can only interact with the feature if they meet specific eligibility criteria. The system first retrieves the user's profile to verify their role, designation, and organization before determining whether they have access to the AI Tutor functionality.[^7][^15][^5]

- Role verification ensures users have the appropriate permissions to interact with AI Tutor.[^7]
- Designation and organization checks determine whether the user is eligible for AI Tutor access based on organizational structure.[^15]
- Enrollment status is verified to ensure users have access to the transcribed and subtitled content.[^5]

## User segmentation and eligibility

![User segmentation and eligibility](diagrams/e-segmentation-8fc807feba.svg)

_What this diagram is drawn from:_[^14][^16][^8][^5][^6][^7]

AI Tutor's user segmentation and eligibility are determined by the user's designation, organization, and enrollment status. The system checks these attributes to ensure users can only access content they are authorized to view.[^7][^16][^8][^5][^6]

- Designation and organization are critical attributes that determine which content a user can access through AI Tutor.[^8]

1. 1. User initiates AI Tutor interaction[^14]
2. 6. Enrolled users access content directly; unenrolled users must enroll first[^5][^6]

## Catalog, search and filters

![Catalog, search and filters](diagrams/e-discovery-b7e20ed383.svg)

_What this diagram is drawn from:_[^17][^7][^18][^19][^20][^21]

Users find AI Tutor through the platform's search functionality, which dynamically checks their content access permissions before displaying results. This ensures that only authorized users can view relevant learning materials, while restricted content is excluded from search results.[^7][^21]

When a user's query yields no relevant results within the iGOT content universe, the system automatically queries internet sources using the HYPR4 team's API to provide AI-generated insights without exposing the original sources. This ensures users receive contextual information even when internal content is unavailable.[^19][^18]

Users can provide feedback on search results through thumbs up/down actions, with comments being mandatory only when they select thumbs down. This feedback mechanism helps refine the AI Tutor's responses over time.[^20]

## Screens and navigation

![Screens and navigation](diagrams/e-screens-9c7c8f10f3.svg)

_What this diagram is drawn from:_[^17][^22][^20][^21][^7][^23][^18][^19]

The AI Tutor provides a chat interface for learners to search course content and receive contextual responses. When a learner queries the system, it first checks their access permissions to ensure they can view the results before displaying any content.[^7][^21]

If the learner's query yields no relevant results within the iGOT content, the system automatically queries the HYPR4 API to fetch internet-based AI-generated insights without exposing the original sources. The results are presented as 'AI-driven results from the internet' with no source attribution.[^18][^19]

Learners can interact with the AI Tutor by providing feedback on search results using thumbs up/down with optional comments. Thumbs down requires comments to be submitted, while thumbs up allows for optional feedback.[^20]

The AI Tutor interface supports minimizing and expanding the chat window without deleting the session. Minimizing the chat interface hides it within the page while expanding shows it in a full-screen pop-up with enhanced visual elements.[^24]

## Provider and administration workflow

![Provider and administration workflow](diagrams/e-provider-f75cfcc2f8.svg)

_What this diagram is drawn from:_[^12][^25][^7][^18][^20][^11]

AI Tutor is configured with access control and search settings to ensure seamless integration with the iGOT platform. This setup allows the chatbot to dynamically check user permissions before returning results, ensuring only authorized content is displayed.[^12][^7]

When a user queries the chatbot, it verifies their access permissions and retrieves results from authorized content. If no relevant results are found within the iGOT content universe, the system automatically queries internet sources using the HYPR4 team's API to provide AI-generated insights without exposing original sources.[^7][^18]

Users can provide feedback on search results through thumbs up/down with optional comments. The chatbot also supports minimize and maximize functionality, allowing learners to adjust the chatbot's visibility without deleting it.[^20][^11]

## Dashboard and reporting data flow

![Dashboard and reporting data flow](diagrams/e-reporting-abf481b162.svg)

_What this diagram is drawn from:_[^17][^7][^23][^18][^5][^24]

The AI Tutor chatbot provides a search interface for learners to find learning materials within the iGOT platform. When a user queries the chatbot, it dynamically checks their access permissions and returns results only from content they are authorized to view, ensuring restricted content is excluded from search results.[^7]

If a user's query yields no relevant results in the iGOT content repository, the AI Tutor automatically queries internet sources using the HYPR4 team's API to provide AI-generated insights without exposing the original sources. This ensures users receive contextual information even when internal content is unavailable.[^18]

The AI Tutor player page supports seamless subtitling and transcription for video content, with the subtitling language names capitalized and metadata tabs organized for better user experience. These features are critical for accessibility and comprehension of video-based learning materials.[^24]

## Services and APIs

![Services and APIs](diagrams/e-services-83a807bf86.svg)

_What this diagram is drawn from:_[^17][^20][^7][^18]

The AI Tutor chatbot provides a search interface for learners to find learning materials within the iGOT platform. When a user queries the chatbot, it first checks the iGOT content repository for relevant results and verifies user permissions through the access control system before displaying results.[^17][^7]

If no relevant content is found in the iGOT repository, the AI Tutor automatically queries the HYPR4 Content Retrieval API to fetch internet-based results, which are then presented as AI-generated insights without exposing the original sources.[^18]

## Before and now

![Before and now](diagrams/e-history-4e595ab1f7.svg)

_What this diagram is drawn from:_[^17][^7][^23][^18][^19][^24][^20]

The AI Tutor chatbot was introduced to provide learners with contextual search capabilities within the iGOT platform, enabling them to find relevant learning materials through natural language queries. It integrates with the platform's access control mechanisms to ensure users only see content they are authorized to view, and dynamically checks permissions before returning search results.[^7][^17]

When a learner's query yields no relevant results in the iGOT content repository, the AI Tutor automatically queries internet sources via HYPR4's API to provide AI-generated insights without exposing original content sources. This ensures learners receive contextual information even when internal content doesn't match their query.[^18][^19]

The AI Tutor player interface includes a subtitling menu that displays language names with the first letter capitalized, and supports features like minimizing and maximizing the chat window while maintaining seamless access to transcription and subtitling services.[^24][^5]

## Found in the code

![Components and calls](diagrams/components-45f3c18685.svg)

## Calls found in the code

No front-end call matched a back-end endpoint.

## Open questions

- How does AI Tutor handle user access control for content that is not restricted by designation or organization?
- What specific technical implementation details are used for the RAG-based content discovery in AI Tutor?
- Are there any known limitations in the current implementation of AI Tutor's search functionality?
- How does the AI Tutor handle user authentication and session management?
- How does the AI Tutor chatbot handle non-learning queries such as events or assessments?
- How is the AI Tutor configured to enable or disable based on designation and organization?
- How does the system handle users who are not enrolled in the course but have access to the AI Tutor?
- How does the system handle users with multiple organizations or designations?
- How does the AI Tutor handle user feedback when the search results are from internet sources?
- How does the AI Tutor handle user sessions after the chat is minimized or expanded?
- How does the AI Tutor handle user feedback when no internal results are found?
- How does the AI Tutor handle user feedback on search results (thumbs up/down) and comments?
- How does the AI Tutor handle user feedback on search results?
- How does the AI Tutor handle user feedback on search results when the user selects a learning style category?

---

[^1]: Requirement AI-TUTOR-FR-123: UI development/integration of a RAG-based agentic chatbot that leverages NLP to enable precise and targeted content discovery across the platform.
[^2]: Requirement AI-TUTOR-FR-136: Develop a RAG-based agentic chatbot that leverages NLP to enable precise and targeted content discovery across the platform.
[^3]: Requirement AI-TUTOR-FR-125: This AI-powered course tutor will allow users to ask course-specific questions, receive clarifications, and access content summaries, enhancing their learning experience.
[^4]: Requirement AI-TUTOR-FR-143: The user can access the GyanSarthi/AI Tutor chatbot from the Course TOC & Resources/player page.
[^5]: Requirement AI-TUTOR-FR-155: Once enrolled, the user can access both subtitling and transcription seamlessly.
[^6]: Requirement AI-TUTOR-FR-156: If already enrolled, the user can immediately view transcription and subtitles.
[^7]: Requirement AI-TUTOR-CON-028: When a user queries the chatbot, it should dynamically check the user's content access permissions and return results only from content they are authorized to view.
[^8]: Requirement AI-TUTOR-FR-139: Users can search for content based on titles, summaries, descriptions, meta tags, competencies, departments, and designations (where applicable).
[^9]: Requirement AI-TUTOR-FR-147: Users can search for information based on:
[^10]: Requirement AI-TUTOR-BR-001: Seamless Integration: Ensuring compatibility with the iGOT platform allows for smooth adoption without disrupting existing workflows.
[^11]: K2#21: KB-iGOT/sunbird-cb-portal project/ws/viewer/src/lib/components/ai-tutor/ai-tutor.component.ts @ 8e13923701, KB-iGOT/sunbird-cb-portal project/ws/viewer/src/lib/components/ai-tutor/ai-tutor.component.ts lines 1201-1239
[^12]: Requirement AI-TUTOR-FR-120: Integration with external APIs (HYPR4, Google services) will be seamless.
[^13]: KB-iGOT/sunbird-cb-portal @ 8e13923701
[^14]: D62#4: KB: 8960 \| Q8 \| iGOT AI, AI Tutor, Content Transcription and Subtitling \| Taranto & HYPR4 \|12th April, Journey 1
[^15]: Requirement AI-TUTOR-FR-112: Access to AI Tutor and Chatbot Search will be configurable based on designation and organization, allowing the feature to be enabled or disabled as required.
[^16]: Requirement AI-TUTOR-FR-114: User-Centric Approach: Offering interactive learning support and real-time assistance creates a personalized experience.
[^17]: Requirement AI-TUTOR-FR-146: The user can enter queries to search for content or request clarifications.
[^18]: Requirement AI-TUTOR-FR-107: When a user’s query yields no relevant results within the iGOT content universe, the system should automatically query internet sources using the content retrieval API provid.ed by the HYPR4 team.
[^19]: D21#2: KB-9944 Q8 \| AI Driven Global Search Chatbot \| content search api from Internet , Description
[^20]: Requirement AI-TUTOR-FR-104: Users should be able to provide feedback on search results using thumbs up and down, with the option to add comments in AI global search and AI tutor.
[^21]: Requirement AI-TUTOR-FR-124: The chatbot will assist users in finding relevant learning materials, including textual content and video clips, ensuring an intuitive and efficient search experience.
[^22]: D12#2: KB-9941 Q8 \| AI Tutor \| Resource ID to be replaced with Course/content DO_ID , Description
[^23]: Requirement AI-TUTOR-FR-004: The chatbot should fetch vectorized search results with direct links to specific content.
[^24]: Requirement AI-TUTOR-FR-108: Need to add minimize functionality for the Global Search Chatbot.
[^25]: Requirement AI-TUTOR-FR-121: No PIA of users will be shared with HYPR4 and Google services.
