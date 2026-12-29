# AI Tutor – Evolution and Consumption Overview Summary

_Generated from approved source baseline 49f981af25 and requirement baseline v1, code at sunbird-cb-portal@8e13923. Every statement links to its evidence below._

## Executive summary

AI Tutor is an AI-powered chatbot designed to provide seamless content discovery and personalized learning assistance for iGOT platform users, enabling them to search for course materials, clarify doubts, and access transcribed and subtitled content based on their role and organizational context.[^1][^2][^3][^4]

It was introduced to address the need for contextual content search and real-time clarification within the iGOT platform, evolving from a basic chatbot to a RAG-based agentic system that integrates with course content and user profiles to deliver targeted responses.[^1][^5][^2]

Today, AI Tutor operates as a configurable feature within the iGOT platform, accessible to users based on their designation and organization, with strict access controls ensuring that only authorized users can view restricted content, and it supports feedback mechanisms for improving search results.[^6][^7][^8]

The feature has been progressively enhanced through initiatives such as the Q8 release, which merged the FAQ chatbot with AI Tutor to create a unified interface for content search and user assistance, while maintaining compatibility with existing access control mechanisms.[^9][^2]

## Feature background and business context

AI Tutor was introduced to address the need for AI-powered content discovery and personalized learning support within the iGOT platform, specifically targeting learners who struggle with finding relevant course content and resolving doubts through traditional search mechanisms.[^10][^1][^2]

The feature emerged from the requirement to integrate a RAG-based agentic chatbot that leverages NLP for precise content discovery, enabling users to search across course materials, transcripts, and subtitles while maintaining compliance with the platform's access control and privacy standards.[^1][^11][^12]

## Business objectives

AI Tutor was introduced to solve business problems related to content discovery and learner engagement by providing an AI-powered chatbot that dynamically checks user permissions and returns relevant content based on their role, organization, and course enrollment.[^10][^2][^3]

## Feature scope

AI Tutor is an AI-driven content discovery chatbot that integrates with the iGOT platform to provide users with seamless access to learning resources based on their queries, while ensuring compliance with access control policies and privacy standards.[^1][^13][^2][^3]

The feature scope includes AI-powered content discovery using NLP, user-specific content access checks, feedback mechanisms for search results, and integration with external services like HYPR4 and Google without sharing user personal information.[^14][^7][^8][^11][^12]

AI Tutor does not include subtitling and transcription functionality, which are handled separately by the iGOT platform as part of the content delivery system.[^15][^16]

## AI Tutor: ecosystem

![AI Tutor: ecosystem](diagrams/a-ecosystem-207edfbef2.svg)

_What this diagram is drawn from:_[^4][^1][^15][^6][^10][^11][^16][^8]

AI Tutor is a service that integrates with the iGOT platform to provide AI-powered content discovery and search capabilities for learners. It leverages natural language processing to understand user queries and retrieve relevant content from the platform's repository.[^1]

Learners interact with AI Tutor through the iGOT platform's interface to search for content, request clarifications, and receive real-time responses. The service dynamically checks user permissions to ensure they only access content they are authorized to view.[^4][^7]

Administrators configure AI Tutor access based on user designation and organization, enabling granular control over feature availability. This configuration can be toggled on or off as needed through the platform's settings.[^6]

AI Tutor integrates with external systems like HYPR4 and Google services for user data and language translation, ensuring seamless functionality without compromising user privacy.[^11][^12]

## Sources and Jira reference inventory

| Jira issue | Title | Type | Status in Jira | Relation |
|---|---|---|---|---|
| [KB-12361](https://karmayogibharat.atlassian.net/browse/KB-12361) | Q10 \| Ad-Hoc \| Configuration Update: AI Tutor & Chatbot Search Based on Designation and Organization. | Epic | Open | Issue of the feature |
| [KB-8960](https://karmayogibharat.atlassian.net/browse/KB-8960) | Q8 \| AI Initiatives \| AI BOT , AI Tutor , Content transcription and Subtitling | Epic | Prod Deployed | Issue of the feature |
| [KB-13697](https://karmayogibharat.atlassian.net/browse/KB-13697) | Disable all the AI features like - AI Tutor, AI Sarthi etc | Improvement | Prod Deployed | Issue of the feature |
| [KB-13155](https://karmayogibharat.atlassian.net/browse/KB-13155) | Hot Fix \| Learning Path Homepage Strip Correction and AI-Tutor Update | Defect | Fixed | Issue of the feature |
| KB-12656 | Q10 \| Adhoc \| Update iGOT AI name on chatbot to AI Sarathi  | Story | Not documented | Child or linked issue |
| KB-8926 | Q8 \| iGOT AI (AI-driven Global Search) Chat Bot for Global Content Search \| Learner Portal | Story | Not documented | Child or linked issue |
| KB-8927 | Q8 \| AI Tutor Chatbot for Content Specific Queries \| Learner Portal | Story | Not documented | Child or linked issue |
| KB-8928 | Q8 \| Content Subtitling and Transcription \| Learner Portal | Story | Not documented | Child or linked issue |
| KB-8986 | Q8 \| Data Tracking \| iGOT AI_Global search \| Landing Page \| Learner Portal | Story | Not documented | Child or linked issue |
| KB-8987 | Q8 \| Data Tracking \| AI tutor \| Player Page \| Learner Portal | Story | Not documented | Child or linked issue |
| KB-8988 | Q8 \| Data Tracking \| Transcription & Subtitling \| Player Page \| Learner Portal | Story | Not documented | Child or linked issue |
| KB-9831 | Q8 \| iGOT AI (AI-driven Global Search) Chat Bot for Global Content Search \| MOBILE APP | Story | Not documented | Child or linked issue |
| KB-9832 | Q8 \| AI Tutor Chatbot for Content Specific Queries \| Mobile App | Story | Not documented | Child or linked issue |
| KB-9889 | Q8 \| UI Updates \| iGOT AI global search and AI Tutor | Story | Not documented | Child or linked issue |
| KB-9890 | Q8 \| Feedback Mechanism integration \| iGOT AI Global Search & AI tutor  | Story | Not documented | Child or linked issue |
| KB-9891 | Q8 \| HYPR4 UAT sync \| API Integration  | Story | Not documented | Child or linked issue |
| KB-9941 | Q8 \| AI Tutor \| Resource ID to be replaced with Course/content DO_ID  | Story | Not documented | Child or linked issue |
| KB-9942 | Q8 \| AI Tutor \| Learning Style_Story Telling integration  | Story | Not documented | Child or linked issue |
| KB-9943 | Q8 \| AI Global Search/AI tutor \| Restricted content access mechanism  | Story | Not documented | Child or linked issue |
| KB-9944 | Q8 \| AI Driven Global Search Chatbot \| content search api from Internet  | Story | Not documented | Child or linked issue |
| KB-10091 | Q8 \| Content Subtitling and Transcription \| Mobile App | Story | Not documented | Child or linked issue |
| KB-10092 | Q8 \| Feedback Mechanism integration \| iGOT AI Global Search & AI tutor \| Mobile App | Story | Not documented | Child or linked issue |
| KB-10093 | Q8 \| AI Tutor \| Resource ID to be replaced with Course/content DO_ID \| Mobile App | Story | Not documented | Child or linked issue |
| KB-10094 | Q8 \| AI Tutor \| Learning Style_Story Telling integration \| Mobile App | Story | Not documented | Child or linked issue |
| KB-10095 | Q8 \| AI Driven Global Search Chatbot \| content search api from Internet \| Mobile App | Story | Not documented | Child or linked issue |
| KB-10472 | Q8 \| UI Updates V2 \| Global Search Chatbot & AI Tutor and Transcription and Subtitling | Story | Not documented | Child or linked issue |
| KB-10473 | Q8 \| View similar results & Search on web \| Global Search Chatbot | Story | Not documented | Child or linked issue |
| KB-10474 | Q8 \| Timeout error handling \| Global SearchChatbot and AI Tutor | Story | Not documented | Child or linked issue |
| KB-10490 | Q8 \| View similar results & Search on web \| Global Search Chatbot \| Mobile App | Story | Not documented | Child or linked issue |
| KB-10508 | Q8 \| Design Review of AI Tutor, iGOT AI | Story | Not documented | Child or linked issue |
| KB-8992 | Q8 \| AI Initiatives \| AI BOT , AI Tutor , Content transcription and Subtitling \| Product UI/UX | Story | Not documented | Child or linked issue |
| KB-9892 | Query box is not getting empty once user click to enter or send button \| AI tutor and AI global search | Story | Not documented | Child or linked issue |
| KB-10475 | Content Subtitling & Transcription \| Play and Pause syncing issue on click from transcription | Story | Not documented | Child or linked issue |
| KB-10476 | Content Subtitling & Transcription \| Transcription highlighting sync is not Woking  | Story | Not documented | Child or linked issue |
| KB-10477 | Videos are taking time to load on Production | Story | Not documented | Child or linked issue |
| KB-10482 | Q8 \| UI Updates V2 \| Global Search Chatbot & AI Tutor and Transcription and Subtitling \| UI/UX Product Design | Story | Not documented | Child or linked issue |
| KB-10626 | KB-8928 \| Subtitling > Default language not set to English/Hindi for subtitles | Story | Not documented | Child or linked issue |
| KB-10627 | KB-8928 \| Subtitling > Subtitles disabling not working when the default language is changed to some other language | Story | Not documented | Child or linked issue |
| KB-10628 | KB-9889 \| Copy link of content not working as expected. | Story | Not documented | Child or linked issue |
| KB-10629 | KB-8927 \| Text in the popup not matching with the text provided in the US when clicked on AI Tutor on the course TOC page without enrolling for the content. | Story | Not documented | Child or linked issue |
| KB-10632 | KB-8927 \| Once enrolled to the content, clicking on AI Tutor on the TOC page should navigate the user to AI Tutor tab instead of Structured Content tab.  | Story | Not documented | Child or linked issue |
| KB-10634 | KB-8927 \| AI Tutor should be hidden both on the TOC page and also in the Player page for contents only with scrom/only with assessments/only with scorm and assessment | Story | Not documented | Child or linked issue |
| KB-10635 | KB-8987 \| Telemetry > AI Tutor/AI Global search > subtype is not available in the Telemetry event when clicked on any resource/content card | Story | Not documented | Child or linked issue |
| KB-10641 | KB-9889 \| PDF and Video thumbnails size UI should be adjusted | Story | Not documented | Child or linked issue |
| KB-10647 | KB-10472 \| Chat history should be retained when navigated between the tabs in iGOT global search | Story | Not documented | Child or linked issue |
| KB-10648 | KB-9944 \| When external api is triggered and returned the results, then "These are AI generated results from the web." text should be displayed | Story | Not documented | Child or linked issue |
| KB-10649 | KB-8926 \| Time range not displaying for few resources in AI Tutor bot, and UI breaking for the same in AI global search | Story | Not documented | Child or linked issue |
| KB-10650 | KB-8928 \| Silence word is not displaying correctly for Telugu language for both Subtitles and Transcription | Story | Not documented | Child or linked issue |
| KB-10651 | KB-8926 \| Prior searched queries are disappearing, and all the retrieved results are being trimmed when searched with some specific queries | Story | Not documented | Child or linked issue |
| KB-10661 | KB-8928 \| Auto text displaying for all the languages of Transcript | Story | Not documented | Child or linked issue |
| KB-10670 | KB-8928 \| Audio is being muted, and the video is played till the end of that particular time range and then paused, when clicked on any particular timeframe in the transcript. | Story | Not documented | Child or linked issue |
| KB-10671 | KB-8926 \| AI Global search UI issues | Story | Not documented | Child or linked issue |
| KB-10704 | KB-8927 \| AI tutor > Resource should open in the same tab when clicked on any resource results in AI Tutor | Story | Not documented | Child or linked issue |
| KB-10710 | KB-8928 \| Transcript and Subtitles not available for video resource in one of the content | Story | Not documented | Child or linked issue |
| KB-10724 | KB-8926 \| Msite > Minimize, Maximize and Close icons are not available for few of the models in iGOT AI tab, and UI breaking for the same in Information and Issues tabs | Story | Not documented | Child or linked issue |
| KB-10730 | KB-8987 \| Telemetry event to be implemented for click on AI Tutor on the TOC page | Story | Not documented | Child or linked issue |
| KB-10736 | KB-9890 \| Mweb > No snack bar message displaying upon providing the feedback. | Story | Not documented | Child or linked issue |
| KB-10738 | KB-9890 \| Mweb > Comments popup is not displaying when clicked on Thumbs down feedback. | Story | Not documented | Child or linked issue |
| KB-10739 | KB-8928 \| Mweb > Transcript UI Issues | Story | Not documented | Child or linked issue |
| KB-10742 | KB-8927 \| Mweb > AI Tutor is not available on the player screen | Story | Not documented | Child or linked issue |
| KB-10744 | KB-8927 \| Mweb > Maximize icon to be removed for AI global search as it is already opening in full view. | Story | Not documented | Child or linked issue |
| KB-10763 | KB-8927 \| Mweb > Spacing issue between the About tab and the AI Tutor section on the TOC page | Story | Not documented | Child or linked issue |
| KB-10819 | KB-8927 \| Mweb > Al Tutor > Results retrieved are not based on the search query, and same result is being displayed for any query searched. | Story | Not documented | Child or linked issue |
| KB-10821 | KB-8927 \| Mweb > AI Tutor > Minimize icon to be implemented | Story | Not documented | Child or linked issue |
| KB-11004 | KB-8926 \| Comments value displaying as "accurate" for Positive feedback. | Story | Not documented | Child or linked issue |
| KB-11005 | KB-8927 \| chatID value displaying as "t" in the chatbot feedback api | Story | Not documented | Child or linked issue |
| KB-11006 | KB-8927 \| Feedback mechanism to be implemented for all learning styles. | Story | Not documented | Child or linked issue |
| KB-11007 | KB-8927 \| Retry option not displaying in AI Tutor when api fails | Story | Not documented | Child or linked issue |

> **Documents**

| Document | Where | Kind |
|---|---|---|
| [KB: 8960 \| Q8 \| iGOT AI, AI Tutor, Content Transcription and Subtitling \| Taranto & HYPR4 \|12th April](https://karmayogibharat.atlassian.net/wiki/pages/viewpage.action?pageId=348323859) | Confluence page | OTHER |
| README-01-As-Built-Requirements.md | Attachment | PRD |
| README-02-HLD (55686b22-a3f7-48df-9464-786871c82474).md | Attachment | HLD |
| README-03-LLD (4366e185-76b4-4b32-9084-43348060d706).md | Attachment | LLD |
| Screenshot (1263)-20260210-180123.png | Attachment | OTHER |
| Screenshot (1273)-20260210-181732.png | Attachment | OTHER |
| Screenshot (1282)-20260210-184745.png | Attachment | OTHER |
| [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Confluence page | BRD |
| [KB_FRS_AITutor \| Content Transcription and subtitling](https://karmayogibharat.atlassian.net/wiki/x/LYDXF?atlOrigin=eyJpIjoiNWQ0MmQ3ZTQ1MDU1NDA4OWJlZTE5MTM2NjQ2Yzk5YzUiLCJwIjoiYyJ9) | Confluence page | FRS |
| [Telemetry Design](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/53051595/Telemetry+Design) | Confluence page | DESIGN |
| [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Confluence page | BRD |
| [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Confluence page | FRS |
| [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Confluence page | SRS |
| image-20231015-151502.png | Attachment | OTHER |
| image-20250704-065224.png | Attachment | OTHER |
| image-20250704-065259.png | Attachment | OTHER |
| peer_learing (1).jpg | Attachment | OTHER |
| image-20241217-091241.png | Attachment | OTHER |
| peerlearning.drawio.png | Attachment | OTHER |
| image-20241217-085220.png | Attachment | OTHER |
| CSR.drawio.png | Attachment | OTHER |
| att_2_for_85164376.png | Attachment | OTHER |
| recommended.jpg | Attachment | OTHER |
| designation-recommendation.png | Attachment | OTHER |
| image-20241217-090544.png | Attachment | OTHER |
| designation-recommendation.drawio.png | Attachment | OTHER |
| MDO_designations_mater.jpg | Attachment | OTHER |
| Untitled Diagram (1).jpg | Attachment | DESIGN |
| Untitled Diagram.jpg | Attachment | DESIGN |
| image-20250512-064652.png | Attachment | OTHER |
| MDO_new_designations_mater.jpg | Attachment | OTHER |
| image-20250513-105327.png | Attachment | OTHER |
| image-20251226-063925.png | Attachment | OTHER |
| image-20251226-064216.png | Attachment | OTHER |
| image-20251226-063452.png | Attachment | OTHER |
| image-20251226-063541.png | Attachment | OTHER |
| image-20251226-064136.png | Attachment | OTHER |
| image-20251226-064009.png | Attachment | OTHER |
| image-20231015-162047.png | Attachment | OTHER |
| image-20231015-151502.png | Attachment | OTHER |
| image-20231015-151502.png | Attachment | OTHER |

## Evolution timeline

_Not stated in the approved sources._

## Core capabilities: creation and setup

AI Tutor is a chatbot that enables users to search for learning content based on titles, summaries, descriptions, meta tags, competencies, departments, and designations, with results dynamically filtered to ensure only authorized users can access restricted content.[^17][^18][^19]

The system integrates with existing access control mechanisms to verify user roles, course enrollments, and permission levels before displaying restricted content in search results, ensuring secure and personalized responses while maintaining data privacy.[^7][^19]

Users can enter queries to search or learn, with the chatbot processing natural language inputs to refine and contextualize the query, then retrieving relevant results from vectorized content.[^20][^21]

## Core capabilities: management

AI Tutor is a chatbot feature that enables users to search for learning content based on titles, summaries, descriptions, meta tags, competencies, departments, and designations, while dynamically checking content access permissions to ensure only authorized users can view restricted content.[^17][^18][^7][^19]

The system integrates with existing access control mechanisms to verify user roles, course enrollments, and permission levels before displaying restricted content in search results, ensuring secure and personalized responses while maintaining data privacy.[^7][^19]

Users can provide feedback on search results using thumbs up/down with optional comments, where thumbs down requires mandatory comments, and thumbs up does not.[^8]

The chatbot supports minimize functionality, allowing learners to collapse the interface without deleting the chat, and includes a full-screen expand option for better visibility.[^22]

## Core capabilities: access and consumption

Users access AI Tutor through the iGOT platform after logging in, where it appears as a visible chatbot option within the platform interface.[^20]

Upon entering a query, AI Tutor processes it using natural language processing to refine and contextualize the request, then searches vectorized content for relevant results based on titles, summaries, descriptions, meta tags, competencies, departments, designations, and video transcriptions.[^20][^17]

The system dynamically checks the user's access permissions before returning results, ensuring only content they are authorized to view (e.g., based on roles, course enrollments, and permission levels) is included in search results, with restricted content excluded from results.[^7][^19]

If the user is not enrolled in a course, they must enroll before accessing full content; otherwise, they are redirected directly to the specific content after verification.[^20]

## Access control and user segmentation

| User type or role | What they see | What they can open or use | What they can manage | Condition | Sources |
|---|---|---|---|---|---|
| User type or role | What they see | What they can open or use | What they can manage | Condition | [^7][^19] |

AI Tutor implements access control by verifying user roles, course enrollments, and permission levels before displaying restricted content in search results, ensuring that only authorized users can retrieve content they are enrolled in or have permission to view.[^7][^19]

## Catalog, search and listing filters

AI Tutor is discovered through a chatbot interface that allows users to search for learning content using natural language queries, with results dynamically filtered based on the user's access permissions and organizational context.[^7][^20]

Users can search for content by title, summary, description, meta tags, competencies, departments, designations, and video transcriptions, with results tailored to their enrollment status and role-based access.[^17][^18]

The chatbot dynamically checks user permissions before returning results, ensuring that restricted content (e.g., course materials not accessible to the user) is excluded from search results and only authorized content is displayed.[^7][^19]

Users can provide feedback on search results via thumbs up/down with optional comments, with the system requiring comments if thumbs down is selected.[^8]

## Screens, navigation and player

AI Tutor provides a chat-based interface where users can search for learning content by entering queries, with the system dynamically checking their access permissions to ensure results are restricted to authorized content.[^7][^19]

The chat interface includes a search or learn section where users input queries, which are processed using natural language processing to refine and contextualize the request before retrieving relevant results from vectorized content.[^20]

Users receive search results with reference URLs and content IDs for full content access, and the system handles content access based on enrollment status, redirecting enrolled users directly to specific content while requiring enrollment for unenrolled users.[^20]

The player interface supports subtitling (CC) with language names capitalized, and includes metadata tabs organized with consistent tab widths, though the design specifies larger navigation menus and gradient backgrounds.[^22]

## Provider and administration capabilities

AI Tutor is operated by platform administrators who configure access based on organizational and designation-based permissions, allowing them to enable or disable the feature for specific user groups.[^6]

Administrators manage the AI Tutor feature through configuration settings that determine user eligibility, including roles, course enrollments, and permission levels, ensuring that only authorized users can access restricted content.[^7]

The system integrates with existing access control mechanisms to verify user roles and permissions before displaying restricted content, ensuring that users only see content they are authorized to view.[^7]

## Dashboards and reporting

AI Tutor generates usage metrics such as query frequency, content access patterns, and user feedback interactions, which are collected through its integration with the iGOT platform's access control and user segmentation mechanisms.[^8][^7]

The system logs restricted content access events to maintain an audit trail, ensuring compliance with data privacy regulations and organizational policies by tracking user permissions and content retrieval.[^7]

AI Tutor does not currently provide specific dashboards or reports for administrators to monitor user feedback or content access patterns, as the feedback mechanism is limited to thumbs-up/down with optional comments but lacks aggregation capabilities.[^8][^20]

## Additional related epics and stories

| Jira issue | Why it is related | Area it touches | What it adds or changes | Dependency or independent | Sources |
|---|---|---|---|---|---|
| KB-8960 | Q8 \| AI Initiatives \| AI BOT , AI Tutor , Content transcription and Subtitling | Creation, access and consumption | Initial implementation of AI Tutor with content transcription and subtitling capabilities | Dependency for core functionality | [^20] |

AI Tutor was introduced as part of the Q8 AI Initiatives to provide a RAG-based agentic chatbot that enables precise content discovery across the iGOT platform, initially supporting content transcription and subtitling for learning paths.[^5][^20]

The feature has been configured to be enabled or disabled based on user designation and organization through an ad-hoc update in Q10, allowing administrators to tailor access to specific user groups.[^23][^6]

## End-to-end workflows

AI Tutor is a RAG-based agentic chatbot that enables learners to search and discover course content through natural language queries, with results dynamically filtered by user permissions and enrollment status.[^5][^1][^20]

1. User logs into the iGOT platform with valid credentials[^20]
2. User accesses the AI Tutor chatbot through the Search or Learn section[^20]
3. User enters a query to search or learn, which is processed by NLP to refine and contextualize[^20]
4. The system retrieves relevant content based on titles, summaries, descriptions, meta tags, competencies, departments, and designations (where applicable)[^20]
5. Results are displayed with reference URLs and content IDs for full content access[^20]
6. If the user is not enrolled, they must enroll before accessing full content; otherwise, they are redirected to specific content[^20]
7. For non-learning queries, the system displays a message: 'Apologies! I specialize in assisting with learning progress, courses, and program-specific queries. Please rephrase your query.'[^20]
8. Users can provide feedback on results using thumbs up/down with optional comments[^23]
9. If thumbs down is selected, comments are mandatory; if thumbs up, comments are not required[^23]

AI Tutor dynamically checks user permissions before returning results, ensuring only authorized users can access restricted content based on their designation and organization.[^7]

The feature is configurable per designation and organization, allowing administrators to enable or disable access based on business requirements.[^6]

AI Tutor integrates with the iGOT platform's access control mechanisms to verify user roles, course enrollments, and permission levels before displaying restricted content.[^7]

Feedback mechanisms allow users to rate search results, with mandatory comments for negative feedback to improve content relevance and user experience.[^23]

## AI Tutor: complete life cycle

![AI Tutor: complete life cycle](diagrams/a-lifecycle-6246d7e94d.svg)

_What this diagram is drawn from:_[^20][^7][^23]

AI Tutor is a RAG-based agentic chatbot that enables users to search and discover learning content through natural language queries. The system integrates with the iGOT platform to ensure seamless functionality and access control.[^5][^1]

When a user initiates the AI Tutor chatbot, they first log into the iGOT platform. The system then allows them to enter a query, which is refined using NLP to improve relevance. The chatbot searches vectorized content across the platform to retrieve results, including segmented video clips for quick learning.[^20]

The system checks the user's enrollment status and content access permissions before displaying results. If the user is enrolled, they are redirected to the specific content; otherwise, they must enroll first. Results are displayed with reference URLs and content IDs for full access.[^20][^7]

After viewing results, users can provide feedback via thumbs up or down. Thumbs up indicates satisfaction without requiring comments, while thumbs down mandates additional comments to help improve the system.[^23]

## User journey on desktop and mobile

Users access AI Tutor through the iGOT platform after logging in, with the chatbot available in a dedicated Search or Learn section within the interface.[^20]

On desktop, users enter queries via the AI Tutor component, which uses NLP to refine and contextualize the input, then searches vectorized content to retrieve relevant results including segmented video clips for quick learning. Mobile users follow a similar flow but interact through the app's interface, with the chatbot accessible via the same Search or Learn section.[^20]

The system dynamically checks user permissions before displaying results, ensuring only authorized users can access restricted content based on their enrollment, course access, and organizational designation, as defined by the platform's access control mechanisms.[^7]

If users receive results that are not relevant to learning content (e.g., events or assessments), the chatbot displays a message prompting rephrasing, while users can provide feedback via thumbs up/down with optional comments to improve search relevance.[^20][^8]

## AI Tutor: user journey

![AI Tutor: user journey](diagrams/a-journey-diagram-805b6fb00d.svg)

_What this diagram is drawn from:_[^7][^4][^8][^24]

AI Tutor is an interactive learning support system that helps users find and understand course content through natural language queries. When a user logs in and accesses the AI Tutor, they can enter questions about their courses to receive real-time clarifications and content summaries.[^24][^25]

- The system dynamically checks user permissions before returning results[^7]

1. User enters query to search for content[^4]
2. System verifies user's access to content before displaying results[^7]
3. User provides feedback on results using thumbs up/down with optional comments[^8]

## Provider journey

AI Tutor is a real-time chatbot designed for course-specific learning support, enabling users to ask questions, receive clarifications, and access content summaries within their enrolled courses.[^24][^25]

Providers configure AI Tutor by integrating it with their course content and setting up access controls to ensure only authorized users can view restricted materials, such as course-specific content and video segments.[^7][^5]

When a provider enables AI Tutor for a course, the system dynamically checks user permissions before returning results, ensuring that learners only see content they are authorized to access, such as course materials and video clips.[^7][^25]

## Technical architecture and component interactions

| Component | Responsibility | Input | Output | Connected components | Sources |
|---|---|---|---|---|---|
| AI Tutor | AI-driven content-specific chatbot | User queries | Course-specific content summaries, clarifications, and search results | sunbird-cb-portal | [^24][^25][^26] |
| Access Control Integration | Verifies user roles, course enrollments, and permission levels | User authentication and authorization data | Restricted content exclusion from search results | REQ:AI-TUTOR-CON-028 | [^7] |
| Feedback Mechanism | Provides thumbs up/down with optional comments | User interaction with search results | Feedback data for content improvement | REQ:AI-TUTOR-FR-104 | [^8] |
| Retry Logic | Handles API errors with retry based on status codes | API error responses | Retry attempts with specific error codes | REQ:AI-TUTOR-FR-109 | [^27] |

The AI Tutor is an AI-driven content-specific chatbot that enables users to ask course-specific questions, receive real-time clarifications, and access content summaries through the iGOT platform.[^24][^25]

Access control integration ensures that users can only retrieve content they are authorized to view by verifying their roles, course enrollments, and permission levels before displaying restricted content in search results.[^7]

The chatbot supports user interaction through minimize/maximize functionality, allowing learners to toggle visibility without deleting the chat session, and includes a full-screen expand option for detailed view.[^28]

Automated video transcription and multilingual subtitles are generated for video content, enabling users to search within transcriptions and access subtitles in multiple languages.[^29]

Users can provide feedback on search results via thumbs up/down with optional comments, where thumbs down requires additional comments for detailed feedback.[^8]

The system handles API errors with retry logic based on specific status codes, such as 502 errors, to ensure robustness during content retrieval operations.[^27]

## API and integration overview

No endpoints were found in the analysed code.

## Data flow and reporting life cycle

AI Tutor dynamically checks user access permissions before returning search results to ensure only authorized content is displayed, as defined in the business requirements for content access control.[^7]

User feedback on search results, including thumbs up/down with optional comments, is captured by the system to refine content relevance and user experience, as specified in the functional requirements.[^8]

The chatbot maintains a minimized state for users to temporarily hide the interface without deleting the session, with the ability to expand into a full-screen pop-up for enhanced interaction, as implemented in the component code.[^22][^28]

AI Tutor generates automated video transcriptions and subtitles for learning content, enabling users to search within transcriptions and access multilingual subtitles, as outlined in the functional requirements.[^22][^29]

## Requirement-to-implementation gap analysis

| Functional area | Original requirement | Latest requirement | Implemented behaviour | Gap | Status | Jira issue | Sources |
|---|---|---|---|---|---|---|---|
| Functional area | Original requirement | Latest requirement | Implemented behaviour | Gap | Status | Jira issue | [^7] |

The AI Tutor feature, designed to provide course-specific real-time assistance through a chatbot interface, has a significant gap in its implementation regarding user access control. The requirement states that the system must dynamically check user permissions before returning restricted content, but the code implementation shows that the chatbot does not enforce this check, leading to potential exposure of unauthorized content.[^7]

## Functional evolution: before and after

AI Tutor was introduced as a course-specific RAG-based agentic chatbot to address the need for real-time, personalized learning support within the iGOT platform. Before its implementation, the platform only had a global search chatbot (iGOT Sarthi) that lacked course-specific functionality and permission checks.[^5][^7][^26]

The core functionality of AI Tutor was enhanced to integrate with existing access control mechanisms, ensuring that users can only retrieve content they are authorized to view. This includes verifying user roles, course enrollments, and permission levels before displaying restricted content in search results.[^7]

AI Tutor now supports course-specific queries and real-time clarifications, allowing learners to ask questions about their courses and receive targeted responses. This functionality was added to improve the learning experience and reduce the need for manual assistance.[^24][^30]

The player interface for AI Tutor includes metadata tabs, a gradient background, and a subtitling menu (CC) that is explicitly visible in the player. These features were added to improve user experience and accessibility, particularly for video content.[^22]

AI Tutor also introduced feedback mechanisms such as thumbs up/down with optional comments, enabling users to rate search results and provide input for continuous improvement. This feature was added to enhance user engagement and refine the chatbot's responses over time.[^8]

## Dependencies and external integrations

AI Tutor requires seamless integration with the iGOT platform to ensure compatibility and smooth adoption without disrupting existing workflows.[^10][^31]

The AI Tutor chatbot dynamically checks user permissions before returning search results, ensuring only authorized users can access restricted content such as course materials.[^7]

AI Tutor supports automated transcription and subtitling in supported languages only, as defined by the functional requirements.[^32]

The AI Tutor is designed to work with Google for backend development and support, as part of a collaboration agreement.[^33]

AI Tutor integrates with external APIs including HYPR4 and Google services to provide seamless functionality.[^11]

The AI Tutor chatbot uses a RAG-based agentic approach with NLP to enable precise content discovery across the iGOT platform.[^5]

AI Tutor allows users to search across course content using titles, summaries, descriptions, meta tags, competencies, departments, designations, and video transcriptions.[^17][^18]

## Business value and platform impact

AI Tutor provides learners with contextual search capabilities across course content, enabling them to find relevant information based on titles, summaries, descriptions, meta tags, competencies, departments, designations, and video transcriptions without requiring manual navigation.[^17][^18]

The feature ensures that only authorized users can access restricted course content by dynamically checking user permissions against the iGOT platform's access control mechanisms, thereby preventing unauthorized exposure of sensitive materials.[^7]

AI Tutor supports multilingual content transcription and subtitling for supported languages, enhancing accessibility for learners who require language-specific resources while maintaining compliance with data privacy regulations.[^32]

The implementation of AI Tutor was designed in collaboration with Google, which provided backend development and support, ensuring seamless integration with the iGOT platform's infrastructure and leveraging Google's expertise in natural language processing.[^33]

AI Tutor's integration with external APIs (HYPR4 and Google services) ensures that the chatbot can operate within the iGOT ecosystem without disrupting existing workflows, maintaining data privacy and security standards.[^11]

For providers and administrators, AI Tutor offers real-time content discovery and search capabilities that streamline the process of identifying and delivering relevant learning materials to learners, reducing the time spent on manual content curation.[^13]

The feature has been partially implemented, with the chatbot available for learners but currently not displayed on the player screen in mobile-responsive views, indicating a need for further refinement in the user interface.[^34][^35]

## Comparison with similar features

| Capability | AI Tutor | Similar feature | Difference | Sources |
|---|---|---|---|---|
| Capability | AI Tutor | Similar feature | Difference | [^5] |

The AI Tutor is a RAG-based agentic chatbot that enables learners to search across course content using natural language queries, with results dynamically filtered by user permissions to ensure only authorized content is shown.[^5][^7]

## Current functional state

AI Tutor is a RAG-based agentic chatbot that enables learners to search across course content using titles, summaries, descriptions, meta tags, competencies, departments, designations, and video transcriptions, while dynamically checking user permissions to ensure only authorized content is returned.[^5][^17][^7]

The system integrates with the iGOT platform's access control mechanisms to verify user roles, course enrollments, and permission levels before displaying restricted content, ensuring that unauthorized users cannot retrieve restricted course data.[^7]

## Known limitations and pending enhancements

AI Tutor is a RAG-based agentic chatbot that integrates with the iGOT platform to provide seamless content search and transcription services, but it is currently unavailable on the player screen for learners.[^34][^35][^5]

## Key observations and recommendations

AI Tutor is a RAG-based agentic chatbot integrated with the iGOT platform that enables users to search across course content using natural language queries, with results dynamically filtered by user permissions to ensure only authorized content is displayed.[^5][^7][^17]

## Jira and document traceability matrix

| Requirement | Statement | Jira issue | Document | Check against the code | Sources |
|---|---|---|---|---|---|
| AI-TUTOR-BR-001 | Seamless Integration: Ensuring compatibility with the iGOT platform allows for smooth adoption without disrupting existing workflows. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^10][^36] |
| AI-TUTOR-BR-002 | The purpose of the Learner Pathway feature is to enable structured, goal-oriented learning by guiding learners through a predefined sequence of learning milestones. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^37][^38] |
| AI-TUTOR-CON-001 | Allow Content Creators to design customized pathways with up to five milestones, mixing mandatory and optional courses. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^39][^40] |
| AI-TUTOR-CON-002 | Every milestone must contain at least one mandatory course. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^41][^42] |
| AI-TUTOR-CON-003 | A pre-assessment is mandatory and appears before Milestone 1. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^43][^42] |
| AI-TUTOR-CON-004 | Editing restrictions apply once a pathway is made Live—only limited metadata can be updated. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^44][^42] |
| AI-TUTOR-CON-005 | Validation: Each milestone must contain at least one mandatory course. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^45][^46] |
| AI-TUTOR-CON-006 | BR-3: Description and Learning Outcome must support up to 1000 chars. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^47][^48] |
| AI-TUTOR-CON-007 | BR-4: Image upload must accept JPG/JPEG/PNG up to 2MB, with thumbnail preview. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^49][^48] |
| AI-TUTOR-CON-008 | BR-15: At least one mandatory course is required for every milestone. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^50][^51] |
| AI-TUTOR-CON-009 | BR-20: Assessment unlocks only after mandatory items are completed. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^52][^51] |
| AI-TUTOR-CON-010 | BR-25: Assessment unlocks only when all mandatory courses are completed. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^53][^54] |
| AI-TUTOR-CON-011 | BR-32: Assessment unlocks only after mandatory courses are completed. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^55][^56] |
| AI-TUTOR-CON-012 | If a milestone has zero mandatory courses, show warning: “Milestone must contain at least one mandatory course.” Removing a course requires confirmation. | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^57][^58] |
| AI-TUTOR-CON-013 | Assessment unlocks only after all mandatory courses in that milestone are completed. | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^59][^58] |
| AI-TUTOR-CON-014 | A milestone unlocks only after previous milestone’s mandatory courses and assessment are completed. | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^60][^61] |
| AI-TUTOR-CON-015 | Each pathway can have up to five levels, with each level containing a combination of mandatory and optional courses. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^62][^63] |
| AI-TUTOR-CON-016 | The SPV Publisher enters required path details, receives real-time field validations and error messages, can save progress as a draft at any time, and proceeds to the next step only when all mandatory inputs are valid. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^64][^65] |
| AI-TUTOR-CON-017 | Duplicate titles are not allowed. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^66][^65] |
| AI-TUTOR-CON-018 | At least one learning outcome must be provided. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^67][^65] |
| AI-TUTOR-CON-019 | User cannot proceed to Step 2: Learning Structure unless all mandatory fields are valid. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^68][^69] |
| AI-TUTOR-CON-020 | Courses must appear under their assigned milestones only. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^70][^71] |
| AI-TUTOR-CON-021 | At least one valid access/visibility configuration must be defined before publishing the learning path. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^72][^73] |
| AI-TUTOR-CON-022 | All other fields must be read-only. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^74][^75] |
| AI-TUTOR-CON-023 | A milestone unlocks only when all mandatory courses and the assessment of the previous milestone are completed. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^76][^77] |
| AI-TUTOR-CON-024 | Mandatory courses are clearly marked with a Mandatory tag and cannot be skipped. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^78][^77] |
| AI-TUTOR-CON-025 | Mandatory learning items cannot be skipped. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^79][^80] |
| AI-TUTOR-CON-026 | Shared links must open a read-only, verifiable view. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^81][^82] |
| AI-TUTOR-CON-027 | Learner progression must not be rolled back due to certificate-generation errors. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^83][^84] |
| AI-TUTOR-CON-028 | When a user queries the chatbot, it should dynamically check the user's content access permissions and return results only from content they are authorized to view. | KB-9943 | – | Not checked | [^7][^19] |
| AI-TUTOR-CON-029 | The automated transcription and subtitling feature will be available in supported languages only. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^32][^85] |
| AI-TUTOR-CON-030 | A Learning Pathway can contain up to 5 milestones. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^86][^42] |
| AI-TUTOR-CON-031 | BR-7: Admin can add up to 5 milestones. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^87][^51] |
| AI-TUTOR-CON-032 | BR-22: Admin cannot alter these rules; they are derived automatically. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^88][^54] |
| AI-TUTOR-CON-033 | Draft saving within structure requires at least one milestone. | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^89][^90] |
| AI-TUTOR-CON-034 | Enforce character-limit validations (title 255, description 2000, instructions 1000) and block publish when required fields are missing. | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^91][^90] |
| AI-TUTOR-CON-035 | Allow adding milestones via “Add new milestone” (default name “Milestone X”, description up to 1000 chars), editing milestone name (max 70 chars) and other settings, drag-and-drop reordering with automatic renumbering, expand/collapse, and deletion with confirmation and automatic re-adjustment. | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^92][^90] |
| AI-TUTOR-CON-036 | Enforce that only courses with public access are visible. | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^93][^58] |
| AI-TUTOR-CON-037 | A maximum of five levels can be created per learner pathway | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^94][^95] |
| AI-TUTOR-CON-038 | The user can save the learning path as a draft or preview a read-only version before publishing. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^96][^97] |
| AI-TUTOR-CON-039 | Allows the SPV Publisher to review a read-only, learner-facing view of the complete learning pathway to verify structure, sequencing, assessments, progression rules, and overall presentation before publishing. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^98][^99] |
| AI-TUTOR-CON-040 | Preview mode is strictly read-only; no fields, milestones, courses, or assessments can be edited. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^100][^71] |
| AI-TUTOR-CON-041 | The learning path can only be published once valid access settings are applied. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^101][^102] |
| AI-TUTOR-CON-042 | Only users meeting the configured visibility criteria can see the learning path in listings or search results. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^103][^73] |
| AI-TUTOR-CON-043 | Only eligible users (based on configured rules) can enroll in the learning path. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^104][^73] |
| AI-TUTOR-CON-044 | Learners can start or consume the learning path only after successful enrollment and if access permissions allow. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^105][^73] |
| AI-TUTOR-CON-045 | Learners can view only those learning pathways for which they meet the configured access and visibility criteria. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^106][^107] |
| AI-TUTOR-CON-046 | Each assessment allows a maximum of 5 attempts. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^108][^80] |
| AI-TUTOR-CON-047 | Each milestone achievement can be earned only once per learner, even if the milestone is revisited. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^109][^82] |
| AI-TUTOR-CON-048 | Only completed and issued achievements/certificates can be downloaded or shared. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^110][^82] |
| AI-TUTOR-CON-049 | ├── components/viewer-top-bar/ (isLearningPathway-gated mandatory-only progress label) | README-03 | – | Not checked | [^111][^112] |
| AI-TUTOR-FR-001 | The user must enroll manually by clicking the "Enroll" button on the TOC page. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9), [KB: 8960 \| Q8 \| iGOT AI, AI Tutor, Content Transcription and Subtitling \| Taranto & HYPR4 \|12th April](https://karmayogibharat.atlassian.net/wiki/pages/viewpage.action?pageId=348323859) | Not checked | [^113][^114][^115][^116] |
| AI-TUTOR-FR-002 | Users should be able to log in to iGOT with valid credentials before accessing any chatbot functionalities. | Not documented | [KB_FRS_AITutor \| Content Transcription and subtitling](https://karmayogibharat.atlassian.net/wiki/x/LYDXF?atlOrigin=eyJpIjoiNWQ0MmQ3ZTQ1MDU1NDA4OWJlZTE5MTM2NjQ2Yzk5YzUiLCJwIjoiYyJ9) | Not checked | [^117][^118] |
| AI-TUTOR-FR-003 | The chatbot should provide AI-powered content discovery based on user queries using NLP. | Not documented | [KB_FRS_AITutor \| Content Transcription and subtitling](https://karmayogibharat.atlassian.net/wiki/x/LYDXF?atlOrigin=eyJpIjoiNWQ0MmQ3ZTQ1MDU1NDA4OWJlZTE5MTM2NjQ2Yzk5YzUiLCJwIjoiYyJ9) | Not checked | [^14][^118] |
| AI-TUTOR-FR-004 | The chatbot should fetch vectorized search results with direct links to specific content. | Not documented | [KB_FRS_AITutor \| Content Transcription and subtitling](https://karmayogibharat.atlassian.net/wiki/x/LYDXF?atlOrigin=eyJpIjoiNWQ0MmQ3ZTQ1MDU1NDA4OWJlZTE5MTM2NjQ2Yzk5YzUiLCJwIjoiYyJ9) | Not checked | [^119][^118] |
| AI-TUTOR-FR-005 | AI Tutor chatbot should provide course-specific guidance, including Socratic and storytelling learning styles. | Not documented | [KB_FRS_AITutor \| Content Transcription and subtitling](https://karmayogibharat.atlassian.net/wiki/x/LYDXF?atlOrigin=eyJpIjoiNWQ0MmQ3ZTQ1MDU1NDA4OWJlZTE5MTM2NjQ2Yzk5YzUiLCJwIjoiYyJ9) | Not checked | [^120][^118] |
| AI-TUTOR-FR-006 | The chatbot should handle non-learning queries by providing an appropriate message. | Not documented | [KB_FRS_AITutor \| Content Transcription and subtitling](https://karmayogibharat.atlassian.net/wiki/x/LYDXF?atlOrigin=eyJpIjoiNWQ0MmQ3ZTQ1MDU1NDA4OWJlZTE5MTM2NjQ2Yzk5YzUiLCJwIjoiYyJ9) | Not checked | [^121][^118] |
| AI-TUTOR-FR-007 | Users should be able to search within transcriptions for keywords or phrases. | Not documented | [KB_FRS_AITutor \| Content Transcription and subtitling](https://karmayogibharat.atlassian.net/wiki/x/LYDXF?atlOrigin=eyJpIjoiNWQ0MmQ3ZTQ1MDU1NDA4OWJlZTE5MTM2NjQ2Yzk5YzUiLCJwIjoiYyJ9), [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^122][^29][^9][^85] |
| AI-TUTOR-FR-008 | AI-powered subtitles should be generated in multiple languages. | Not documented | [KB_FRS_AITutor \| Content Transcription and subtitling](https://karmayogibharat.atlassian.net/wiki/x/LYDXF?atlOrigin=eyJpIjoiNWQ0MmQ3ZTQ1MDU1NDA4OWJlZTE5MTM2NjQ2Yzk5YzUiLCJwIjoiYyJ9) | Not checked | [^123][^29] |
| AI-TUTOR-FR-009 | Users should have seamless integration with the iGOT platform to access all functionalities. | Not documented | [KB_FRS_AITutor \| Content Transcription and subtitling](https://karmayogibharat.atlassian.net/wiki/x/LYDXF?atlOrigin=eyJpIjoiNWQ0MmQ3ZTQ1MDU1NDA4OWJlZTE5MTM2NjQ2Yzk5YzUiLCJwIjoiYyJ9) | Not checked | [^31][^29] |
| AI-TUTOR-FR-010 | Ensure progression is governed through mandatory level assessments and pre-assessment. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^124][^40] |
| AI-TUTOR-FR-011 | Each milestone includes one mandatory assessment. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^125][^42] |
| AI-TUTOR-FR-012 | ✔ Course selection (mandatory/optional logic, search, filters, pagination) | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways), [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^126][^127][^128] |
| AI-TUTOR-FR-013 | Pre-assessment mandatory → unlocks Milestone 1 | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^129][^130] |
| AI-TUTOR-FR-014 | Mandatory courses must be completed to access assessment | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^131][^130] |
| AI-TUTOR-FR-015 | BR-1: The system must allow entry of Title, Description, Learning Outcome, and Image. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^132][^48] |
| AI-TUTOR-FR-016 | BR-2: Title must be unique, 10–70 chars, and support allowed character set. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^133][^48] |
| AI-TUTOR-FR-017 | BR-6: “Save Draft & Exit” must save incomplete data. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^134][^48] |
| AI-TUTOR-FR-018 | BR-10: Deleting a milestone must show confirmation popup. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^135][^51] |
| AI-TUTOR-FR-019 | BR-13: Course cards must show thumbnail, name, date, mandatory/optional tag. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^136][^51] |
| AI-TUTOR-FR-020 | BR-17: Pre-assessment must be configured once and appear before Milestone 1. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^137][^51] |
| AI-TUTOR-FR-021 | BR-18: Every milestone must have exactly one assessment. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^138][^51] |
| AI-TUTOR-FR-022 | BR-21: Lock/unlock rules must be displayed clearly. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^139][^54] |
| AI-TUTOR-FR-023 | BR-27: Save Draft must store access settings. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^140][^141] |
| AI-TUTOR-FR-024 | BR-30: Locked milestones must show lock icon and message: | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^142][^56] |
| AI-TUTOR-FR-025 | BR-31: Mandatory course items must show “Mandatory” tag. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^143][^56] |
| AI-TUTOR-FR-026 | BR-47: Achievement and certificate must support download and social sharing. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^144][^145] |
| AI-TUTOR-FR-027 | Enable organizations to create organized and step-by-step learning journeys using milestones, mandatory/optional content, and assessments. | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^146][^147] |
| AI-TUTOR-FR-028 | Use lock and unlock rules so learners follow the defined sequence and complete all mandatory requirements. | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^148][^147] |
| AI-TUTOR-FR-029 | Provide fields to create the Learning Path: Title (mandatory, 10–70 chars, supports allowed characters; duplicate title check with message “A path with this name already exists.”), Description (mandatory, multi-line, visible counter, max 1000 chars), Learning Outcome (rich text editor, mandatory, max 1000 chars, formatting: bold/italic/underline/bullets/numbering/font size), and Image Upload (mandatory, JPG/JPEG/PNG, max 2MB, preview, replace/remove, validations for missing/wrong format/oversize). | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^149][^90] |
| AI-TUTOR-FR-030 | Next → Learning Structure validates mandatory metadata (title, description, outcome, image) before moving to Step 2. | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^150][^90] |
| AI-TUTOR-FR-031 | Changes within milestone must auto-save when saved. | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^151][^90] |
| AI-TUTOR-FR-032 | Allow selecting courses via checkbox; selected courses appear as reorderable pills with thumbnail, tag (Mandatory/Optional), remove option, and support marking courses as Mandatory or Optional. | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^152][^58] |
| AI-TUTOR-FR-033 | Support Pre-assessment (not linked to milestones; mandatory by default; must be completed before Milestone 1) and Milestone assessments (each milestone has assessment settings). | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^153][^58] |
| AI-TUTOR-FR-034 | Provide clear visual cues: lock icons, “Locked” labels, stepper with filled/blank circles, mandatory tags, and messages when locked content is accessed: “This content is locked. | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^154][^61] |
| AI-TUTOR-FR-035 | Learning Path list must show columns (Path Name, Total Content, Content Type, Created By, Created On, Actions) with pagination (10/20/30/50), sorting, Live/Draft tabs, and search (min 2 chars, partial match). | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^155][^61] |
| AI-TUTOR-FR-036 | Actions menu (3-dot) must support Edit (with restricted editable metadata for live paths) and Delete (confirmation modal). | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^156][^61] |
| AI-TUTOR-FR-037 | Assignment of mandatory and optional courses within each level | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^157][^158] |
| AI-TUTOR-FR-038 | Each level contains a mandatory assessment that learners must pass, along with completing required courses, to progress. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^159][^63] |
| AI-TUTOR-FR-039 | Each level requires a mandatory assessment; progression is not possible without passing it | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^160][^95] |
| AI-TUTOR-FR-040 | Optional courses do not affect level clearance unless explicitly defined as mandatory | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^161][^95] |
| AI-TUTOR-FR-041 | Should have SPV Publisher role | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^162][^65][^102][^163] |
| AI-TUTOR-FR-042 | Mandatory and must be unique. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^164][^65] |
| AI-TUTOR-FR-043 | Length must be between 10 and 70 characters. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^165][^65] |
| AI-TUTOR-FR-044 | Allows content creators to design and manage milestone-based learning structures by adding, organizing, and configuring milestones, courses, and assessments—ensuring learners progress through mandatory content, complete assessments, and unlock achievements and certificates in a controlled, structured pathway. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^166][^167] |
| AI-TUTOR-FR-045 | Each milestone allows selection and management of mandatory and optional courses using search, filters, pagination, and sorting. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^168][^97] |
| AI-TUTOR-FR-046 | A mandatory pre-assessment is configured at the top and must be completed before Milestone 1. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^169][^97] |
| AI-TUTOR-FR-047 | Each milestone contains its own assessment, which must be completed to unlock the next milestone. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^170][^97] |
| AI-TUTOR-FR-048 | Validation messages guide the user when required configurations (mandatory courses, assessment details) are missing. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^171][^97] |
| AI-TUTOR-FR-049 | Should have SPV Publish leader role | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^172][^99] |
| AI-TUTOR-FR-050 | Mandatory and optional courses are clearly labeled, and milestone numbers are shown. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^173][^99] |
| AI-TUTOR-FR-051 | All previewed information must be pulled from the latest saved draft of the Learning Path. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^174][^71] |
| AI-TUTOR-FR-052 | Milestones must be displayed in the configured sequence with correct numbering. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^175][^71] |
| AI-TUTOR-FR-053 | Pre-assessment must always appear before Milestone 1. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^176][^71] |
| AI-TUTOR-FR-054 | Exactly one assessment must appear after each milestone. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^177][^71] |
| AI-TUTOR-FR-055 | Assessments remain locked until all mandatory courses in the corresponding milestone are completed. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^178][^71][^80] |
| AI-TUTOR-FR-056 | Mandatory and Optional course labels must be displayed accurately. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^179][^71] |
| AI-TUTOR-FR-057 | Lock icons must reflect the configured eligibility and completion logic. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^180][^71] |
| AI-TUTOR-FR-058 | Estimated duration, content counts (modules, videos, PDFs), and assessment indicators must be auto-calculated from selected content. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^181][^71] |
| AI-TUTOR-FR-059 | Access Control must follow the same behavior, options, and logic as the existing iGOT platform access settings. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^182][^102] |
| AI-TUTOR-FR-060 | Users outside the eligibility criteria must see an appropriate restriction message. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^183][^73] |
| AI-TUTOR-FR-061 | Changes to access settings must be saved before the learning path can be published. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^184][^73] |
| AI-TUTOR-FR-062 | Learning Paths must be categorized strictly under Live or Draft tabs based on their status. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^185][^75] |
| AI-TUTOR-FR-063 | Total Content must be auto-calculated as the sum of: | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^186][^75] |
| AI-TUTOR-FR-064 | If no match is found, an appropriate empty state must be shown. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^187][^75] |
| AI-TUTOR-FR-065 | User-selected page size (10, 20, 30, 50) must persist during navigation within the session. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^188][^75] |
| AI-TUTOR-FR-066 | Pagination must accurately reflect the total count (e.g., “1–10 of 86”). | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^189][^75] |
| AI-TUTOR-FR-067 | Delete action must always require explicit confirmation via popup. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^190][^75] |
| AI-TUTOR-FR-068 | If the Learning Path has enrolled learners, the confirmation popup must be shown (mandatory). | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^191][^75] |
| AI-TUTOR-FR-069 | After successful deletion, the list must refresh automatically. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^192][^75] |
| AI-TUTOR-FR-070 | The user must remain on the Learning Path List page. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^193][^75] |
| AI-TUTOR-FR-071 | Filter selection must update results dynamically without page refresh. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^194][^195] |
| AI-TUTOR-FR-072 | Skeleton loading must appear while pathways are being fetched. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^196][^195] |
| AI-TUTOR-FR-073 | Empty state must be shown if no pathways match the selected filters. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^197][^195] |
| AI-TUTOR-FR-074 | Pathway data (title, image, milestones, description) must remain consistent across Landing Page, Explore Page, and Detail Page views. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^198][^195] |
| AI-TUTOR-FR-075 | Helps learners clearly understand pathway progression, mandatory requirements, and unlocking rules by visually indicating locked/unlocked milestones, assessments, and completion status—so they know exactly what to complete next to progress through the learning pathway. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^199][^77] |
| AI-TUTOR-FR-076 | Assessments remain locked until all mandatory items in the milestone are completed. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^200][^77] |
| AI-TUTOR-FR-077 | All milestones must be locked when a learner first views the pathway. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^201][^80] |
| AI-TUTOR-FR-078 | All mandatory courses in the previous milestone are completed, and | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^202][^80] |
| AI-TUTOR-FR-079 | Unlocking of milestones and assessments must happen automatically without manual refresh. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^203][^80] |
| AI-TUTOR-FR-080 | Incomplete mandatory items block both assessment access and next-milestone unlock. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^204][^80] |
| AI-TUTOR-FR-081 | After exhausting attempts, a 7-day cool-off period must be enforced before retry. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^205][^80] |
| AI-TUTOR-FR-082 | Locked milestones and assessments must show a lock icon and “Locked” label. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^206][^80] |
| AI-TUTOR-FR-083 | Completed milestones must show a filled (orange) circle and completed status. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^207][^80] |
| AI-TUTOR-FR-084 | Current and incomplete milestones must show an empty circle in the stepper. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^208][^80] |
| AI-TUTOR-FR-085 | Clicking a locked milestone, course, or assessment must show: | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^209][^80] |
| AI-TUTOR-FR-086 | Progress indicators at item, milestone, and pathway level must always remain in sync with actual completion data. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^210][^211] |
| AI-TUTOR-FR-087 | When a learner completes all mandatory courses and the assessment of a milestone, a congratulatory achievement pop-up is displayed. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^212][^213] |
| AI-TUTOR-FR-088 | All mandatory courses in the milestone are completed, and | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^214][^82] |
| AI-TUTOR-FR-089 | The congratulatory pop-up must appear immediately after milestone completion. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^215][^82] |
| AI-TUTOR-FR-090 | Each certificate must have a unique certificate number. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^216][^82] |
| AI-TUTOR-FR-091 | QR code must map to a verifiable certificate record in the system. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^217][^82] |
| AI-TUTOR-FR-092 | Karma points value (X) must be configurable by the system/admin. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^218][^82] |
| AI-TUTOR-FR-093 | Certificate and achievement data must remain immutable after issuance (no edits allowed). | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^219][^84] |
| AI-TUTOR-FR-094 | If certificate generation fails, the system must retry and notify the learner with a non-blocking message. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^220][^84] |
| AI-TUTOR-FR-095 | The user interface shall be implemented using software packages like Java applet, MS Frontpage, Enterprise Java beans, etc on the following languages | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^221][^222] |
| AI-TUTOR-FR-096 | The system shall use the HTTPS protocol(s) and TCP/IP protocol suite for communication over the intranet. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^223][^224] |
| AI-TUTOR-FR-097 | The user must have an SSL certificate licensing registered web browser. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^225][^224] |
| AI-TUTOR-FR-098 | The system shall have operations to protect the database from being corrupted or accidentally altered during a system failure. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^226][^227] |
| AI-TUTOR-FR-099 | Upon the introduction of the Designation based recommendation, the system portability remains constant, The application and introduced feature are Windows/Linux-based and should be compatible with other systems. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^228][^229] |
| AI-TUTOR-FR-100 | The end-user part is fully portable and any system using any web browser should be able to use the features of the application. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^230][^229] |
| AI-TUTOR-FR-101 | This chatbot should be capable of understanding user queries and retrieving relevant content from a global database to enhance the learning experience. | KB-8926, KB-9831 | – | Not checked | [^231][^232][^233] |
| AI-TUTOR-FR-102 | Proposed Enhancement: Users should be able to search across the entire course content using the AI tutor, enabling more comprehensive and contextual search results. | KB-9941, KB-10093 | – | Not checked | [^234][^235][^236] |
| AI-TUTOR-FR-103 | The chatbot should provide accurate and helpful responses to improve user engagement and learning outcomes. | KB-9832, KB-8927 | – | Not checked | [^237][^238][^239] |
| AI-TUTOR-FR-104 | Users should be able to provide feedback on search results using thumbs up and down, with the option to add comments in AI global search and AI tutor. | KB-9890, KB-10092 | – | Not checked | [^8][^240][^23] |
| AI-TUTOR-FR-105 | Size of PDF and Video thumbnails should be small | KB-9889 | – | Not checked | [^241][^242] |
| AI-TUTOR-FR-106 | Users should be able to select "Storytelling" as their preferred learning style and initiate a conversation with the AI tutor to address course-specific queries in that mode. | KB-10094, KB-9942 | – | Not checked | [^243][^244][^245] |
| AI-TUTOR-FR-107 | When a user’s query yields no relevant results within the iGOT content universe, the system should automatically query internet sources using the content retrieval API provid.ed by the HYPR4 team. | KB-9944, KB-10095 | – | Not checked | [^246][^247][^248] |
| AI-TUTOR-FR-108 | Need to add minimize functionality for the Global Search Chatbot. | KB-10472 | – | Not checked | [^22][^249] |
| AI-TUTOR-FR-109 | Retry option should be based on API status : Please talk to SAI for the error code(Could be 502) | KB-10474 | – | Not checked | [^27][^250] |
| AI-TUTOR-FR-110 | Disable all the AI features like - AI Tutor, AI Sarthi etc | [KB-13697](https://karmayogibharat.atlassian.net/browse/KB-13697) | – | Not checked | [^251][^252] |
| AI-TUTOR-FR-111 | The “Show All” button should be removed when there is no Learning Pathways available. | [KB-13155](https://karmayogibharat.atlassian.net/browse/KB-13155) | – | Not checked | [^253][^254] |
| AI-TUTOR-FR-112 | Access to AI Tutor and Chatbot Search will be configurable based on designation and organization, allowing the feature to be enabled or disabled as required. | [KB-12361](https://karmayogibharat.atlassian.net/browse/KB-12361) | – | Not checked | [^6][^255][^256] |
| AI-TUTOR-FR-113 | FAQ chatbot will be merged with iGOT AI, where Issues and information tabs will be there in it as it is. | [KB-8960](https://karmayogibharat.atlassian.net/browse/KB-8960) | – | Not checked | [^257][^258] |
| AI-TUTOR-FR-114 | User-Centric Approach: Offering interactive learning support and real-time assistance creates a personalized experience. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^259][^36] |
| AI-TUTOR-FR-115 | Collaboration with External Partner: The project will be delivered in collaboration with Google, which will be responsible for backend development and support. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^33][^36] |
| AI-TUTOR-FR-116 | The project will be developed in collaboration with “Google” responsible for backend development and support. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^260][^261] |
| AI-TUTOR-FR-117 | Users will have internet access to interact with the chatbot. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^262][^261] |
| AI-TUTOR-FR-118 | The user will be registered on the iGOT platform. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^263][^261] |
| AI-TUTOR-FR-119 | Content will be available in a structured format for indexing and retrieval. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^264][^261] |
| AI-TUTOR-FR-120 | Integration with external APIs (HYPR4, Google services) will be seamless. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^11][^261] |
| AI-TUTOR-FR-121 | No PIA of users will be shared with HYPR4 and Google services. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^12][^261] |
| AI-TUTOR-FR-122 | RC (Restricted content) will be available based on authentication. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^265][^261] |
| AI-TUTOR-FR-123 | UI development/integration of a RAG-based agentic chatbot that leverages NLP to enable precise and targeted content discovery across the platform. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^5][^266] |
| AI-TUTOR-FR-124 | The chatbot will assist users in finding relevant learning materials, including textual content and video clips, ensuring an intuitive and efficient search experience. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^267][^266][^268] |
| AI-TUTOR-FR-125 | This AI-powered course tutor will allow users to ask course-specific questions, receive clarifications, and access content summaries, enhancing their learning experience. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^24][^266][^268] |
| AI-TUTOR-FR-126 | The chatbot will provide real-time support and assist users in discovering relevant learning materials, including textual content and segmented video clips, ensuring an intuitive and efficient search and learning process. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^25][^266][^268] |
| AI-TUTOR-FR-127 | Learning styles will be Socratic and Storytelling. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^269][^266] |
| AI-TUTOR-FR-128 | Enables users to search, summarize, and reference key topics. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^270][^266][^268] |
| AI-TUTOR-FR-129 | Supports speaker identification and time-synced captions for clarity. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^271][^9][^268] |
| AI-TUTOR-FR-130 | Enables learners from different geographical regions to access content in their preferred language. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^272][^9][^85] |
| AI-TUTOR-FR-131 | Users can ask course-specific queries and get real-time clarifications. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^30][^9][^85] |
| AI-TUTOR-FR-132 | Enables text-based content access for learners with low internet bandwidth. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^273][^9][^85] |
| AI-TUTOR-FR-133 | Allows customization of subtitle fonts, sizes, and colors for better readability. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^274][^9][^85] |
| AI-TUTOR-FR-134 | The existing FAQ chatbot icon will be merged with iGOT AI | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9), [KB_FRS_AITutor \| Content Transcription and subtitling](https://karmayogibharat.atlassian.net/wiki/x/LYDXF?atlOrigin=eyJpIjoiNWQ0MmQ3ZTQ1MDU1NDA4OWJlZTE5MTM2NjQ2Yzk5YzUiLCJwIjoiYyJ9) | Not checked | [^275][^9][^118] |
| AI-TUTOR-FR-135 | Issues and Information queries tabs will be merged in the iGOT AI chatbot as separate chat windows as per UI | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^276][^9] |
| AI-TUTOR-FR-136 | Develop a RAG-based agentic chatbot that leverages NLP to enable precise and targeted content discovery across the platform. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^1][^268] |
| AI-TUTOR-FR-137 | The user can see and access the iGOTSarthi chatbot. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^13][^277] |
| AI-TUTOR-FR-138 | The user can enter a query to search or learn. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^21][^277] |
| AI-TUTOR-FR-139 | Users can search for content based on titles, summaries, descriptions, meta tags, competencies, departments, and designations (where applicable). | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^17][^277] |
| AI-TUTOR-FR-140 | Response/results will be fetched from 3rd Party API shared by “Google Team” | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^278][^277] |
| AI-TUTOR-FR-141 | If the user clicks on any link of Content then the user will be redirected to a specific area and duration of the video/content (All type of content) by an automated enrollment process. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^279][^277] |
| AI-TUTOR-FR-142 | Existing FAQ BOT will be integrated with AI-Driven “iGOT Sarthi” as per design. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^280][^281] |
| AI-TUTOR-FR-143 | The user can access the GyanSarthi/AI Tutor chatbot from the Course TOC & Resources/player page. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^2][^282] |
| AI-TUTOR-FR-144 | The chatbot is designed for interactive learning support through conversation. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^283][^282] |
| AI-TUTOR-FR-145 | Once enrolled, the user can start the conversation seamlessly. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^3][^284] |
| AI-TUTOR-FR-146 | The user can enter queries to search for content or request clarifications. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^4][^285] |
| AI-TUTOR-FR-147 | Users can search for information based on: | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^18][^285] |
| AI-TUTOR-FR-148 | Users can select the learning style as per choice to start a conversation or learn things. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^286][^285] |
| AI-TUTOR-FR-149 | Learning style categories will be shared by the Google team. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^287][^285] |
| AI-TUTOR-FR-150 | Users can select any learning style and start conversations | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^288][^285] |
| AI-TUTOR-FR-151 | If the user does not select a learning style, there will not be any applied learning style. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^289][^285] |
| AI-TUTOR-FR-152 | If the user clicks on any link of Content then the user will be redirected to a specific area and duration of the video/content (All type of content). | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^290][^291] |
| AI-TUTOR-FR-153 | If the user selects the Learning style categories then the results/responses will be based on the selected category. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^292][^291] |
| AI-TUTOR-FR-154 | Transcription will be placed as the first section of the player page as per UI. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^293][^294] |
| AI-TUTOR-FR-155 | Once enrolled, the user can access both subtitling and transcription seamlessly. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^15][^114] |
| AI-TUTOR-FR-156 | If already enrolled, the user can immediately view transcription and subtitles. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^295][^114] |
| AI-TUTOR-FR-157 | Users can click on any word within the transcription. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^296][^297] |
| AI-TUTOR-FR-158 | Users can revisit and replay segmented video clips for quick learning. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^298][^297] |
| AI-TUTOR-FR-159 | Users can input queries for content search using titles, summaries, descriptions, and meta tags. | Not documented | [KB_FRS_AITutor \| Content Transcription and subtitling](https://karmayogibharat.atlassian.net/wiki/x/LYDXF?atlOrigin=eyJpIjoiNWQ0MmQ3ZTQ1MDU1NDA4OWJlZTE5MTM2NjQ2Yzk5YzUiLCJwIjoiYyJ9) | Not checked | [^16][^118] |
| AI-TUTOR-FR-160 | FAQ chatbot to be integrated with iGOT AI chatbot section on learner portal | Not documented | [KB_FRS_AITutor \| Content Transcription and subtitling](https://karmayogibharat.atlassian.net/wiki/x/LYDXF?atlOrigin=eyJpIjoiNWQ0MmQ3ZTQ1MDU1NDA4OWJlZTE5MTM2NjQ2Yzk5YzUiLCJwIjoiYyJ9) | Not checked | [^299][^118] |
| AI-TUTOR-FR-161 | BR-8: Milestones can be renamed (≤70 chars). | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^300][^51] |
| AI-TUTOR-FR-162 | BR-9: Milestones can be reordered using drag-and-drop. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^301][^51] |
| AI-TUTOR-FR-163 | BR-12: Admin can search, filter, and select courses. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^302][^51] |
| AI-TUTOR-FR-164 | BR-14: Prevent duplicate course selection in a milestone. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^303][^51] |
| AI-TUTOR-FR-165 | BR-16: Selected courses appear as pills with reorder & remove options. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^304][^51] |
| AI-TUTOR-FR-166 | BR-19: Assessment contains title, score, duration, type, attempts, instructions. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^305][^51] |
| AI-TUTOR-FR-167 | BR-26: Configure learner access per existing platform rules. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^306][^141] |
| AI-TUTOR-FR-168 | BR-28: Publish makes the pathway visible to selected learners. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^307][^141] |
| AI-TUTOR-FR-169 | BR-29: Learner sees Pre-assessment → Milestone 1 → Milestone 2 → … | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^308][^56] |
| AI-TUTOR-FR-170 | BR-33: Completing a milestone triggers an achievement pop-up. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^309][^56] |
| AI-TUTOR-FR-171 | BR-34: Completing last milestone triggers final certificate generation. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^310][^56] |
| AI-TUTOR-FR-172 | BR-41: Show filters: Category, Rating, Languages, Competency Area. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^311][^312] |
| AI-TUTOR-FR-173 | BR-43: Path cards display banner, title, milestone count, short description. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^313][^312] |
| AI-TUTOR-FR-174 | BR-46: Last milestone completion → final certificate issuance. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^314][^145] |
| AI-TUTOR-FR-175 | Allow creators to link courses with competencies and automatically update competency summaries. | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^315][^147] |
| AI-TUTOR-FR-176 | Support learners in earning achievements, milestone badges, final certificates, and sharing them on social platforms. | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^316][^147] |
| AI-TUTOR-FR-177 | Network stability supports auto-save and draft-save operations through backend APIs. | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^317][^318] |
| AI-TUTOR-FR-178 | Support Save Draft & Exit that stores partial data as draft and redirects to listing with success message. | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^319][^90] |
| AI-TUTOR-FR-179 | Provide a searchable, filterable, paginated course picker showing course cards (thumbnail, title, publish date). | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^320][^58] |
| AI-TUTOR-FR-180 | Prevent duplicate additions with message: “This course is already added to Milestone 'X'.” Provide sorting and Clear All option. | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^321][^58] |
| AI-TUTOR-FR-181 | Show a collapsible competency summary (Behavioural, Functional, Domain) updating based on selected courses. | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^322][^58] |
| AI-TUTOR-FR-182 | Config fields: title (max 70), type (Basic/Advanced), attempts (1–10), passing score (1–100), duration (non-zero minutes/hours), instructions (max 1000 chars), and Add Questions. | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^323][^58] |
| AI-TUTOR-FR-183 | Completion of milestone assessments unlocks the next milestone; completion of last milestone assessment triggers final certificate. | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^324][^58] |
| AI-TUTOR-FR-184 | Enforce attempts (5) and a 7-day cool-off where applicable. | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^325][^58] |
| AI-TUTOR-FR-185 | Complete previous milestone to view the module.” Show assessment card details (e.g., number of questions). | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^326][^61] |
| AI-TUTOR-FR-186 | On milestone completion show achievement pop-up (downloadable, shareable, QR-verifiable). | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^327][^61] |
| AI-TUTOR-FR-187 | On final completion generate certificate (learner name, path name, date, logos, unique ID, QR), save under My Learning, and allow social sharing (LinkedIn, Facebook, Twitter, WhatsApp, Email). | Not documented | [Q10 \| FRS \| Learner Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/568557572/Q10+FRS+Learner+Pathways) | Not checked | [^328][^61] |
| AI-TUTOR-FR-188 | The system relies on internal completion and assessment data and does not support external learning validation | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^329][^95] |
| AI-TUTOR-FR-189 | Enables SPV Publishers to quickly create, validate, and save a structured learning path by defining core details (title, description, outcomes, image) before progressing to build the learning structure and control access. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^330][^65] |
| AI-TUTOR-FR-190 | Will navigate to create learning pathway on click of create new learning pathway | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^331][^65] |
| AI-TUTOR-FR-191 | Save Draft & Exit allows saving incomplete data. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^332][^69] |
| AI-TUTOR-FR-192 | System supports drag-and-drop interactions for milestones and courses. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^333][^167] |
| AI-TUTOR-FR-193 | The user can add, rename, reorder, expand/collapse, and delete milestones within the Learning Structure. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^334][^167] |
| AI-TUTOR-FR-194 | “Start my journey” will not be shown for SPV Publisher in preview mode. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^335][^71] |
| AI-TUTOR-FR-195 | Allows the SPV Publisher to define visibility, enrollment, and access rules for a learning path controlling which users or groups can view, enroll in, and launch the pathway, in alignment with existing iGOT access-setting behavior. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^336][^102] |
| AI-TUTOR-FR-196 | The publisher can configure who can: | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^337][^102] |
| AI-TUTOR-FR-197 | Access can be defined based on applicable criteria such as user role, organization, group, or other supported eligibility rules. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^338][^102] |
| AI-TUTOR-FR-198 | Allows the SPV Publisher to view, search, filter, and manage all Learning Paths (Live and Draft) from a single list—enabling quick access for editing and safe deletion through a structured, paginated table with confirmation safeguards. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^339][^163] |
| AI-TUTOR-FR-199 | The SPV Publisher can view all Learning Paths in a tabular list with Live and Draft tabs. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^340][^163] |
| AI-TUTOR-FR-200 | Publishers can sort columns, search learning paths by name, and navigate using pagination controls. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^341][^163] |
| AI-TUTOR-FR-201 | Supports partial, case-insensitive match on Learning Path Name. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^342][^75] |
| AI-TUTOR-FR-202 | Enables learners to discover, browse, and explore available learning pathways from the landing page and a full catalog, helping them select and start a learning journey easily. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^343][^107] |
| AI-TUTOR-FR-203 | Learners can apply multiple filters, see instant results with skeleton loading, and clear filters using Clear All. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^344][^107] |
| AI-TUTOR-FR-204 | Pathway cards on the Explore Page allow easy navigation to detailed pathway views. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^345][^107] |
| AI-TUTOR-FR-205 | Multiple filters across categories can be applied simultaneously. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^346][^195] |
| AI-TUTOR-FR-206 | Milestone achievements can be downloaded, shared on social platforms, and verified via QR code. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^347][^213] |
| AI-TUTOR-FR-207 | Learners can download and share achievements and certificates via LinkedIn, Facebook, Twitter, WhatsApp, Email. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^348][^213] |
| AI-TUTOR-FR-208 | Nginx will be used as a web server. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^349][^350] |
| AI-TUTOR-FR-209 | The actual program that will perform the operations is written in Java/J2EE 1.8 | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^351][^350] |
| AI-TUTOR-FR-210 | JavaScript is a light weight, object oriented, cross platform scripting language, will mainly be used within the webpages | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^352][^222] |
| AI-TUTOR-FR-211 | Dart is a general-purpose programming language that can be used for a wide range of applications, including web development, server-side programming, and mobile app development. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^353][^222] |
| AI-TUTOR-FR-212 | Server-side: An Apache web server will accept all requests from the client and forward it accordingly. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^354][^355] |
| AI-TUTOR-FR-213 | A database will be hosted centrally using PostgreS and Teradata. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^356][^355] |
| AI-TUTOR-FR-214 | Client-side: A Windows/Linux OS which is capable of running a modern web browser that supports JavaScript and HTML5 will be used | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^357][^355] |
| AI-TUTOR-FR-215 | If the user is not enrolled, they must enroll before accessing the full content. | Not documented | [KB: 8960 \| Q8 \| iGOT AI, AI Tutor, Content Transcription and Subtitling \| Taranto & HYPR4 \|12th April](https://karmayogibharat.atlassian.net/wiki/pages/viewpage.action?pageId=348323859) | Not checked | [^358][^20] |
| AI-TUTOR-FR-216 | Mandatory/optional tagging via slide toggle. | README-01 | – | Not checked | [^359][^360] |
| AI-TUTOR-FR-217 | This matches the BRD's "must be configured before publish." | README-01 | – | Not checked | [^361][^362] |
| AI-TUTOR-FR-218 | Discovery is no longer assessed as "missing" — it's "mechanism present, content-inclusion unconfirmed" — a meaningfully different, lower-severity finding that should be validated against the live remote config before being treated as a defect. | README-01 | – | Not checked | [^363][^364] |
| AI-TUTOR-FR-219 | alt all mandatory courses in milestone done | README-02 | – | Not checked | [^365][^366] |
| AI-TUTOR-FR-220 | │ │ └── lp-milestone (per-milestone: course search/pick, mandatory toggle, | README-03 | – | Not checked | [^367][^368] |
| AI-TUTOR-FR-221 | Initial lock state computed: milestone 0 locked unless preliminary assessment already complete; all subsequent milestones locked. ### d + e) Learner Completes Mandatory Course → Assessment Unlocks → Next Milestone Unlocks | README-03 | – | Not checked | [^369][^370] |
| AI-TUTOR-FR-222 | A0["true if milestone.status == 0\n(mandatory courses still incomplete)"] | README-03 | – | Not checked | [^371][^372] |
| AI-TUTOR-NFR-001 | The list must display only Learning Paths created or accessible to the logged-in SPV Publisher. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^373][^163] |
| AI-TUTOR-NFR-002 | If the learner dismisses it, the achievement must still be accessible later from the profile. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^374][^82] |
| AI-TUTOR-NFR-003 | The user interface of Karmayogi Bharat shall provide a very intuitive and simple interface to the user so that the user can easily navigate through pages. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^375][^376] |
| AI-TUTOR-NFR-004 | Response Time: Average response time shall be less than 3-5 seconds (Note: No SLA is defined in the RFP. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^377][^378] |
| AI-TUTOR-NFR-005 | However as per industry standard every page’s average response time should be between of 3 to 5 seconds) | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^379][^378] |
| AI-TUTOR-NFR-006 | Restricted areas of the application shall be accessible through pre-defined user access rights. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^380][^381] |
| AI-TUTOR-NFR-007 | Database security should provide different layers of database users with overall control of the database security administrator, only authorized database administration users with assigned privileges shall be allowed to access the database. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^382][^381] |
| AI-TUTOR-NFR-008 | A separate audit trail should be maintained for any direct modification, deletion, and addition in Postgres and Teradata database in database structure or records. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^383][^381] |
| AI-TUTOR-NFR-009 | Users, even the database administrator should not be allowed to tamper with the audit log. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^384][^381] |
| AI-TUTOR-NFR-010 | Network traffic shall be encrypted using SSL & secured connectivity between the ITD office and the data center where the application will be hosted. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^385][^381] |
| AI-TUTOR-NFR-011 | Application infrastructure shall be hosted in a DMZ & firewall and IPS shall be installed to detect malicious activities. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^386][^381] |
| AI-TUTOR-NFR-012 | The portal should also be tested against the OWASP 2017 top 10 list of security vulnerabilities. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^387][^381] |
| AI-TUTOR-NFR-013 | It is envisaged that KB shall have a high degree of maintainability. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^388][^389] |
| AI-TUTOR-NFR-014 | RTO shall be 8 hours for business-critical systems and 48 hours for other systems | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^390][^389] |
| AI-TUTOR-NFR-015 | This tool should accurately transcribe spoken content and generate subtitles to improve accessibility and user comprehension. | KB-10091, KB-8928 | – | Not checked | [^391][^392][^393] |
| AI-TUTOR-NFR-016 | Scalability and Accessibility: The chatbot’s AI capabilities allow it to scale with the platform's growing user base and usability while ensuring accessibility for diverse learners. | Not documented | [KB_BRD_AITutor_Content_Transcription_Subtitling](https://karmayogibharat.atlassian.net/wiki/x/7gC1F?atlOrigin=eyJpIjoiNDRmZjY5NGQ3YmQyNDFiMDg1MzQzNzQ3YTU3YTQ3ZDIiLCJwIjoiYyJ9) | Not checked | [^394][^36] |
| AI-TUTOR-NFR-017 | Enable powerful visibility into pathway progress via Looker dashboards for monitoring performance and audit history. | Not documented | [Q10 \| BRD \| Learning Pathways](https://karmayogibharat.atlassian.net/wiki/spaces/TES/pages/507052069/Q10+BRD+Learning+Pathways) | Not checked | [^395][^40] |
| AI-TUTOR-NFR-018 | Capacity: The system will be able to accommodate 25000 concurrent users in Production env. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^396][^378] |
| AI-TUTOR-NFR-019 | The application will store data that are critical concerning security. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^397][^381] |
| AI-TUTOR-NFR-020 | Adequate safety measures are to be incorporated during the development stage to prevent vulnerabilities and build a secure code for these services. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^398][^381] |
| AI-TUTOR-NFR-021 | It will be able to accommodate 25000 concurrent users in the Production environment. | Not documented | [SRS - Q10 \| Learning Pathway](https://karmayogibharat.atlassian.net/wiki/x/AQDeKw) | Not checked | [^399][^400] |

## Documents in this set

- [Overview summary](overview.md)
- [Key links](key-links.md)
- [SRS](srs.md)
- [API documentation](api.md)
- [Context diagrams](context-diagrams.md)
- [HLD](hld.md)
- [LLD](lld.md)
- [SDD](sdd.md)
- [User manual](user-manual.md)

## Open questions

- How does AI Tutor handle user feedback on search results beyond thumbs up/down (e.g., comments, suggestions)?
- What specific technical integrations exist between AI Tutor and external services like HYPR4 or Google for content transcription and subtitling?
- What specific business problem did AI Tutor solve before its implementation that the sources do not explicitly state?
- What specific business problems did AI Tutor solve before its introduction?
- What is the exact scope of the subtitling and transcription functionality in relation to AI Tutor?
- How does AI Tutor handle user feedback for search results?
- The model could not write 'Evolution timeline' from the evidence. Write it at Gate D or retry with another model.
- How does the AI Tutor handle user feedback on search results, such as thumbs up/down with optional comments?
- How does the system handle user feedback for search results when the user is not authorized to view the content?
- How does AI Tutor handle non-learning queries (e.g., events, assessments) beyond the message provided in the source?
- How does the system determine if a user is enrolled in a course or has permission to view content?
- How does the chatbot handle users who are not enrolled in any course when they attempt to access content?
- How does the AI Tutor handle non-learning queries (e.g., events, assessments) beyond the message provided in D62#4?
- How do administrators monitor and report on AI Tutor usage and performance metrics?
- Are there any existing dashboards or reports that aggregate AI Tutor usage metrics like query frequency or content access patterns?
- How does the platform handle the audit trail for restricted content access events beyond logging the events?
- How does the AI Tutor handle user feedback on search results, and what is the exact mechanism for enforcing mandatory comments when a user selects 'thumbs down'?
- How does AI Tutor handle content access for users who are enrolled in multiple courses or programs?
- What is the exact mechanism for determining user eligibility based on designation and organization?
- Are there any known issues with the search results not being based on the user's query as mentioned in KB-8927?
- How does the system ensure that restricted content is excluded from results for unauthorized users?
- How does the AI Tutor handle users who are not enrolled in any course content?
- How does the AI Tutor handle user feedback when the system detects restricted content access?
- How does the system handle permission checks for users with multiple course enrollments?
- How does AI Tutor handle user feedback on search results, such as thumbs up/down with optional comments?
- How does the AI Tutor handle user authentication and authorization beyond the access control integration described in REQ:AI-TUTOR-CON-028?
- How does AI Tutor handle retry mechanisms for failed API requests, as referenced in the requirement for error codes?
- How does the AI Tutor handle user access control permissions in the current implementation?
- What is the exact implementation status of the minimize functionality for the AI Tutor chatbot (REQ:AI-TUTOR-FR-108) as described in the code?
- Why is AI Tutor not available on the player screen as per the test case KB-8927?
- How does AI Tutor handle content access permissions for users with multiple roles or organizational hierarchies?
- What specific similar features are supported by the sources for comparison?
- Which languages are supported for automated transcription and subtitling?
- Why is AI Tutor unavailable on the player screen? What is the expected behavior when a learner navigates to the player page after enrolling in a course?
- What specific permissions are required for users to access restricted content in AI Tutor?

---

[^1]: Requirement AI-TUTOR-FR-136: Develop a RAG-based agentic chatbot that leverages NLP to enable precise and targeted content discovery across the platform.
[^2]: Requirement AI-TUTOR-FR-143: The user can access the GyanSarthi/AI Tutor chatbot from the Course TOC & Resources/player page.
[^3]: Requirement AI-TUTOR-FR-145: Once enrolled, the user can start the conversation seamlessly.
[^4]: Requirement AI-TUTOR-FR-146: The user can enter queries to search for content or request clarifications.
[^5]: Requirement AI-TUTOR-FR-123: UI development/integration of a RAG-based agentic chatbot that leverages NLP to enable precise and targeted content discovery across the platform.
[^6]: Requirement AI-TUTOR-FR-112: Access to AI Tutor and Chatbot Search will be configurable based on designation and organization, allowing the feature to be enabled or disabled as required.
[^7]: Requirement AI-TUTOR-CON-028: When a user queries the chatbot, it should dynamically check the user's content access permissions and return results only from content they are authorized to view.
[^8]: Requirement AI-TUTOR-FR-104: Users should be able to provide feedback on search results using thumbs up and down, with the option to add comments in AI global search and AI tutor.
[^9]: D69#9: KB_BRD_AITutor_Content_Transcription_Subtitling, Scope (part 2)
[^10]: Requirement AI-TUTOR-BR-001: Seamless Integration: Ensuring compatibility with the iGOT platform allows for smooth adoption without disrupting existing workflows.
[^11]: Requirement AI-TUTOR-FR-120: Integration with external APIs (HYPR4, Google services) will be seamless.
[^12]: Requirement AI-TUTOR-FR-121: No PIA of users will be shared with HYPR4 and Google services.
[^13]: Requirement AI-TUTOR-FR-137: The user can see and access the iGOTSarthi chatbot.
[^14]: Requirement AI-TUTOR-FR-003: The chatbot should provide AI-powered content discovery based on user queries using NLP.
[^15]: Requirement AI-TUTOR-FR-155: Once enrolled, the user can access both subtitling and transcription seamlessly.
[^16]: Requirement AI-TUTOR-FR-159: Users can input queries for content search using titles, summaries, descriptions, and meta tags.
[^17]: Requirement AI-TUTOR-FR-139: Users can search for content based on titles, summaries, descriptions, meta tags, competencies, departments, and designations (where applicable).
[^18]: Requirement AI-TUTOR-FR-147: Users can search for information based on:
[^19]: D18#2: KB-9943 Q8 \| AI Global Search/AI tutor \| Restricted content access mechanism , Description
[^20]: D62#4: KB: 8960 \| Q8 \| iGOT AI, AI Tutor, Content Transcription and Subtitling \| Taranto & HYPR4 \|12th April, Journey 1
[^21]: Requirement AI-TUTOR-FR-138: The user can enter a query to search or learn.
[^22]: Requirement AI-TUTOR-FR-108: Need to add minimize functionality for the Global Search Chatbot.
[^23]: D16#2: KB-10092 Q8 \| Feedback Mechanism integration \| iGOT AI Global Search & AI tutor \| Mobile App, Description
[^24]: Requirement AI-TUTOR-FR-125: This AI-powered course tutor will allow users to ask course-specific questions, receive clarifications, and access content summaries, enhancing their learning experience.
[^25]: Requirement AI-TUTOR-FR-126: The chatbot will provide real-time support and assist users in discovering relevant learning materials, including textual content and segmented video clips, ensuring an intuitive and efficient search and learning process.
[^26]: D70#2: KB_FRS_AITutor \| Content Transcription and subtitling, Purpose of the Document
[^27]: Requirement AI-TUTOR-FR-109: Retry option should be based on API status : Please talk to SAI for the error code(Could be 502)
[^28]: K2#21: KB-iGOT/sunbird-cb-portal project/ws/viewer/src/lib/components/ai-tutor/ai-tutor.component.ts @ 8e13923701, KB-iGOT/sunbird-cb-portal project/ws/viewer/src/lib/components/ai-tutor/ai-tutor.component.ts lines 1201-1239
[^29]: D70#6: KB_FRS_AITutor \| Content Transcription and subtitling, Functional Requirements (part 2)
[^30]: Requirement AI-TUTOR-FR-131: Users can ask course-specific queries and get real-time clarifications.
[^31]: Requirement AI-TUTOR-FR-009: Users should have seamless integration with the iGOT platform to access all functionalities.
[^32]: Requirement AI-TUTOR-CON-029: The automated transcription and subtitling feature will be available in supported languages only.
[^33]: Requirement AI-TUTOR-FR-115: Collaboration with External Partner: The project will be delivered in collaboration with Google, which will be responsible for backend development and support.
[^34]: D55#1: KB-10742 KB-8927 \| Mweb > AI Tutor is not available on the player screen, Summary
[^35]: D55#2: KB-10742 KB-8927 \| Mweb > AI Tutor is not available on the player screen, Description
[^36]: D69#4: KB_BRD_AITutor_Content_Transcription_Subtitling, Business Drivers
[^37]: Requirement AI-TUTOR-BR-002: The purpose of the Learner Pathway feature is to enable structured, goal-oriented learning by guiding learners through a predefined sequence of learning milestones.
[^38]: D74#4: SRS - Q10 \| Learning Pathway, 3.1 PURPOSE
[^39]: Requirement AI-TUTOR-CON-001: Allow Content Creators to design customized pathways with up to five milestones, mixing mandatory and optional courses.
[^40]: D72#3: Q10 \| BRD \| Learning Pathways, 2. Business Drivers
[^41]: Requirement AI-TUTOR-CON-002: Every milestone must contain at least one mandatory course.
[^42]: D72#4: Q10 \| BRD \| Learning Pathways, 3. Assumptions
[^43]: Requirement AI-TUTOR-CON-003: A pre-assessment is mandatory and appears before Milestone 1.
[^44]: Requirement AI-TUTOR-CON-004: Editing restrictions apply once a pathway is made Live—only limited metadata can be updated.
[^45]: Requirement AI-TUTOR-CON-005: Validation: Each milestone must contain at least one mandatory course.
[^46]: D72#8: Q10 \| BRD \| Learning Pathways, 6.2 Step 2: Learning Structure
[^47]: Requirement AI-TUTOR-CON-006: BR-3: Description and Learning Outcome must support up to 1000 chars.
[^48]: D72#12: Q10 \| BRD \| Learning Pathways, 7.1 Step 1 – Create Path Requirements
[^49]: Requirement AI-TUTOR-CON-007: BR-4: Image upload must accept JPG/JPEG/PNG up to 2MB, with thumbnail preview.
[^50]: Requirement AI-TUTOR-CON-008: BR-15: At least one mandatory course is required for every milestone.
[^51]: D72#13: Q10 \| BRD \| Learning Pathways, 7.2 Step 2 – Learning Structure Requirements
[^52]: Requirement AI-TUTOR-CON-009: BR-20: Assessment unlocks only after mandatory items are completed.
[^53]: Requirement AI-TUTOR-CON-010: BR-25: Assessment unlocks only when all mandatory courses are completed.
[^54]: D72#14: Q10 \| BRD \| Learning Pathways, 7.3 Step 3 – Sequence Settings Requirements
[^55]: Requirement AI-TUTOR-CON-011: BR-32: Assessment unlocks only after mandatory courses are completed.
[^56]: D72#16: Q10 \| BRD \| Learning Pathways, 7.5 Learner View Requirements
[^57]: Requirement AI-TUTOR-CON-012: If a milestone has zero mandatory courses, show warning: “Milestone must contain at least one mandatory course.” Removing a course requires confirmation.
[^58]: D73#9: Q10 \| FRS \| Learner Pathways, Functional Requirements (part 2)
[^59]: Requirement AI-TUTOR-CON-013: Assessment unlocks only after all mandatory courses in that milestone are completed.
[^60]: Requirement AI-TUTOR-CON-014: A milestone unlocks only after previous milestone’s mandatory courses and assessment are completed.
[^61]: D73#10: Q10 \| FRS \| Learner Pathways, Functional Requirements (part 3)
[^62]: Requirement AI-TUTOR-CON-015: Each pathway can have up to five levels, with each level containing a combination of mandatory and optional courses.
[^63]: D74#6: SRS - Q10 \| Learning Pathway, 3.3 OVERVIEW
[^64]: Requirement AI-TUTOR-CON-016: The SPV Publisher enters required path details, receives real-time field validations and error messages, can save progress as a draft at any time, and proceeds to the next step only when all mandatory inputs are valid.
[^65]: D74#10: SRS - Q10 \| Learning Pathway, 5.1 Q10 \| Learning Pathways\| Creation of Learning Pathways (part 1)
[^66]: Requirement AI-TUTOR-CON-017: Duplicate titles are not allowed.
[^67]: Requirement AI-TUTOR-CON-018: At least one learning outcome must be provided.
[^68]: Requirement AI-TUTOR-CON-019: User cannot proceed to Step 2: Learning Structure unless all mandatory fields are valid.
[^69]: D74#11: SRS - Q10 \| Learning Pathway, 5.1 Q10 \| Learning Pathways\| Creation of Learning Pathways (part 2)
[^70]: Requirement AI-TUTOR-CON-020: Courses must appear under their assigned milestones only.
[^71]: D74#15: SRS - Q10 \| Learning Pathway, 5.3 Q10 \| Learning Pathways \| Preview Path (part 2)
[^72]: Requirement AI-TUTOR-CON-021: At least one valid access/visibility configuration must be defined before publishing the learning path.
[^73]: D74#18: SRS - Q10 \| Learning Pathway, 5.4 Q10\| Learning Pathways \| Access Control (part 2)
[^74]: Requirement AI-TUTOR-CON-022: All other fields must be read-only.
[^75]: D74#20: SRS - Q10 \| Learning Pathway, 5.5 Learning Pathways \| Content Portal (part 2)
[^76]: Requirement AI-TUTOR-CON-023: A milestone unlocks only when all mandatory courses and the assessment of the previous milestone are completed.
[^77]: D74#24: SRS - Q10 \| Learning Pathway, 5.7 Q10 \| Learning Pathways \| Learner Pathway Progression & Unlocking (part 1)
[^78]: Requirement AI-TUTOR-CON-024: Mandatory courses are clearly marked with a Mandatory tag and cannot be skipped.
[^79]: Requirement AI-TUTOR-CON-025: Mandatory learning items cannot be skipped.
[^80]: D74#25: SRS - Q10 \| Learning Pathway, 5.7 Q10 \| Learning Pathways \| Learner Pathway Progression & Unlocking (part 2)
[^81]: Requirement AI-TUTOR-CON-026: Shared links must open a read-only, verifiable view.
[^82]: D74#28: SRS - Q10 \| Learning Pathway, 5.8 Q10 \| Learning Pathways \| Learner Achievements and Certificate (part 2)
[^83]: Requirement AI-TUTOR-CON-027: Learner progression must not be rolled back due to certificate-generation errors.
[^84]: D74#29: SRS - Q10 \| Learning Pathway, 5.8 Q10 \| Learning Pathways \| Learner Achievements and Certificate (part 3)
[^85]: D69#11: KB_BRD_AITutor_Content_Transcription_Subtitling, Scope (part 4)
[^86]: Requirement AI-TUTOR-CON-030: A Learning Pathway can contain up to 5 milestones.
[^87]: Requirement AI-TUTOR-CON-031: BR-7: Admin can add up to 5 milestones.
[^88]: Requirement AI-TUTOR-CON-032: BR-22: Admin cannot alter these rules; they are derived automatically.
[^89]: Requirement AI-TUTOR-CON-033: Draft saving within structure requires at least one milestone.
[^90]: D73#8: Q10 \| FRS \| Learner Pathways, Functional Requirements (part 1)
[^91]: Requirement AI-TUTOR-CON-034: Enforce character-limit validations (title 255, description 2000, instructions 1000) and block publish when required fields are missing.
[^92]: Requirement AI-TUTOR-CON-035: Allow adding milestones via “Add new milestone” (default name “Milestone X”, description up to 1000 chars), editing milestone name (max 70 chars) and other settings, drag-and-drop reordering with automatic renumbering, expand/collapse, and deletion with confirmation and automatic re-adjustment.
[^93]: Requirement AI-TUTOR-CON-036: Enforce that only courses with public access are visible.
[^94]: Requirement AI-TUTOR-CON-037: A maximum of five levels can be created per learner pathway
[^95]: D74#8: SRS - Q10 \| Learning Pathway, 3.3.2 LIMITATIONS
[^96]: Requirement AI-TUTOR-CON-038: The user can save the learning path as a draft or preview a read-only version before publishing.
[^97]: D74#13: SRS - Q10 \| Learning Pathway, 5.2 Q10 \| Learning Pathways \| Learning Structure (part 2)
[^98]: Requirement AI-TUTOR-CON-039: Allows the SPV Publisher to review a read-only, learner-facing view of the complete learning pathway to verify structure, sequencing, assessments, progression rules, and overall presentation before publishing.
[^99]: D74#14: SRS - Q10 \| Learning Pathway, 5.3 Q10 \| Learning Pathways \| Preview Path (part 1)
[^100]: Requirement AI-TUTOR-CON-040: Preview mode is strictly read-only; no fields, milestones, courses, or assessments can be edited.
[^101]: Requirement AI-TUTOR-CON-041: The learning path can only be published once valid access settings are applied.
[^102]: D74#17: SRS - Q10 \| Learning Pathway, 5.4 Q10\| Learning Pathways \| Access Control (part 1)
[^103]: Requirement AI-TUTOR-CON-042: Only users meeting the configured visibility criteria can see the learning path in listings or search results.
[^104]: Requirement AI-TUTOR-CON-043: Only eligible users (based on configured rules) can enroll in the learning path.
[^105]: Requirement AI-TUTOR-CON-044: Learners can start or consume the learning path only after successful enrollment and if access permissions allow.
[^106]: Requirement AI-TUTOR-CON-045: Learners can view only those learning pathways for which they meet the configured access and visibility criteria.
[^107]: D74#22: SRS - Q10 \| Learning Pathway, 5.6 Q10 \| Learning Pathways \| Landing Page for the Learners (part 1)
[^108]: Requirement AI-TUTOR-CON-046: Each assessment allows a maximum of 5 attempts.
[^109]: Requirement AI-TUTOR-CON-047: Each milestone achievement can be earned only once per learner, even if the milestone is revisited.
[^110]: Requirement AI-TUTOR-CON-048: Only completed and issued achievements/certificates can be downloaded or shared.
[^111]: Requirement AI-TUTOR-CON-049: ├── components/viewer-top-bar/ (isLearningPathway-gated mandatory-only progress label)
[^112]: D79#10: README-03-LLD (4366e185-76b4-4b32-9084-43348060d706).md, README-03-LLD (4366e185-76b4-4b32-9084-43348060d706).md (part 10)
[^113]: Requirement AI-TUTOR-FR-001: The user must enroll manually by clicking the "Enroll" button on the TOC page.
[^114]: D69#24: KB_BRD_AITutor_Content_Transcription_Subtitling, 4. Transcription Access Based on Enrollment
[^115]: D62#10: KB: 8960 \| Q8 \| iGOT AI, AI Tutor, Content Transcription and Subtitling \| Taranto & HYPR4 \|12th April, 3. Content Access Based on Enrollment
[^116]: D62#28: KB: 8960 \| Q8 \| iGOT AI, AI Tutor, Content Transcription and Subtitling \| Taranto & HYPR4 \|12th April, 4. Transcription Access Based on Enrollment
[^117]: Requirement AI-TUTOR-FR-002: Users should be able to log in to iGOT with valid credentials before accessing any chatbot functionalities.
[^118]: D70#5: KB_FRS_AITutor \| Content Transcription and subtitling, Functional Requirements (part 1)
[^119]: Requirement AI-TUTOR-FR-004: The chatbot should fetch vectorized search results with direct links to specific content.
[^120]: Requirement AI-TUTOR-FR-005: AI Tutor chatbot should provide course-specific guidance, including Socratic and storytelling learning styles.
[^121]: Requirement AI-TUTOR-FR-006: The chatbot should handle non-learning queries by providing an appropriate message.
[^122]: Requirement AI-TUTOR-FR-007: Users should be able to search within transcriptions for keywords or phrases.
[^123]: Requirement AI-TUTOR-FR-008: AI-powered subtitles should be generated in multiple languages.
[^124]: Requirement AI-TUTOR-FR-010: Ensure progression is governed through mandatory level assessments and pre-assessment.
[^125]: Requirement AI-TUTOR-FR-011: Each milestone includes one mandatory assessment.
[^126]: Requirement AI-TUTOR-FR-012: ✔ Course selection (mandatory/optional logic, search, filters, pagination)
[^127]: D72#5: Q10 \| BRD \| Learning Pathways, In Scope
[^128]: D73#6: Q10 \| FRS \| Learner Pathways, In Scope
[^129]: Requirement AI-TUTOR-FR-013: Pre-assessment mandatory → unlocks Milestone 1
[^130]: D72#9: Q10 \| BRD \| Learning Pathways, 6.3 Step 3: Sequence Settings
[^131]: Requirement AI-TUTOR-FR-014: Mandatory courses must be completed to access assessment
[^132]: Requirement AI-TUTOR-FR-015: BR-1: The system must allow entry of Title, Description, Learning Outcome, and Image.
[^133]: Requirement AI-TUTOR-FR-016: BR-2: Title must be unique, 10–70 chars, and support allowed character set.
[^134]: Requirement AI-TUTOR-FR-017: BR-6: “Save Draft & Exit” must save incomplete data.
[^135]: Requirement AI-TUTOR-FR-018: BR-10: Deleting a milestone must show confirmation popup.
[^136]: Requirement AI-TUTOR-FR-019: BR-13: Course cards must show thumbnail, name, date, mandatory/optional tag.
[^137]: Requirement AI-TUTOR-FR-020: BR-17: Pre-assessment must be configured once and appear before Milestone 1.
[^138]: Requirement AI-TUTOR-FR-021: BR-18: Every milestone must have exactly one assessment.
[^139]: Requirement AI-TUTOR-FR-022: BR-21: Lock/unlock rules must be displayed clearly.
[^140]: Requirement AI-TUTOR-FR-023: BR-27: Save Draft must store access settings.
[^141]: D72#15: Q10 \| BRD \| Learning Pathways, 7.4 Step 4 – Access Control Requirements
[^142]: Requirement AI-TUTOR-FR-024: BR-30: Locked milestones must show lock icon and message:
[^143]: Requirement AI-TUTOR-FR-025: BR-31: Mandatory course items must show “Mandatory” tag.
[^144]: Requirement AI-TUTOR-FR-026: BR-47: Achievement and certificate must support download and social sharing.
[^145]: D72#19: Q10 \| BRD \| Learning Pathways, 7.8 Achievements & Certificates Requirements
[^146]: Requirement AI-TUTOR-FR-027: Enable organizations to create organized and step-by-step learning journeys using milestones, mandatory/optional content, and assessments.
[^147]: D73#4: Q10 \| FRS \| Learner Pathways, Business Drivers
[^148]: Requirement AI-TUTOR-FR-028: Use lock and unlock rules so learners follow the defined sequence and complete all mandatory requirements.
[^149]: Requirement AI-TUTOR-FR-029: Provide fields to create the Learning Path: Title (mandatory, 10–70 chars, supports allowed characters; duplicate title check with message “A path with this name already exists.”), Description (mandatory, multi-line, visible counter, max 1000 chars), Learning Outcome (rich text editor, mandatory, max 1000 chars, formatting: bold/italic/underline/bullets/numbering/font size), and Image Upload (mandatory, JPG/JPEG/PNG, max 2MB, preview, replace/remove, validations for missing/wrong format/oversize).
[^150]: Requirement AI-TUTOR-FR-030: Next → Learning Structure validates mandatory metadata (title, description, outcome, image) before moving to Step 2.
[^151]: Requirement AI-TUTOR-FR-031: Changes within milestone must auto-save when saved.
[^152]: Requirement AI-TUTOR-FR-032: Allow selecting courses via checkbox; selected courses appear as reorderable pills with thumbnail, tag (Mandatory/Optional), remove option, and support marking courses as Mandatory or Optional.
[^153]: Requirement AI-TUTOR-FR-033: Support Pre-assessment (not linked to milestones; mandatory by default; must be completed before Milestone 1) and Milestone assessments (each milestone has assessment settings).
[^154]: Requirement AI-TUTOR-FR-034: Provide clear visual cues: lock icons, “Locked” labels, stepper with filled/blank circles, mandatory tags, and messages when locked content is accessed: “This content is locked.
[^155]: Requirement AI-TUTOR-FR-035: Learning Path list must show columns (Path Name, Total Content, Content Type, Created By, Created On, Actions) with pagination (10/20/30/50), sorting, Live/Draft tabs, and search (min 2 chars, partial match).
[^156]: Requirement AI-TUTOR-FR-036: Actions menu (3-dot) must support Edit (with restricted editable metadata for live paths) and Delete (confirmation modal).
[^157]: Requirement AI-TUTOR-FR-037: Assignment of mandatory and optional courses within each level
[^158]: D74#5: SRS - Q10 \| Learning Pathway, The scope of the Learner Pathway includes:
[^159]: Requirement AI-TUTOR-FR-038: Each level contains a mandatory assessment that learners must pass, along with completing required courses, to progress.
[^160]: Requirement AI-TUTOR-FR-039: Each level requires a mandatory assessment; progression is not possible without passing it
[^161]: Requirement AI-TUTOR-FR-040: Optional courses do not affect level clearance unless explicitly defined as mandatory
[^162]: Requirement AI-TUTOR-FR-041: Should have SPV Publisher role
[^163]: D74#19: SRS - Q10 \| Learning Pathway, 5.5 Learning Pathways \| Content Portal (part 1)
[^164]: Requirement AI-TUTOR-FR-042: Mandatory and must be unique.
[^165]: Requirement AI-TUTOR-FR-043: Length must be between 10 and 70 characters.
[^166]: Requirement AI-TUTOR-FR-044: Allows content creators to design and manage milestone-based learning structures by adding, organizing, and configuring milestones, courses, and assessments—ensuring learners progress through mandatory content, complete assessments, and unlock achievements and certificates in a controlled, structured pathway.
[^167]: D74#12: SRS - Q10 \| Learning Pathway, 5.2 Q10 \| Learning Pathways \| Learning Structure (part 1)
[^168]: Requirement AI-TUTOR-FR-045: Each milestone allows selection and management of mandatory and optional courses using search, filters, pagination, and sorting.
[^169]: Requirement AI-TUTOR-FR-046: A mandatory pre-assessment is configured at the top and must be completed before Milestone 1.
[^170]: Requirement AI-TUTOR-FR-047: Each milestone contains its own assessment, which must be completed to unlock the next milestone.
[^171]: Requirement AI-TUTOR-FR-048: Validation messages guide the user when required configurations (mandatory courses, assessment details) are missing.
[^172]: Requirement AI-TUTOR-FR-049: Should have SPV Publish leader role
[^173]: Requirement AI-TUTOR-FR-050: Mandatory and optional courses are clearly labeled, and milestone numbers are shown.
[^174]: Requirement AI-TUTOR-FR-051: All previewed information must be pulled from the latest saved draft of the Learning Path.
[^175]: Requirement AI-TUTOR-FR-052: Milestones must be displayed in the configured sequence with correct numbering.
[^176]: Requirement AI-TUTOR-FR-053: Pre-assessment must always appear before Milestone 1.
[^177]: Requirement AI-TUTOR-FR-054: Exactly one assessment must appear after each milestone.
[^178]: Requirement AI-TUTOR-FR-055: Assessments remain locked until all mandatory courses in the corresponding milestone are completed.
[^179]: Requirement AI-TUTOR-FR-056: Mandatory and Optional course labels must be displayed accurately.
[^180]: Requirement AI-TUTOR-FR-057: Lock icons must reflect the configured eligibility and completion logic.
[^181]: Requirement AI-TUTOR-FR-058: Estimated duration, content counts (modules, videos, PDFs), and assessment indicators must be auto-calculated from selected content.
[^182]: Requirement AI-TUTOR-FR-059: Access Control must follow the same behavior, options, and logic as the existing iGOT platform access settings.
[^183]: Requirement AI-TUTOR-FR-060: Users outside the eligibility criteria must see an appropriate restriction message.
[^184]: Requirement AI-TUTOR-FR-061: Changes to access settings must be saved before the learning path can be published.
[^185]: Requirement AI-TUTOR-FR-062: Learning Paths must be categorized strictly under Live or Draft tabs based on their status.
[^186]: Requirement AI-TUTOR-FR-063: Total Content must be auto-calculated as the sum of:
[^187]: Requirement AI-TUTOR-FR-064: If no match is found, an appropriate empty state must be shown.
[^188]: Requirement AI-TUTOR-FR-065: User-selected page size (10, 20, 30, 50) must persist during navigation within the session.
[^189]: Requirement AI-TUTOR-FR-066: Pagination must accurately reflect the total count (e.g., “1–10 of 86”).
[^190]: Requirement AI-TUTOR-FR-067: Delete action must always require explicit confirmation via popup.
[^191]: Requirement AI-TUTOR-FR-068: If the Learning Path has enrolled learners, the confirmation popup must be shown (mandatory).
[^192]: Requirement AI-TUTOR-FR-069: After successful deletion, the list must refresh automatically.
[^193]: Requirement AI-TUTOR-FR-070: The user must remain on the Learning Path List page.
[^194]: Requirement AI-TUTOR-FR-071: Filter selection must update results dynamically without page refresh.
[^195]: D74#23: SRS - Q10 \| Learning Pathway, 5.6 Q10 \| Learning Pathways \| Landing Page for the Learners (part 2)
[^196]: Requirement AI-TUTOR-FR-072: Skeleton loading must appear while pathways are being fetched.
[^197]: Requirement AI-TUTOR-FR-073: Empty state must be shown if no pathways match the selected filters.
[^198]: Requirement AI-TUTOR-FR-074: Pathway data (title, image, milestones, description) must remain consistent across Landing Page, Explore Page, and Detail Page views.
[^199]: Requirement AI-TUTOR-FR-075: Helps learners clearly understand pathway progression, mandatory requirements, and unlocking rules by visually indicating locked/unlocked milestones, assessments, and completion status—so they know exactly what to complete next to progress through the learning pathway.
[^200]: Requirement AI-TUTOR-FR-076: Assessments remain locked until all mandatory items in the milestone are completed.
[^201]: Requirement AI-TUTOR-FR-077: All milestones must be locked when a learner first views the pathway.
[^202]: Requirement AI-TUTOR-FR-078: All mandatory courses in the previous milestone are completed, and
[^203]: Requirement AI-TUTOR-FR-079: Unlocking of milestones and assessments must happen automatically without manual refresh.
[^204]: Requirement AI-TUTOR-FR-080: Incomplete mandatory items block both assessment access and next-milestone unlock.
[^205]: Requirement AI-TUTOR-FR-081: After exhausting attempts, a 7-day cool-off period must be enforced before retry.
[^206]: Requirement AI-TUTOR-FR-082: Locked milestones and assessments must show a lock icon and “Locked” label.
[^207]: Requirement AI-TUTOR-FR-083: Completed milestones must show a filled (orange) circle and completed status.
[^208]: Requirement AI-TUTOR-FR-084: Current and incomplete milestones must show an empty circle in the stepper.
[^209]: Requirement AI-TUTOR-FR-085: Clicking a locked milestone, course, or assessment must show:
[^210]: Requirement AI-TUTOR-FR-086: Progress indicators at item, milestone, and pathway level must always remain in sync with actual completion data.
[^211]: D74#26: SRS - Q10 \| Learning Pathway, 5.7 Q10 \| Learning Pathways \| Learner Pathway Progression & Unlocking (part 3)
[^212]: Requirement AI-TUTOR-FR-087: When a learner completes all mandatory courses and the assessment of a milestone, a congratulatory achievement pop-up is displayed.
[^213]: D74#27: SRS - Q10 \| Learning Pathway, 5.8 Q10 \| Learning Pathways \| Learner Achievements and Certificate (part 1)
[^214]: Requirement AI-TUTOR-FR-088: All mandatory courses in the milestone are completed, and
[^215]: Requirement AI-TUTOR-FR-089: The congratulatory pop-up must appear immediately after milestone completion.
[^216]: Requirement AI-TUTOR-FR-090: Each certificate must have a unique certificate number.
[^217]: Requirement AI-TUTOR-FR-091: QR code must map to a verifiable certificate record in the system.
[^218]: Requirement AI-TUTOR-FR-092: Karma points value (X) must be configurable by the system/admin.
[^219]: Requirement AI-TUTOR-FR-093: Certificate and achievement data must remain immutable after issuance (no edits allowed).
[^220]: Requirement AI-TUTOR-FR-094: If certificate generation fails, the system must retry and notify the learner with a non-blocking message.
[^221]: Requirement AI-TUTOR-FR-095: The user interface shall be implemented using software packages like Java applet, MS Frontpage, Enterprise Java beans, etc on the following languages
[^222]: D74#33: SRS - Q10 \| Learning Pathway, 7.2.1 USER INTERFACE
[^223]: Requirement AI-TUTOR-FR-096: The system shall use the HTTPS protocol(s) and TCP/IP protocol suite for communication over the intranet.
[^224]: D74#35: SRS - Q10 \| Learning Pathway, 7.2.3 COMMUNICATION INTERFACES
[^225]: Requirement AI-TUTOR-FR-097: The user must have an SSL certificate licensing registered web browser.
[^226]: Requirement AI-TUTOR-FR-098: The system shall have operations to protect the database from being corrupted or accidentally altered during a system failure.
[^227]: D74#36: SRS - Q10 \| Learning Pathway, 7.2.4 OPERATIONS
[^228]: Requirement AI-TUTOR-FR-099: Upon the introduction of the Designation based recommendation, the system portability remains constant, The application and introduced feature are Windows/Linux-based and should be compatible with other systems.
[^229]: D74#43: SRS - Q10 \| Learning Pathway, WEB:
[^230]: Requirement AI-TUTOR-FR-100: The end-user part is fully portable and any system using any web browser should be able to use the features of the application.
[^231]: Requirement AI-TUTOR-FR-101: This chatbot should be capable of understanding user queries and retrieving relevant content from a global database to enhance the learning experience.
[^232]: D11#2: KB-8926 Q8 \| iGOT AI (AI-driven Global Search) Chat Bot for Global Content Search \| Learner Portal, Description
[^233]: D7#2: KB-9831 Q8 \| iGOT AI (AI-driven Global Search) Chat Bot for Global Content Search \| MOBILE APP, Description
[^234]: Requirement AI-TUTOR-FR-102: Proposed Enhancement: Users should be able to search across the entire course content using the AI tutor, enabling more comprehensive and contextual search results.
[^235]: D12#2: KB-9941 Q8 \| AI Tutor \| Resource ID to be replaced with Course/content DO_ID , Description
[^236]: D22#2: KB-10093 Q8 \| AI Tutor \| Resource ID to be replaced with Course/content DO_ID \| Mobile App, Description
[^237]: Requirement AI-TUTOR-FR-103: The chatbot should provide accurate and helpful responses to improve user engagement and learning outcomes.
[^238]: D13#2: KB-9832 Q8 \| AI Tutor Chatbot for Content Specific Queries \| Mobile App, Description (part 1)
[^239]: D3#2: KB-8927 Q8 \| AI Tutor Chatbot for Content Specific Queries \| Learner Portal, Description (part 1)
[^240]: D14#2: KB-9890 Q8 \| Feedback Mechanism integration \| iGOT AI Global Search & AI tutor , Description
[^241]: Requirement AI-TUTOR-FR-105: Size of PDF and Video thumbnails should be small
[^242]: D15#2: KB-9889 Q8 \| UI Updates \| iGOT AI global search and AI Tutor, Description
[^243]: Requirement AI-TUTOR-FR-106: Users should be able to select "Storytelling" as their preferred learning style and initiate a conversation with the AI tutor to address course-specific queries in that mode.
[^244]: D17#2: KB-10094 Q8 \| AI Tutor \| Learning Style_Story Telling integration \| Mobile App, Description
[^245]: D20#2: KB-9942 Q8 \| AI Tutor \| Learning Style_Story Telling integration , Description
[^246]: Requirement AI-TUTOR-FR-107: When a user’s query yields no relevant results within the iGOT content universe, the system should automatically query internet sources using the content retrieval API provid.ed by the HYPR4 team.
[^247]: D21#2: KB-9944 Q8 \| AI Driven Global Search Chatbot \| content search api from Internet , Description
[^248]: D26#2: KB-10095 Q8 \| AI Driven Global Search Chatbot \| content search api from Internet \| Mobile App, Description
[^249]: D23#2: KB-10472 Q8 \| UI Updates V2 \| Global Search Chatbot & AI Tutor and Transcription and Subtitling, Description
[^250]: D30#2: KB-10474 Q8 \| Timeout error handling \| Global SearchChatbot and AI Tutor, Description
[^251]: Requirement AI-TUTOR-FR-110: Disable all the AI features like - AI Tutor, AI Sarthi etc
[^252]: D61#1: KB-13697 Disable all the AI features like - AI Tutor, AI Sarthi etc, Summary
[^253]: Requirement AI-TUTOR-FR-111: The “Show All” button should be removed when there is no Learning Pathways available.
[^254]: D63#2: KB-13155 Hot Fix \| Learning Path Homepage Strip Correction and AI-Tutor Update, Description
[^255]: D1#2: KB-12361 Q10 \| Ad-Hoc \| Configuration Update: AI Tutor & Chatbot Search Based on Designation and Organization., Description
[^256]: D1#3: KB-12361 Q10 \| Ad-Hoc \| Configuration Update: AI Tutor & Chatbot Search Based on Designation and Organization., Epic Solution
[^257]: Requirement AI-TUTOR-FR-113: FAQ chatbot will be merged with iGOT AI, where Issues and information tabs will be there in it as it is.
[^258]: D2#3: KB-8960 Q8 \| AI Initiatives \| AI BOT , AI Tutor , Content transcription and Subtitling, Epic Solution
[^259]: Requirement AI-TUTOR-FR-114: User-Centric Approach: Offering interactive learning support and real-time assistance creates a personalized experience.
[^260]: Requirement AI-TUTOR-FR-116: The project will be developed in collaboration with “Google” responsible for backend development and support.
[^261]: D69#5: KB_BRD_AITutor_Content_Transcription_Subtitling, Assumptions
[^262]: Requirement AI-TUTOR-FR-117: Users will have internet access to interact with the chatbot.
[^263]: Requirement AI-TUTOR-FR-118: The user will be registered on the iGOT platform.
[^264]: Requirement AI-TUTOR-FR-119: Content will be available in a structured format for indexing and retrieval.
[^265]: Requirement AI-TUTOR-FR-122: RC (Restricted content) will be available based on authentication.
[^266]: D69#8: KB_BRD_AITutor_Content_Transcription_Subtitling, Scope (part 1)
[^267]: Requirement AI-TUTOR-FR-124: The chatbot will assist users in finding relevant learning materials, including textual content and video clips, ensuring an intuitive and efficient search experience.
[^268]: D69#10: KB_BRD_AITutor_Content_Transcription_Subtitling, Scope (part 3)
[^269]: Requirement AI-TUTOR-FR-127: Learning styles will be Socratic and Storytelling.
[^270]: Requirement AI-TUTOR-FR-128: Enables users to search, summarize, and reference key topics.
[^271]: Requirement AI-TUTOR-FR-129: Supports speaker identification and time-synced captions for clarity.
[^272]: Requirement AI-TUTOR-FR-130: Enables learners from different geographical regions to access content in their preferred language.
[^273]: Requirement AI-TUTOR-FR-132: Enables text-based content access for learners with low internet bandwidth.
[^274]: Requirement AI-TUTOR-FR-133: Allows customization of subtitle fonts, sizes, and colors for better readability.
[^275]: Requirement AI-TUTOR-FR-134: The existing FAQ chatbot icon will be merged with iGOT AI
[^276]: Requirement AI-TUTOR-FR-135: Issues and Information queries tabs will be merged in the iGOT AI chatbot as separate chat windows as per UI
[^277]: D69#12: KB_BRD_AITutor_Content_Transcription_Subtitling, Business Process (part 1)
[^278]: Requirement AI-TUTOR-FR-140: Response/results will be fetched from 3rd Party API shared by “Google Team”
[^279]: Requirement AI-TUTOR-FR-141: If the user clicks on any link of Content then the user will be redirected to a specific area and duration of the video/content (All type of content) by an automated enrollment process.
[^280]: Requirement AI-TUTOR-FR-142: Existing FAQ BOT will be integrated with AI-Driven “iGOT Sarthi” as per design.
[^281]: D69#13: KB_BRD_AITutor_Content_Transcription_Subtitling, Business Process (part 2)
[^282]: D69#15: KB_BRD_AITutor_Content_Transcription_Subtitling, 2. Accessing the Chatbot
[^283]: Requirement AI-TUTOR-FR-144: The chatbot is designed for interactive learning support through conversation.
[^284]: D69#16: KB_BRD_AITutor_Content_Transcription_Subtitling, 3. Content Access Based on Enrollment
[^285]: D69#17: KB_BRD_AITutor_Content_Transcription_Subtitling, 4. Query Input & Processing
[^286]: Requirement AI-TUTOR-FR-148: Users can select the learning style as per choice to start a conversation or learn things.
[^287]: Requirement AI-TUTOR-FR-149: Learning style categories will be shared by the Google team.
[^288]: Requirement AI-TUTOR-FR-150: Users can select any learning style and start conversations
[^289]: Requirement AI-TUTOR-FR-151: If the user does not select a learning style, there will not be any applied learning style.
[^290]: Requirement AI-TUTOR-FR-152: If the user clicks on any link of Content then the user will be redirected to a specific area and duration of the video/content (All type of content).
[^291]: D69#18: KB_BRD_AITutor_Content_Transcription_Subtitling, 5. Content Discovery & Results
[^292]: Requirement AI-TUTOR-FR-153: If the user selects the Learning style categories then the results/responses will be based on the selected category.
[^293]: Requirement AI-TUTOR-FR-154: Transcription will be placed as the first section of the player page as per UI.
[^294]: D69#23: KB_BRD_AITutor_Content_Transcription_Subtitling, 3. Accessing Transcription
[^295]: Requirement AI-TUTOR-FR-156: If already enrolled, the user can immediately view transcription and subtitles.
[^296]: Requirement AI-TUTOR-FR-157: Users can click on any word within the transcription.
[^297]: D69#25: KB_BRD_AITutor_Content_Transcription_Subtitling, 5. Interactive Transcription & Video Syncing
[^298]: Requirement AI-TUTOR-FR-158: Users can revisit and replay segmented video clips for quick learning.
[^299]: Requirement AI-TUTOR-FR-160: FAQ chatbot to be integrated with iGOT AI chatbot section on learner portal
[^300]: Requirement AI-TUTOR-FR-161: BR-8: Milestones can be renamed (≤70 chars).
[^301]: Requirement AI-TUTOR-FR-162: BR-9: Milestones can be reordered using drag-and-drop.
[^302]: Requirement AI-TUTOR-FR-163: BR-12: Admin can search, filter, and select courses.
[^303]: Requirement AI-TUTOR-FR-164: BR-14: Prevent duplicate course selection in a milestone.
[^304]: Requirement AI-TUTOR-FR-165: BR-16: Selected courses appear as pills with reorder & remove options.
[^305]: Requirement AI-TUTOR-FR-166: BR-19: Assessment contains title, score, duration, type, attempts, instructions.
[^306]: Requirement AI-TUTOR-FR-167: BR-26: Configure learner access per existing platform rules.
[^307]: Requirement AI-TUTOR-FR-168: BR-28: Publish makes the pathway visible to selected learners.
[^308]: Requirement AI-TUTOR-FR-169: BR-29: Learner sees Pre-assessment → Milestone 1 → Milestone 2 → …
[^309]: Requirement AI-TUTOR-FR-170: BR-33: Completing a milestone triggers an achievement pop-up.
[^310]: Requirement AI-TUTOR-FR-171: BR-34: Completing last milestone triggers final certificate generation.
[^311]: Requirement AI-TUTOR-FR-172: BR-41: Show filters: Category, Rating, Languages, Competency Area.
[^312]: D72#18: Q10 \| BRD \| Learning Pathways, 7.7 Explore Page Requirements
[^313]: Requirement AI-TUTOR-FR-173: BR-43: Path cards display banner, title, milestone count, short description.
[^314]: Requirement AI-TUTOR-FR-174: BR-46: Last milestone completion → final certificate issuance.
[^315]: Requirement AI-TUTOR-FR-175: Allow creators to link courses with competencies and automatically update competency summaries.
[^316]: Requirement AI-TUTOR-FR-176: Support learners in earning achievements, milestone badges, final certificates, and sharing them on social platforms.
[^317]: Requirement AI-TUTOR-FR-177: Network stability supports auto-save and draft-save operations through backend APIs.
[^318]: D73#5: Q10 \| FRS \| Learner Pathways, Assumptions
[^319]: Requirement AI-TUTOR-FR-178: Support Save Draft & Exit that stores partial data as draft and redirects to listing with success message.
[^320]: Requirement AI-TUTOR-FR-179: Provide a searchable, filterable, paginated course picker showing course cards (thumbnail, title, publish date).
[^321]: Requirement AI-TUTOR-FR-180: Prevent duplicate additions with message: “This course is already added to Milestone 'X'.” Provide sorting and Clear All option.
[^322]: Requirement AI-TUTOR-FR-181: Show a collapsible competency summary (Behavioural, Functional, Domain) updating based on selected courses.
[^323]: Requirement AI-TUTOR-FR-182: Config fields: title (max 70), type (Basic/Advanced), attempts (1–10), passing score (1–100), duration (non-zero minutes/hours), instructions (max 1000 chars), and Add Questions.
[^324]: Requirement AI-TUTOR-FR-183: Completion of milestone assessments unlocks the next milestone; completion of last milestone assessment triggers final certificate.
[^325]: Requirement AI-TUTOR-FR-184: Enforce attempts (5) and a 7-day cool-off where applicable.
[^326]: Requirement AI-TUTOR-FR-185: Complete previous milestone to view the module.” Show assessment card details (e.g., number of questions).
[^327]: Requirement AI-TUTOR-FR-186: On milestone completion show achievement pop-up (downloadable, shareable, QR-verifiable).
[^328]: Requirement AI-TUTOR-FR-187: On final completion generate certificate (learner name, path name, date, logos, unique ID, QR), save under My Learning, and allow social sharing (LinkedIn, Facebook, Twitter, WhatsApp, Email).
[^329]: Requirement AI-TUTOR-FR-188: The system relies on internal completion and assessment data and does not support external learning validation
[^330]: Requirement AI-TUTOR-FR-189: Enables SPV Publishers to quickly create, validate, and save a structured learning path by defining core details (title, description, outcomes, image) before progressing to build the learning structure and control access.
[^331]: Requirement AI-TUTOR-FR-190: Will navigate to create learning pathway on click of create new learning pathway
[^332]: Requirement AI-TUTOR-FR-191: Save Draft & Exit allows saving incomplete data.
[^333]: Requirement AI-TUTOR-FR-192: System supports drag-and-drop interactions for milestones and courses.
[^334]: Requirement AI-TUTOR-FR-193: The user can add, rename, reorder, expand/collapse, and delete milestones within the Learning Structure.
[^335]: Requirement AI-TUTOR-FR-194: “Start my journey” will not be shown for SPV Publisher in preview mode.
[^336]: Requirement AI-TUTOR-FR-195: Allows the SPV Publisher to define visibility, enrollment, and access rules for a learning path controlling which users or groups can view, enroll in, and launch the pathway, in alignment with existing iGOT access-setting behavior.
[^337]: Requirement AI-TUTOR-FR-196: The publisher can configure who can:
[^338]: Requirement AI-TUTOR-FR-197: Access can be defined based on applicable criteria such as user role, organization, group, or other supported eligibility rules.
[^339]: Requirement AI-TUTOR-FR-198: Allows the SPV Publisher to view, search, filter, and manage all Learning Paths (Live and Draft) from a single list—enabling quick access for editing and safe deletion through a structured, paginated table with confirmation safeguards.
[^340]: Requirement AI-TUTOR-FR-199: The SPV Publisher can view all Learning Paths in a tabular list with Live and Draft tabs.
[^341]: Requirement AI-TUTOR-FR-200: Publishers can sort columns, search learning paths by name, and navigate using pagination controls.
[^342]: Requirement AI-TUTOR-FR-201: Supports partial, case-insensitive match on Learning Path Name.
[^343]: Requirement AI-TUTOR-FR-202: Enables learners to discover, browse, and explore available learning pathways from the landing page and a full catalog, helping them select and start a learning journey easily.
[^344]: Requirement AI-TUTOR-FR-203: Learners can apply multiple filters, see instant results with skeleton loading, and clear filters using Clear All.
[^345]: Requirement AI-TUTOR-FR-204: Pathway cards on the Explore Page allow easy navigation to detailed pathway views.
[^346]: Requirement AI-TUTOR-FR-205: Multiple filters across categories can be applied simultaneously.
[^347]: Requirement AI-TUTOR-FR-206: Milestone achievements can be downloaded, shared on social platforms, and verified via QR code.
[^348]: Requirement AI-TUTOR-FR-207: Learners can download and share achievements and certificates via LinkedIn, Facebook, Twitter, WhatsApp, Email.
[^349]: Requirement AI-TUTOR-FR-208: Nginx will be used as a web server.
[^350]: D74#32: SRS - Q10 \| Learning Pathway, 7.2 SYSTEM INTERFACE
[^351]: Requirement AI-TUTOR-FR-209: The actual program that will perform the operations is written in Java/J2EE 1.8
[^352]: Requirement AI-TUTOR-FR-210: JavaScript is a light weight, object oriented, cross platform scripting language, will mainly be used within the webpages
[^353]: Requirement AI-TUTOR-FR-211: Dart is a general-purpose programming language that can be used for a wide range of applications, including web development, server-side programming, and mobile app development.
[^354]: Requirement AI-TUTOR-FR-212: Server-side: An Apache web server will accept all requests from the client and forward it accordingly.
[^355]: D74#34: SRS - Q10 \| Learning Pathway, 7.2.2 SOFTWARE INTERFACE
[^356]: Requirement AI-TUTOR-FR-213: A database will be hosted centrally using PostgreS and Teradata.
[^357]: Requirement AI-TUTOR-FR-214: Client-side: A Windows/Linux OS which is capable of running a modern web browser that supports JavaScript and HTML5 will be used
[^358]: Requirement AI-TUTOR-FR-215: If the user is not enrolled, they must enroll before accessing the full content.
[^359]: Requirement AI-TUTOR-FR-216: Mandatory/optional tagging via slide toggle.
[^360]: D76#4: README-01-As-Built-Requirements.md, README-01-As-Built-Requirements.md (part 4)
[^361]: Requirement AI-TUTOR-FR-217: This matches the BRD's "must be configured before publish."
[^362]: D76#5: README-01-As-Built-Requirements.md, README-01-As-Built-Requirements.md (part 5)
[^363]: Requirement AI-TUTOR-FR-218: Discovery is no longer assessed as "missing" — it's "mechanism present, content-inclusion unconfirmed" — a meaningfully different, lower-severity finding that should be validated against the live remote config before being treated as a defect.
[^364]: D76#20: README-01-As-Built-Requirements.md, README-01-As-Built-Requirements.md (part 20)
[^365]: Requirement AI-TUTOR-FR-219: alt all mandatory courses in milestone done
[^366]: D77#7: README-02-HLD (55686b22-a3f7-48df-9464-786871c82474).md, README-02-HLD (55686b22-a3f7-48df-9464-786871c82474).md (part 7)
[^367]: Requirement AI-TUTOR-FR-220: │ │ └── lp-milestone (per-milestone: course search/pick, mandatory toggle,
[^368]: D79#9: README-03-LLD (4366e185-76b4-4b32-9084-43348060d706).md, README-03-LLD (4366e185-76b4-4b32-9084-43348060d706).md (part 9)
[^369]: Requirement AI-TUTOR-FR-221: Initial lock state computed: milestone 0 locked unless preliminary assessment already complete; all subsequent milestones locked. ### d + e) Learner Completes Mandatory Course → Assessment Unlocks → Next Milestone Unlocks
[^370]: D79#14: README-03-LLD (4366e185-76b4-4b32-9084-43348060d706).md, README-03-LLD (4366e185-76b4-4b32-9084-43348060d706).md (part 14)
[^371]: Requirement AI-TUTOR-FR-222: A0["true if milestone.status == 0\n(mandatory courses still incomplete)"]
[^372]: D79#19: README-03-LLD (4366e185-76b4-4b32-9084-43348060d706).md, README-03-LLD (4366e185-76b4-4b32-9084-43348060d706).md (part 19)
[^373]: Requirement AI-TUTOR-NFR-001: The list must display only Learning Paths created or accessible to the logged-in SPV Publisher.
[^374]: Requirement AI-TUTOR-NFR-002: If the learner dismisses it, the achievement must still be accessible later from the profile.
[^375]: Requirement AI-TUTOR-NFR-003: The user interface of Karmayogi Bharat shall provide a very intuitive and simple interface to the user so that the user can easily navigate through pages.
[^376]: D74#37: SRS - Q10 \| Learning Pathway, 8.1 USABILITY REQUIREMENTS
[^377]: Requirement AI-TUTOR-NFR-004: Response Time: Average response time shall be less than 3-5 seconds (Note: No SLA is defined in the RFP.
[^378]: D74#38: SRS - Q10 \| Learning Pathway, 8.2 PERFORMANCE REQUIREMENTS
[^379]: Requirement AI-TUTOR-NFR-005: However as per industry standard every page’s average response time should be between of 3 to 5 seconds)
[^380]: Requirement AI-TUTOR-NFR-006: Restricted areas of the application shall be accessible through pre-defined user access rights.
[^381]: D74#39: SRS - Q10 \| Learning Pathway, 8.3 SECURITY
[^382]: Requirement AI-TUTOR-NFR-007: Database security should provide different layers of database users with overall control of the database security administrator, only authorized database administration users with assigned privileges shall be allowed to access the database.
[^383]: Requirement AI-TUTOR-NFR-008: A separate audit trail should be maintained for any direct modification, deletion, and addition in Postgres and Teradata database in database structure or records.
[^384]: Requirement AI-TUTOR-NFR-009: Users, even the database administrator should not be allowed to tamper with the audit log.
[^385]: Requirement AI-TUTOR-NFR-010: Network traffic shall be encrypted using SSL & secured connectivity between the ITD office and the data center where the application will be hosted.
[^386]: Requirement AI-TUTOR-NFR-011: Application infrastructure shall be hosted in a DMZ & firewall and IPS shall be installed to detect malicious activities.
[^387]: Requirement AI-TUTOR-NFR-012: The portal should also be tested against the OWASP 2017 top 10 list of security vulnerabilities.
[^388]: Requirement AI-TUTOR-NFR-013: It is envisaged that KB shall have a high degree of maintainability.
[^389]: D74#40: SRS - Q10 \| Learning Pathway, 8.4 MAINTAINABILITY
[^390]: Requirement AI-TUTOR-NFR-014: RTO shall be 8 hours for business-critical systems and 48 hours for other systems
[^391]: Requirement AI-TUTOR-NFR-015: This tool should accurately transcribe spoken content and generate subtitles to improve accessibility and user comprehension.
[^392]: D19#2: KB-10091 Q8 \| Content Subtitling and Transcription \| Mobile App, Description (part 1)
[^393]: D6#2: KB-8928 Q8 \| Content Subtitling and Transcription \| Learner Portal, Description (part 1)
[^394]: Requirement AI-TUTOR-NFR-016: Scalability and Accessibility: The chatbot’s AI capabilities allow it to scale with the platform's growing user base and usability while ensuring accessibility for diverse learners.
[^395]: Requirement AI-TUTOR-NFR-017: Enable powerful visibility into pathway progress via Looker dashboards for monitoring performance and audit history.
[^396]: Requirement AI-TUTOR-NFR-018: Capacity: The system will be able to accommodate 25000 concurrent users in Production env.
[^397]: Requirement AI-TUTOR-NFR-019: The application will store data that are critical concerning security.
[^398]: Requirement AI-TUTOR-NFR-020: Adequate safety measures are to be incorporated during the development stage to prevent vulnerabilities and build a secure code for these services.
[^399]: Requirement AI-TUTOR-NFR-021: It will be able to accommodate 25000 concurrent users in the Production environment.
[^400]: D74#41: SRS - Q10 \| Learning Pathway, 8.5 SCALABILITY
