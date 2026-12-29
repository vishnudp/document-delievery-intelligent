# AI Tutor: SRS

_Generated from approved source baseline 49f981af25 and requirement baseline v1, code at sunbird-cb-portal@8e13923. Every statement links to its evidence below._

## Introduction and scope

AI Tutor was introduced to address critical gaps in course content accessibility and search functionality for learners, particularly the lack of video transcription and subtitling that hindered effective learning in diverse environments such as areas with poor internet connectivity or for users with hearing impairments.[^1]

The feature was initially designed to provide a chatbot interface that dynamically checks user permissions and retrieves relevant course content based on their enrollment status, ensuring that only authorized users can access restricted course materials while maintaining compliance with existing access control mechanisms.[^2]

Originally, AI Tutor was intended to support course-specific queries through a chatbot that could identify user intent, tag learning styles, and retrieve segmented video clips with time-stamped previews, but the implementation was later adjusted to focus on text-based content search and avoid assessment-related interactions.[^3]

The scope of AI Tutor includes providing a mobile-responsive chatbot interface accessible via the bottom navigation on the Player Page, with functionality restricted to users enrolled in courses and excluding SCORM content and assessments to ensure compliance with learning platform security policies.[^3]

## Users and roles

AI Tutor is a chatbot feature that helps learners access course-specific content through natural language queries, with access controlled by user permissions and enrollment status.[^2][^3]

Learners must be enrolled in a course to use AI Tutor; if not enrolled, the chatbot prompts them to enroll automatically, after which they gain immediate access.[^3]

AI Tutor dynamically checks user permissions before returning results, ensuring only authorized content (e.g., course materials) is shown and restricted content is excluded from search results.[^2]

The chatbot supports text-based queries with NLP processing to identify intent and tailor responses based on user-selected learning styles (e.g., Socratic, Storytelling), defaulting to a neutral style if none is chosen.[^3]

AI Tutor is visible on the Player Page and Course TOC, but remains hidden during assessments to prevent interference with evaluation.[^3]

The chatbot retrieves relevant content from vectorized datasets specific to courses, including time-stamped video segments, PDF sections, and text references, with direct links to the exact content location.[^3]

AI Tutor does not respond to assessment-related queries or non-course content, and provides a clear message when no relevant content is found.[^3]

## Access rules

AI Tutor is accessible to users who are logged into the iGOT platform and enrolled in a course or program, with access permissions dynamically checked against their role, course enrollment, and permission levels to ensure only authorized content is displayed.[^3]

Users not enrolled in a course are prompted to enroll via the chatbot, which automatically processes enrollment and grants access once completed.[^3]

The chatbot remains hidden during active assessment sessions to prevent interference with evaluation.[^3]

Restricted content is excluded from search results for unauthorized users, with logging and audit trails maintained for restricted content access.[^2]

## Use cases

![Use cases](diagrams/c-usecases-8e95d3976c.svg)

_What this diagram is drawn from:_[^3][^2][^1]

Learners access the AI Tutor chatbot from the Player Page or Course TOC, where it appears as a bottom navigation icon. The chatbot is visible only to enrolled users and is hidden during active assessment sessions.[^3]

When learners input text-based queries, the AI Tutor uses natural language processing to refine and contextualize the request before retrieving relevant content from vectorized datasets specific to their course or program.[^3]

The chatbot provides direct links to video segments, PDF sections, and textual content, with time-stamped video clips for quick learning. If no relevant content is found, it returns a helpful message: 'Sorry, I couldn't find any content matching your query. Please try a different keyword or phrase.'[^3]

Administrators configure access control to ensure users can only retrieve content they are authorized to view, including course enrollments and permission levels. This integration with existing access control mechanisms prevents unauthorized access to restricted content.[^2]

## How the feature behaves

AI Tutor is a chatbot integrated into the iGOT platform that provides course-specific assistance to enrolled users through natural language processing, with access restricted to authorized content based on user roles and course enrollments.[^2][^3]

The chatbot dynamically checks user permissions before retrieving content, ensuring that only authorized users can access restricted course data while excluding unauthorized content from search results and maintaining an audit trail for restricted content access.[^2]

Users must be logged into the iGOT platform to access the chatbot, and if they are not enrolled in a course, the chatbot prompts them to enroll automatically, granting access upon confirmation.[^3]

The chatbot supports text-based queries with NLP processing to identify and tag query intent, allowing users to select from predefined learning styles (e.g., Socratic, Storytelling) to tailor responses, or defaulting to a neutral style if no style is chosen.[^3]

It retrieves relevant content from vectorized datasets specific to courses or programs, including direct links to video segments (time-stamped), PDF sections, and textual content, with the ability to redirect users to exact points within the content.[^3]

During assessments, the chatbot remains hidden to avoid interference with evaluation, and for non-course-related queries, it responds with a message indicating specialization in course-specific assistance.[^3]

The chatbot excludes assessment-related content and SCORM content from its functionality, ensuring it operates only within the iGOT platform’s CC BY 4.0 licensed course and program content.[^3]

When no relevant content is found, the chatbot returns a message prompting users to try different keywords or phrases, while ensuring all interactions comply with the platform’s access control mechanisms.[^3]

## Main process

![Main process](diagrams/c-process-d15140cc22.svg)

_What this diagram is drawn from:_[^3][^2]

The AI Tutor chatbot is a core feature of the iGOT platform that enables users to interact with course content through natural language queries. When a user initiates the chatbot, the system first verifies their access permissions to ensure they can view the content they're querying. This access check is critical for maintaining security and compliance with the platform's data governance policies.[^2]

Users input text-based queries to the chatbot, which then processes and refines the query using natural language processing (NLP) to identify the user's intent. The system retrieves relevant content from vectorized datasets specific to the course or program category, including segmented video clips, links to PDF sections, and reference URLs.[^3]

If the user is not enrolled in the course, the chatbot prompts them to enroll, which triggers an automatic enrollment process. Once enrolled, the user gains immediate access to the chatbot on the Course TOC, Resources, and Player pages. For users who are enrolled, the chatbot provides immediate access without requiring additional steps.[^3]

When no relevant content is found for a query, the chatbot returns a specific error message: 'Sorry, I couldn't find any content matching your query. Please try a different keyword or phrase.' This ensures users receive clear guidance on how to refine their queries for better results.[^3]

## Quality requirements and limits

AI Tutor ensures secure content access by dynamically verifying user permissions before returning results, preventing unauthorized access to restricted course materials.[^2][^4]

The chatbot exclusively supports CC BY 4.0 licensed non-SCORM content from the iGOT platform, excluding assessments and non-course-related queries to maintain focused learning support.[^3][^5]

AI Tutor provides multilingual transcription and subtitling capabilities for supported languages, enhancing accessibility for diverse learners while adhering to platform-specific content restrictions.[^3][^6]

The chatbot dynamically handles user enrollment status, prompting non-enrolled users to enroll automatically before granting access while maintaining immediate availability for enrolled learners.[^3]

AI Tutor delivers context-aware responses through natural language processing, identifying query intent and supporting user-selected learning styles to tailor interactions without compromising security.[^3]

The system ensures precise content navigation by providing time-stamped video segments, section links in PDFs, and contextual references that redirect users directly to relevant learning materials within the platform.[^5]

During assessments, AI Tutor remains hidden to prevent interference with evaluation processes, ensuring compliance with learning integrity requirements.[^3]

The chatbot follows strict content source restrictions, only retrieving data from iGOT's course and program content libraries to avoid external or unauthorized information.[^3][^5]

AI Tutor handles non-relevant queries by providing clear, user-friendly responses that guide users to appropriate content without exposing system limitations.[^3]

The chatbot interface is designed to be mobile-responsive and intuitive, ensuring seamless access across all device types while maintaining engagement.[^3]

AI Tutor's multilingual transcription and subtitling features are limited to supported languages as defined by the platform's integration with Google's language services.[^6][^7]

The system ensures data privacy by restricting content processing to authorized users and avoiding assessment-related interactions during evaluations.[^6][^8]

AI Tutor's performance is constrained by scalability requirements for high user traffic, with potential bottlenecks in video segmentation and transcription processing.[^8]

## Requirements

> **Business requirements** (2)

| ID | Requirement | Acceptance criteria | Sources |
|---|---|---|---|
| AI-TUTOR-BR-001 | Seamless Integration: Ensuring compatibility with the iGOT platform allows for smooth adoption without disrupting existing workflows. | – | [^9][^10] |
| AI-TUTOR-BR-002 | The purpose of the Learner Pathway feature is to enable structured, goal-oriented learning by guiding learners through a predefined sequence of learning milestones. | – | [^11][^12] |

> **Functional requirements** (222)

| ID | Requirement | Acceptance criteria | Sources |
|---|---|---|---|
| AI-TUTOR-FR-001 | The user must enroll manually by clicking the "Enroll" button on the TOC page. | – | [^13][^14][^15][^16] |
| AI-TUTOR-FR-002 | Users should be able to log in to iGOT with valid credentials before accessing any chatbot functionalities. | – | [^17][^18] |
| AI-TUTOR-FR-003 | The chatbot should provide AI-powered content discovery based on user queries using NLP. | – | [^19][^18] |
| AI-TUTOR-FR-004 | The chatbot should fetch vectorized search results with direct links to specific content. | – | [^20][^18] |
| AI-TUTOR-FR-005 | AI Tutor chatbot should provide course-specific guidance, including Socratic and storytelling learning styles. | – | [^21][^18] |
| AI-TUTOR-FR-006 | The chatbot should handle non-learning queries by providing an appropriate message. | – | [^22][^18] |
| AI-TUTOR-FR-007 | Users should be able to search within transcriptions for keywords or phrases. | – | [^23][^6][^24][^25] |
| AI-TUTOR-FR-008 | AI-powered subtitles should be generated in multiple languages. | – | [^26][^6] |
| AI-TUTOR-FR-009 | Users should have seamless integration with the iGOT platform to access all functionalities. | – | [^27][^6] |
| AI-TUTOR-FR-010 | Ensure progression is governed through mandatory level assessments and pre-assessment. | – | [^28][^29] |
| AI-TUTOR-FR-011 | Each milestone includes one mandatory assessment. | – | [^30][^31] |
| AI-TUTOR-FR-012 | ✔ Course selection (mandatory/optional logic, search, filters, pagination) | – | [^32][^33][^34] |
| AI-TUTOR-FR-013 | Pre-assessment mandatory → unlocks Milestone 1 | – | [^35][^36] |
| AI-TUTOR-FR-014 | Mandatory courses must be completed to access assessment | – | [^37][^36] |
| AI-TUTOR-FR-015 | BR-1: The system must allow entry of Title, Description, Learning Outcome, and Image. | – | [^38][^39] |
| AI-TUTOR-FR-016 | BR-2: Title must be unique, 10–70 chars, and support allowed character set. | – | [^40][^39] |
| AI-TUTOR-FR-017 | BR-6: “Save Draft & Exit” must save incomplete data. | – | [^41][^39] |
| AI-TUTOR-FR-018 | BR-10: Deleting a milestone must show confirmation popup. | – | [^42][^43] |
| AI-TUTOR-FR-019 | BR-13: Course cards must show thumbnail, name, date, mandatory/optional tag. | – | [^44][^43] |
| AI-TUTOR-FR-020 | BR-17: Pre-assessment must be configured once and appear before Milestone 1. | – | [^45][^43] |
| AI-TUTOR-FR-021 | BR-18: Every milestone must have exactly one assessment. | – | [^46][^43] |
| AI-TUTOR-FR-022 | BR-21: Lock/unlock rules must be displayed clearly. | – | [^47][^48] |
| AI-TUTOR-FR-023 | BR-27: Save Draft must store access settings. | – | [^49][^50] |
| AI-TUTOR-FR-024 | BR-30: Locked milestones must show lock icon and message: | – | [^51][^52] |
| AI-TUTOR-FR-025 | BR-31: Mandatory course items must show “Mandatory” tag. | – | [^53][^52] |
| AI-TUTOR-FR-026 | BR-47: Achievement and certificate must support download and social sharing. | – | [^54][^55] |
| AI-TUTOR-FR-027 | Enable organizations to create organized and step-by-step learning journeys using milestones, mandatory/optional content, and assessments. | – | [^56][^57] |
| AI-TUTOR-FR-028 | Use lock and unlock rules so learners follow the defined sequence and complete all mandatory requirements. | – | [^58][^57] |
| AI-TUTOR-FR-029 | Provide fields to create the Learning Path: Title (mandatory, 10–70 chars, supports allowed characters; duplicate title check with message “A path with this name already exists.”), Description (mandatory, multi-line, visible counter, max 1000 chars), Learning Outcome (rich text editor, mandatory, max 1000 chars, formatting: bold/italic/underline/bullets/numbering/font size), and Image Upload (mandatory, JPG/JPEG/PNG, max 2MB, preview, replace/remove, validations for missing/wrong format/oversize). | – | [^59][^60] |
| AI-TUTOR-FR-030 | Next → Learning Structure validates mandatory metadata (title, description, outcome, image) before moving to Step 2. | – | [^61][^60] |
| AI-TUTOR-FR-031 | Changes within milestone must auto-save when saved. | – | [^62][^60] |
| AI-TUTOR-FR-032 | Allow selecting courses via checkbox; selected courses appear as reorderable pills with thumbnail, tag (Mandatory/Optional), remove option, and support marking courses as Mandatory or Optional. | – | [^63][^64] |
| AI-TUTOR-FR-033 | Support Pre-assessment (not linked to milestones; mandatory by default; must be completed before Milestone 1) and Milestone assessments (each milestone has assessment settings). | – | [^65][^64] |
| AI-TUTOR-FR-034 | Provide clear visual cues: lock icons, “Locked” labels, stepper with filled/blank circles, mandatory tags, and messages when locked content is accessed: “This content is locked. | – | [^66][^67] |
| AI-TUTOR-FR-035 | Learning Path list must show columns (Path Name, Total Content, Content Type, Created By, Created On, Actions) with pagination (10/20/30/50), sorting, Live/Draft tabs, and search (min 2 chars, partial match). | – | [^68][^67] |
| AI-TUTOR-FR-036 | Actions menu (3-dot) must support Edit (with restricted editable metadata for live paths) and Delete (confirmation modal). | – | [^69][^67] |
| AI-TUTOR-FR-037 | Assignment of mandatory and optional courses within each level | – | [^70][^71] |
| AI-TUTOR-FR-038 | Each level contains a mandatory assessment that learners must pass, along with completing required courses, to progress. | – | [^72][^73] |
| AI-TUTOR-FR-039 | Each level requires a mandatory assessment; progression is not possible without passing it | – | [^74][^75] |
| AI-TUTOR-FR-040 | Optional courses do not affect level clearance unless explicitly defined as mandatory | – | [^76][^75] |
| AI-TUTOR-FR-041 | Should have SPV Publisher role | – | [^77][^78][^79][^80] |
| AI-TUTOR-FR-042 | Mandatory and must be unique. | – | [^81][^78] |
| AI-TUTOR-FR-043 | Length must be between 10 and 70 characters. | – | [^82][^78] |
| AI-TUTOR-FR-044 | Allows content creators to design and manage milestone-based learning structures by adding, organizing, and configuring milestones, courses, and assessments—ensuring learners progress through mandatory content, complete assessments, and unlock achievements and certificates in a controlled, structured pathway. | – | [^83][^84] |
| AI-TUTOR-FR-045 | Each milestone allows selection and management of mandatory and optional courses using search, filters, pagination, and sorting. | – | [^85][^86] |
| AI-TUTOR-FR-046 | A mandatory pre-assessment is configured at the top and must be completed before Milestone 1. | – | [^87][^86] |
| AI-TUTOR-FR-047 | Each milestone contains its own assessment, which must be completed to unlock the next milestone. | – | [^88][^86] |
| AI-TUTOR-FR-048 | Validation messages guide the user when required configurations (mandatory courses, assessment details) are missing. | – | [^89][^86] |
| AI-TUTOR-FR-049 | Should have SPV Publish leader role | – | [^90][^91] |
| AI-TUTOR-FR-050 | Mandatory and optional courses are clearly labeled, and milestone numbers are shown. | – | [^92][^91] |
| AI-TUTOR-FR-051 | All previewed information must be pulled from the latest saved draft of the Learning Path. | – | [^93][^94] |
| AI-TUTOR-FR-052 | Milestones must be displayed in the configured sequence with correct numbering. | – | [^95][^94] |
| AI-TUTOR-FR-053 | Pre-assessment must always appear before Milestone 1. | – | [^96][^94] |
| AI-TUTOR-FR-054 | Exactly one assessment must appear after each milestone. | – | [^97][^94] |
| AI-TUTOR-FR-055 | Assessments remain locked until all mandatory courses in the corresponding milestone are completed. | – | [^98][^94][^99] |
| AI-TUTOR-FR-056 | Mandatory and Optional course labels must be displayed accurately. | – | [^100][^94] |
| AI-TUTOR-FR-057 | Lock icons must reflect the configured eligibility and completion logic. | – | [^101][^94] |
| AI-TUTOR-FR-058 | Estimated duration, content counts (modules, videos, PDFs), and assessment indicators must be auto-calculated from selected content. | – | [^102][^94] |
| AI-TUTOR-FR-059 | Access Control must follow the same behavior, options, and logic as the existing iGOT platform access settings. | – | [^103][^79] |
| AI-TUTOR-FR-060 | Users outside the eligibility criteria must see an appropriate restriction message. | – | [^104][^105] |
| AI-TUTOR-FR-061 | Changes to access settings must be saved before the learning path can be published. | – | [^106][^105] |
| AI-TUTOR-FR-062 | Learning Paths must be categorized strictly under Live or Draft tabs based on their status. | – | [^107][^108] |
| AI-TUTOR-FR-063 | Total Content must be auto-calculated as the sum of: | All courses; All assessments | [^109][^108] |
| AI-TUTOR-FR-064 | If no match is found, an appropriate empty state must be shown. | – | [^110][^108] |
| AI-TUTOR-FR-065 | User-selected page size (10, 20, 30, 50) must persist during navigation within the session. | – | [^111][^108] |
| AI-TUTOR-FR-066 | Pagination must accurately reflect the total count (e.g., “1–10 of 86”). | – | [^112][^108] |
| AI-TUTOR-FR-067 | Delete action must always require explicit confirmation via popup. | – | [^113][^108] |
| AI-TUTOR-FR-068 | If the Learning Path has enrolled learners, the confirmation popup must be shown (mandatory). | – | [^114][^108] |
| AI-TUTOR-FR-069 | After successful deletion, the list must refresh automatically. | – | [^115][^108] |
| AI-TUTOR-FR-070 | The user must remain on the Learning Path List page. | – | [^116][^108] |
| AI-TUTOR-FR-071 | Filter selection must update results dynamically without page refresh. | – | [^117][^118] |
| AI-TUTOR-FR-072 | Skeleton loading must appear while pathways are being fetched. | – | [^119][^118] |
| AI-TUTOR-FR-073 | Empty state must be shown if no pathways match the selected filters. | – | [^120][^118] |
| AI-TUTOR-FR-074 | Pathway data (title, image, milestones, description) must remain consistent across Landing Page, Explore Page, and Detail Page views. | – | [^121][^118] |
| AI-TUTOR-FR-075 | Helps learners clearly understand pathway progression, mandatory requirements, and unlocking rules by visually indicating locked/unlocked milestones, assessments, and completion status—so they know exactly what to complete next to progress through the learning pathway. | – | [^122][^123] |
| AI-TUTOR-FR-076 | Assessments remain locked until all mandatory items in the milestone are completed. | – | [^124][^123] |
| AI-TUTOR-FR-077 | All milestones must be locked when a learner first views the pathway. | – | [^125][^99] |
| AI-TUTOR-FR-078 | All mandatory courses in the previous milestone are completed, and | – | [^126][^99] |
| AI-TUTOR-FR-079 | Unlocking of milestones and assessments must happen automatically without manual refresh. | – | [^127][^99] |
| AI-TUTOR-FR-080 | Incomplete mandatory items block both assessment access and next-milestone unlock. | – | [^128][^99] |
| AI-TUTOR-FR-081 | After exhausting attempts, a 7-day cool-off period must be enforced before retry. | – | [^129][^99] |
| AI-TUTOR-FR-082 | Locked milestones and assessments must show a lock icon and “Locked” label. | – | [^130][^99] |
| AI-TUTOR-FR-083 | Completed milestones must show a filled (orange) circle and completed status. | – | [^131][^99] |
| AI-TUTOR-FR-084 | Current and incomplete milestones must show an empty circle in the stepper. | – | [^132][^99] |
| AI-TUTOR-FR-085 | Clicking a locked milestone, course, or assessment must show: | – | [^133][^99] |
| AI-TUTOR-FR-086 | Progress indicators at item, milestone, and pathway level must always remain in sync with actual completion data. | – | [^134][^135] |
| AI-TUTOR-FR-087 | When a learner completes all mandatory courses and the assessment of a milestone, a congratulatory achievement pop-up is displayed. | – | [^136][^137] |
| AI-TUTOR-FR-088 | All mandatory courses in the milestone are completed, and | – | [^138][^139] |
| AI-TUTOR-FR-089 | The congratulatory pop-up must appear immediately after milestone completion. | – | [^140][^139] |
| AI-TUTOR-FR-090 | Each certificate must have a unique certificate number. | – | [^141][^139] |
| AI-TUTOR-FR-091 | QR code must map to a verifiable certificate record in the system. | – | [^142][^139] |
| AI-TUTOR-FR-092 | Karma points value (X) must be configurable by the system/admin. | – | [^143][^139] |
| AI-TUTOR-FR-093 | Certificate and achievement data must remain immutable after issuance (no edits allowed). | – | [^144][^145] |
| AI-TUTOR-FR-094 | If certificate generation fails, the system must retry and notify the learner with a non-blocking message. | – | [^146][^145] |
| AI-TUTOR-FR-095 | The user interface shall be implemented using software packages like Java applet, MS Frontpage, Enterprise Java beans, etc on the following languages | – | [^147][^148] |
| AI-TUTOR-FR-096 | The system shall use the HTTPS protocol(s) and TCP/IP protocol suite for communication over the intranet. | – | [^149][^150] |
| AI-TUTOR-FR-097 | The user must have an SSL certificate licensing registered web browser. | – | [^151][^150] |
| AI-TUTOR-FR-098 | The system shall have operations to protect the database from being corrupted or accidentally altered during a system failure. | – | [^152][^153] |
| AI-TUTOR-FR-099 | Upon the introduction of the Designation based recommendation, the system portability remains constant, The application and introduced feature are Windows/Linux-based and should be compatible with other systems. | – | [^154][^155] |
| AI-TUTOR-FR-100 | The end-user part is fully portable and any system using any web browser should be able to use the features of the application. | – | [^156][^155] |
| AI-TUTOR-FR-101 | This chatbot should be capable of understanding user queries and retrieving relevant content from a global database to enhance the learning experience. | The chatbot should present a clear placeholder text, such as "Ask Me Anything.”; This Functionality should be available on every application page, like the Web portal.; The chatbot supports a conversational UI allowing both free-form text and button-based inputs.; The chatbot should present a clear call-to-action like "Ask Me Anything ".; User inputs are analyzed using NLP techniques to understand context and intent.; Chatbot searches content from the iGOT content database (vectorized) using RAG-based agentic architecture.; The search returns accurate and ranked results (textual content, video clips, PDFs).; Search is performed only on course and program data marked under CC BY 4 (Non-SCORM content).; Content type (e.g., video, document); Segmented video clips should be returned with timestamps linked to the relevant part.; PDF and text-based content is returned with context-highlighted excerpts.; All results contain links that, when clicked, redirect to the appropriate segment of the content.; API Integration & External Resources; The chatbot integrates with the 3rd Party API provided by HYPR4 for content search and results.; Object-store access must be used to fetch relevant content.; The system must be able to handle API failures or timeouts gracefully.; If no matching content is found, the chatbot displays:; I wasn't able to find a relevant solution for your current query.; However, I specialize in resolving queries and creating personalized learning guidance tailored to your needs.; Kindly rephrase or clarify your query so I can assist you more effectively."; Existing FAQ BOT is integrated into iGOT AI as a fallback or auxiliary feature.; If user wants they can go to information and issues tabs as well.; Only course and program data will be used; no personal data will be processed by the chatbot.; All data transfers and API calls should comply with security and encryption protocols. | [^157][^158][^159] |
| AI-TUTOR-FR-102 | Proposed Enhancement: Users should be able to search across the entire course content using the AI tutor, enabling more comprehensive and contextual search results. | – | [^160][^161][^162] |
| AI-TUTOR-FR-103 | The chatbot should provide accurate and helpful responses to improve user engagement and learning outcomes. | AI tutor icon should be on the bottom navigation of Player Page and functionality to be same as web portal.; AI tutor should not be visible for SCORM content and assessments.; Users must be logged into the iGOT platform to access the chatbot.; If a user is not enrolled in the course, the chatbot must prompt:; “Hey, it seems you are not enrolled.; Do you want to enroll?”; If the user chooses to enroll, enrollment is processed automatically and chatbot access is granted.; If the user is enrolled, the chatbot becomes immediately accessible on the Course TOC, Resources, and Player page.; Query Input & NLP Processing.; Users can input text-based queries to the chatbot.; The system must utilize NLP to contextualize and refine the query.; The chatbot must support queries based on:; The chatbot must identify and tag the query intent before fetching results.; Users can optionally select from predefined learning styles (e.g., Socratic, Storytelling) before initiating the conversation as per interest if they want.; If a learning style is selected, the chatbot must tailor its responses to that style.; If no style is selected, the chatbot defaults to a neutral, informative response style.HYPR4 will be Responsible; Search & Content Retrieval (HYPR4 will be Responsible); The chatbot must retrieve relevant content from vectorized datasets specific to the course/program category.; Direct links to relevant video segments (time-stamped and contextual); Links to specific sections in PDF or textual content; Reference URLs and content IDs; Clicking a result link must redirect the user to the exact point in the content (video/PDF/text) within the learning platform.; Video Segmentation (HYPR4 will be Responsible); The system must be able to identify and return segmented video clips (short snippets) matching the user's query context.; Each returned video snippet must have a valid time range, preview thumbnail, and click-through capability.; Chatbots must not respond to queries about assessment-related content.; During any assessment session, the chatbot must remain hidden or inaccessible.; For non-course-related queries (e.g., events, admin), the chatbot responds with:; I specialize in assisting with course-specific queries.; If no relevant content is found, the chatbot must return:; “Sorry, I couldn't find any content matching your query.; Please try a different keyword or phrase.”; The chatbot must only retrieve data from iGOT platform’s course and program content.; Only CC BY 4.0 licensed (non-SCORM) full content library is used.; Chatbot interaction UI must be intuitive and mobile-responsive. | [^3][^163][^164] |
| AI-TUTOR-FR-104 | Users should be able to provide feedback on search results using thumbs up and down, with the option to add comments in AI global search and AI tutor. | If the user puts thumbs down, then comments will be mandatory.; If the user clicks A thumbs-up then comments are not required | [^165][^166][^167] |
| AI-TUTOR-FR-105 | Size of PDF and Video thumbnails should be small | Copy button icon should be small | [^168][^169] |
| AI-TUTOR-FR-106 | Users should be able to select "Storytelling" as their preferred learning style and initiate a conversation with the AI tutor to address course-specific queries in that mode. | – | [^170][^171][^172] |
| AI-TUTOR-FR-107 | When a user’s query yields no relevant results within the iGOT content universe, the system should automatically query internet sources using the content retrieval API provid.ed by the HYPR4 team. | The content retrieved must be shown as AI-generated insights without exposing the sources. | [^173][^174][^175] |
| AI-TUTOR-FR-108 | Need to add minimize functionality for the Global Search Chatbot. | The learner should be able to minimise the chatbot, but the chat should not be deleted; on close, only the chat will be deleted; Full-screen expand in the popup should be there on the Global Search Chatbot; The learner should be able to click on the expand icon on the chatbot, and it should be developed in full mode in a pop-up.; The Subtitling Menu (CC) should be explicitly visible in the player, as per the design.; The 1st letter of the subtitling language names should be capitalized on the player page.; Metadata tabs should be well-organized and highlight tab width should be same as text.; Player navigation or menus should be bigger; It should have gradient background | [^176][^177] |
| AI-TUTOR-FR-109 | Retry option should be based on API status : Please talk to SAI for the error code(Could be 502) | – | [^178][^179] |
| AI-TUTOR-FR-110 | Disable all the AI features like - AI Tutor, AI Sarthi etc | – | [^180][^181] |
| AI-TUTOR-FR-111 | The “Show All” button should be removed when there is no Learning Pathways available. | Clicking the AI-Tutor in TOC Page, this should be shown in the Player Page i.e., next to the Content. | [^182][^183] |
| AI-TUTOR-FR-112 | Access to AI Tutor and Chatbot Search will be configurable based on designation and organization, allowing the feature to be enabled or disabled as required. | – | [^184][^185][^186] |
| AI-TUTOR-FR-113 | FAQ chatbot will be merged with iGOT AI, where Issues and information tabs will be there in it as it is. | – | [^187][^188] |
| AI-TUTOR-FR-114 | User-Centric Approach: Offering interactive learning support and real-time assistance creates a personalized experience. | – | [^189][^10] |
| AI-TUTOR-FR-115 | Collaboration with External Partner: The project will be delivered in collaboration with Google, which will be responsible for backend development and support. | – | [^190][^10] |
| AI-TUTOR-FR-116 | The project will be developed in collaboration with “Google” responsible for backend development and support. | – | [^191][^192] |
| AI-TUTOR-FR-117 | Users will have internet access to interact with the chatbot. | – | [^193][^192] |
| AI-TUTOR-FR-118 | The user will be registered on the iGOT platform. | – | [^194][^192] |
| AI-TUTOR-FR-119 | Content will be available in a structured format for indexing and retrieval. | – | [^195][^192] |
| AI-TUTOR-FR-120 | Integration with external APIs (HYPR4, Google services) will be seamless. | – | [^196][^192] |
| AI-TUTOR-FR-121 | No PIA of users will be shared with HYPR4 and Google services. | – | [^197][^192] |
| AI-TUTOR-FR-122 | RC (Restricted content) will be available based on authentication. | – | [^198][^192] |
| AI-TUTOR-FR-123 | UI development/integration of a RAG-based agentic chatbot that leverages NLP to enable precise and targeted content discovery across the platform. | – | [^199][^200] |
| AI-TUTOR-FR-124 | The chatbot will assist users in finding relevant learning materials, including textual content and video clips, ensuring an intuitive and efficient search experience. | – | [^201][^200][^202] |
| AI-TUTOR-FR-125 | This AI-powered course tutor will allow users to ask course-specific questions, receive clarifications, and access content summaries, enhancing their learning experience. | – | [^203][^200][^202] |
| AI-TUTOR-FR-126 | The chatbot will provide real-time support and assist users in discovering relevant learning materials, including textual content and segmented video clips, ensuring an intuitive and efficient search and learning process. | – | [^204][^200][^202] |
| AI-TUTOR-FR-127 | Learning styles will be Socratic and Storytelling. | – | [^205][^200] |
| AI-TUTOR-FR-128 | Enables users to search, summarize, and reference key topics. | – | [^206][^200][^202] |
| AI-TUTOR-FR-129 | Supports speaker identification and time-synced captions for clarity. | – | [^207][^24][^202] |
| AI-TUTOR-FR-130 | Enables learners from different geographical regions to access content in their preferred language. | – | [^208][^24][^25] |
| AI-TUTOR-FR-131 | Users can ask course-specific queries and get real-time clarifications. | – | [^209][^24][^25] |
| AI-TUTOR-FR-132 | Enables text-based content access for learners with low internet bandwidth. | – | [^210][^24][^25] |
| AI-TUTOR-FR-133 | Allows customization of subtitle fonts, sizes, and colors for better readability. | – | [^211][^24][^25] |
| AI-TUTOR-FR-134 | The existing FAQ chatbot icon will be merged with iGOT AI | – | [^212][^24][^18] |
| AI-TUTOR-FR-135 | Issues and Information queries tabs will be merged in the iGOT AI chatbot as separate chat windows as per UI | – | [^213][^24] |
| AI-TUTOR-FR-136 | Develop a RAG-based agentic chatbot that leverages NLP to enable precise and targeted content discovery across the platform. | – | [^214][^202] |
| AI-TUTOR-FR-137 | The user can see and access the iGOTSarthi chatbot. | – | [^215][^216] |
| AI-TUTOR-FR-138 | The user can enter a query to search or learn. | – | [^217][^216] |
| AI-TUTOR-FR-139 | Users can search for content based on titles, summaries, descriptions, meta tags, competencies, departments, and designations (where applicable). | – | [^218][^216] |
| AI-TUTOR-FR-140 | Response/results will be fetched from 3rd Party API shared by “Google Team” | – | [^219][^216] |
| AI-TUTOR-FR-141 | If the user clicks on any link of Content then the user will be redirected to a specific area and duration of the video/content (All type of content) by an automated enrollment process. | – | [^220][^216] |
| AI-TUTOR-FR-142 | Existing FAQ BOT will be integrated with AI-Driven “iGOT Sarthi” as per design. | – | [^221][^222] |
| AI-TUTOR-FR-143 | The user can access the GyanSarthi/AI Tutor chatbot from the Course TOC & Resources/player page. | – | [^223][^224] |
| AI-TUTOR-FR-144 | The chatbot is designed for interactive learning support through conversation. | – | [^225][^224] |
| AI-TUTOR-FR-145 | Once enrolled, the user can start the conversation seamlessly. | – | [^226][^227] |
| AI-TUTOR-FR-146 | The user can enter queries to search for content or request clarifications. | – | [^228][^229] |
| AI-TUTOR-FR-147 | Users can search for information based on: | Titles, summaries, descriptions, meta tags, competencies, departments, designations, and video content transcriptions (where applicable). | [^230][^229] |
| AI-TUTOR-FR-148 | Users can select the learning style as per choice to start a conversation or learn things. | – | [^231][^229] |
| AI-TUTOR-FR-149 | Learning style categories will be shared by the Google team. | – | [^232][^229] |
| AI-TUTOR-FR-150 | Users can select any learning style and start conversations | – | [^233][^229] |
| AI-TUTOR-FR-151 | If the user does not select a learning style, there will not be any applied learning style. | – | [^234][^229] |
| AI-TUTOR-FR-152 | If the user clicks on any link of Content then the user will be redirected to a specific area and duration of the video/content (All type of content). | – | [^235][^236] |
| AI-TUTOR-FR-153 | If the user selects the Learning style categories then the results/responses will be based on the selected category. | – | [^237][^236] |
| AI-TUTOR-FR-154 | Transcription will be placed as the first section of the player page as per UI. | – | [^238][^239] |
| AI-TUTOR-FR-155 | Once enrolled, the user can access both subtitling and transcription seamlessly. | – | [^240][^14] |
| AI-TUTOR-FR-156 | If already enrolled, the user can immediately view transcription and subtitles. | – | [^241][^14] |
| AI-TUTOR-FR-157 | Users can click on any word within the transcription. | – | [^242][^243] |
| AI-TUTOR-FR-158 | Users can revisit and replay segmented video clips for quick learning. | – | [^244][^243] |
| AI-TUTOR-FR-159 | Users can input queries for content search using titles, summaries, descriptions, and meta tags. | – | [^245][^18] |
| AI-TUTOR-FR-160 | FAQ chatbot to be integrated with iGOT AI chatbot section on learner portal | – | [^246][^18] |
| AI-TUTOR-FR-161 | BR-8: Milestones can be renamed (≤70 chars). | – | [^247][^43] |
| AI-TUTOR-FR-162 | BR-9: Milestones can be reordered using drag-and-drop. | – | [^248][^43] |
| AI-TUTOR-FR-163 | BR-12: Admin can search, filter, and select courses. | – | [^249][^43] |
| AI-TUTOR-FR-164 | BR-14: Prevent duplicate course selection in a milestone. | – | [^250][^43] |
| AI-TUTOR-FR-165 | BR-16: Selected courses appear as pills with reorder & remove options. | – | [^251][^43] |
| AI-TUTOR-FR-166 | BR-19: Assessment contains title, score, duration, type, attempts, instructions. | – | [^252][^43] |
| AI-TUTOR-FR-167 | BR-26: Configure learner access per existing platform rules. | – | [^253][^50] |
| AI-TUTOR-FR-168 | BR-28: Publish makes the pathway visible to selected learners. | – | [^254][^50] |
| AI-TUTOR-FR-169 | BR-29: Learner sees Pre-assessment → Milestone 1 → Milestone 2 → … | – | [^255][^52] |
| AI-TUTOR-FR-170 | BR-33: Completing a milestone triggers an achievement pop-up. | – | [^256][^52] |
| AI-TUTOR-FR-171 | BR-34: Completing last milestone triggers final certificate generation. | – | [^257][^52] |
| AI-TUTOR-FR-172 | BR-41: Show filters: Category, Rating, Languages, Competency Area. | – | [^258][^259] |
| AI-TUTOR-FR-173 | BR-43: Path cards display banner, title, milestone count, short description. | – | [^260][^259] |
| AI-TUTOR-FR-174 | BR-46: Last milestone completion → final certificate issuance. | – | [^261][^55] |
| AI-TUTOR-FR-175 | Allow creators to link courses with competencies and automatically update competency summaries. | – | [^262][^57] |
| AI-TUTOR-FR-176 | Support learners in earning achievements, milestone badges, final certificates, and sharing them on social platforms. | – | [^263][^57] |
| AI-TUTOR-FR-177 | Network stability supports auto-save and draft-save operations through backend APIs. | – | [^264][^265] |
| AI-TUTOR-FR-178 | Support Save Draft & Exit that stores partial data as draft and redirects to listing with success message. | – | [^266][^60] |
| AI-TUTOR-FR-179 | Provide a searchable, filterable, paginated course picker showing course cards (thumbnail, title, publish date). | – | [^267][^64] |
| AI-TUTOR-FR-180 | Prevent duplicate additions with message: “This course is already added to Milestone 'X'.” Provide sorting and Clear All option. | – | [^268][^64] |
| AI-TUTOR-FR-181 | Show a collapsible competency summary (Behavioural, Functional, Domain) updating based on selected courses. | – | [^269][^64] |
| AI-TUTOR-FR-182 | Config fields: title (max 70), type (Basic/Advanced), attempts (1–10), passing score (1–100), duration (non-zero minutes/hours), instructions (max 1000 chars), and Add Questions. | – | [^270][^64] |
| AI-TUTOR-FR-183 | Completion of milestone assessments unlocks the next milestone; completion of last milestone assessment triggers final certificate. | – | [^271][^64] |
| AI-TUTOR-FR-184 | Enforce attempts (5) and a 7-day cool-off where applicable. | – | [^272][^64] |
| AI-TUTOR-FR-185 | Complete previous milestone to view the module.” Show assessment card details (e.g., number of questions). | – | [^273][^67] |
| AI-TUTOR-FR-186 | On milestone completion show achievement pop-up (downloadable, shareable, QR-verifiable). | – | [^274][^67] |
| AI-TUTOR-FR-187 | On final completion generate certificate (learner name, path name, date, logos, unique ID, QR), save under My Learning, and allow social sharing (LinkedIn, Facebook, Twitter, WhatsApp, Email). | – | [^275][^67] |
| AI-TUTOR-FR-188 | The system relies on internal completion and assessment data and does not support external learning validation | – | [^276][^75] |
| AI-TUTOR-FR-189 | Enables SPV Publishers to quickly create, validate, and save a structured learning path by defining core details (title, description, outcomes, image) before progressing to build the learning structure and control access. | – | [^277][^78] |
| AI-TUTOR-FR-190 | Will navigate to create learning pathway on click of create new learning pathway | – | [^278][^78] |
| AI-TUTOR-FR-191 | Save Draft & Exit allows saving incomplete data. | – | [^279][^280] |
| AI-TUTOR-FR-192 | System supports drag-and-drop interactions for milestones and courses. | – | [^281][^84] |
| AI-TUTOR-FR-193 | The user can add, rename, reorder, expand/collapse, and delete milestones within the Learning Structure. | – | [^282][^84] |
| AI-TUTOR-FR-194 | “Start my journey” will not be shown for SPV Publisher in preview mode. | – | [^283][^94] |
| AI-TUTOR-FR-195 | Allows the SPV Publisher to define visibility, enrollment, and access rules for a learning path controlling which users or groups can view, enroll in, and launch the pathway, in alignment with existing iGOT access-setting behavior. | – | [^284][^79] |
| AI-TUTOR-FR-196 | The publisher can configure who can: | View the learning path.; Enroll in the learning path.; Start or consume the learning path. | [^285][^79] |
| AI-TUTOR-FR-197 | Access can be defined based on applicable criteria such as user role, organization, group, or other supported eligibility rules. | – | [^286][^79] |
| AI-TUTOR-FR-198 | Allows the SPV Publisher to view, search, filter, and manage all Learning Paths (Live and Draft) from a single list—enabling quick access for editing and safe deletion through a structured, paginated table with confirmation safeguards. | – | [^287][^80] |
| AI-TUTOR-FR-199 | The SPV Publisher can view all Learning Paths in a tabular list with Live and Draft tabs. | – | [^288][^80] |
| AI-TUTOR-FR-200 | Publishers can sort columns, search learning paths by name, and navigate using pagination controls. | – | [^289][^80] |
| AI-TUTOR-FR-201 | Supports partial, case-insensitive match on Learning Path Name. | – | [^290][^108] |
| AI-TUTOR-FR-202 | Enables learners to discover, browse, and explore available learning pathways from the landing page and a full catalog, helping them select and start a learning journey easily. | – | [^291][^292] |
| AI-TUTOR-FR-203 | Learners can apply multiple filters, see instant results with skeleton loading, and clear filters using Clear All. | – | [^293][^292] |
| AI-TUTOR-FR-204 | Pathway cards on the Explore Page allow easy navigation to detailed pathway views. | – | [^294][^292] |
| AI-TUTOR-FR-205 | Multiple filters across categories can be applied simultaneously. | – | [^295][^118] |
| AI-TUTOR-FR-206 | Milestone achievements can be downloaded, shared on social platforms, and verified via QR code. | – | [^296][^137] |
| AI-TUTOR-FR-207 | Learners can download and share achievements and certificates via LinkedIn, Facebook, Twitter, WhatsApp, Email. | – | [^297][^137] |
| AI-TUTOR-FR-208 | Nginx will be used as a web server. | – | [^298][^299] |
| AI-TUTOR-FR-209 | The actual program that will perform the operations is written in Java/J2EE 1.8 | – | [^300][^299] |
| AI-TUTOR-FR-210 | JavaScript is a light weight, object oriented, cross platform scripting language, will mainly be used within the webpages | – | [^301][^148] |
| AI-TUTOR-FR-211 | Dart is a general-purpose programming language that can be used for a wide range of applications, including web development, server-side programming, and mobile app development. | – | [^302][^148] |
| AI-TUTOR-FR-212 | Server-side: An Apache web server will accept all requests from the client and forward it accordingly. | – | [^303][^304] |
| AI-TUTOR-FR-213 | A database will be hosted centrally using PostgreS and Teradata. | – | [^305][^304] |
| AI-TUTOR-FR-214 | Client-side: A Windows/Linux OS which is capable of running a modern web browser that supports JavaScript and HTML5 will be used | – | [^306][^304] |
| AI-TUTOR-FR-215 | If the user is not enrolled, they must enroll before accessing the full content. | – | [^307][^308] |
| AI-TUTOR-FR-216 | Mandatory/optional tagging via slide toggle. | – | [^309][^310] |
| AI-TUTOR-FR-217 | This matches the BRD's "must be configured before publish." | – | [^311][^312] |
| AI-TUTOR-FR-218 | Discovery is no longer assessed as "missing" — it's "mechanism present, content-inclusion unconfirmed" — a meaningfully different, lower-severity finding that should be validated against the live remote config before being treated as a defect. | – | [^313][^314] |
| AI-TUTOR-FR-219 | alt all mandatory courses in milestone done | – | [^315][^316] |
| AI-TUTOR-FR-220 | │ │ └── lp-milestone (per-milestone: course search/pick, mandatory toggle, | – | [^317][^318] |
| AI-TUTOR-FR-221 | Initial lock state computed: milestone 0 locked unless preliminary assessment already complete; all subsequent milestones locked. ### d + e) Learner Completes Mandatory Course → Assessment Unlocks → Next Milestone Unlocks | – | [^319][^320] |
| AI-TUTOR-FR-222 | A0["true if milestone.status == 0\n(mandatory courses still incomplete)"] | – | [^321][^322] |

> **Non-functional requirements** (21)

| ID | Requirement | Acceptance criteria | Sources |
|---|---|---|---|
| AI-TUTOR-NFR-001 | The list must display only Learning Paths created or accessible to the logged-in SPV Publisher. | – | [^323][^80] |
| AI-TUTOR-NFR-002 | If the learner dismisses it, the achievement must still be accessible later from the profile. | – | [^324][^139] |
| AI-TUTOR-NFR-003 | The user interface of Karmayogi Bharat shall provide a very intuitive and simple interface to the user so that the user can easily navigate through pages. | – | [^325][^326] |
| AI-TUTOR-NFR-004 | Response Time: Average response time shall be less than 3-5 seconds (Note: No SLA is defined in the RFP. | – | [^327][^328] |
| AI-TUTOR-NFR-005 | However as per industry standard every page’s average response time should be between of 3 to 5 seconds) | – | [^329][^328] |
| AI-TUTOR-NFR-006 | Restricted areas of the application shall be accessible through pre-defined user access rights. | – | [^330][^331] |
| AI-TUTOR-NFR-007 | Database security should provide different layers of database users with overall control of the database security administrator, only authorized database administration users with assigned privileges shall be allowed to access the database. | – | [^332][^331] |
| AI-TUTOR-NFR-008 | A separate audit trail should be maintained for any direct modification, deletion, and addition in Postgres and Teradata database in database structure or records. | – | [^333][^331] |
| AI-TUTOR-NFR-009 | Users, even the database administrator should not be allowed to tamper with the audit log. | – | [^334][^331] |
| AI-TUTOR-NFR-010 | Network traffic shall be encrypted using SSL & secured connectivity between the ITD office and the data center where the application will be hosted. | – | [^335][^331] |
| AI-TUTOR-NFR-011 | Application infrastructure shall be hosted in a DMZ & firewall and IPS shall be installed to detect malicious activities. | – | [^336][^331] |
| AI-TUTOR-NFR-012 | The portal should also be tested against the OWASP 2017 top 10 list of security vulnerabilities. | – | [^337][^331] |
| AI-TUTOR-NFR-013 | It is envisaged that KB shall have a high degree of maintainability. | – | [^338][^339] |
| AI-TUTOR-NFR-014 | RTO shall be 8 hours for business-critical systems and 48 hours for other systems | – | [^340][^339] |
| AI-TUTOR-NFR-015 | This tool should accurately transcribe spoken content and generate subtitles to improve accessibility and user comprehension. | The user must enroll manually by clicking the "Enroll" button on the TOC page. | [^341][^342][^343] |
| AI-TUTOR-NFR-016 | Scalability and Accessibility: The chatbot’s AI capabilities allow it to scale with the platform's growing user base and usability while ensuring accessibility for diverse learners. | – | [^344][^10] |
| AI-TUTOR-NFR-017 | Enable powerful visibility into pathway progress via Looker dashboards for monitoring performance and audit history. | – | [^345][^29] |
| AI-TUTOR-NFR-018 | Capacity: The system will be able to accommodate 25000 concurrent users in Production env. | – | [^346][^328] |
| AI-TUTOR-NFR-019 | The application will store data that are critical concerning security. | – | [^347][^331] |
| AI-TUTOR-NFR-020 | Adequate safety measures are to be incorporated during the development stage to prevent vulnerabilities and build a secure code for these services. | – | [^348][^331] |
| AI-TUTOR-NFR-021 | It will be able to accommodate 25000 concurrent users in the Production environment. | – | [^349][^350] |

> **Constraints** (49)

| ID | Requirement | Acceptance criteria | Sources |
|---|---|---|---|
| AI-TUTOR-CON-001 | Allow Content Creators to design customized pathways with up to five milestones, mixing mandatory and optional courses. | – | [^351][^29] |
| AI-TUTOR-CON-002 | Every milestone must contain at least one mandatory course. | – | [^352][^31] |
| AI-TUTOR-CON-003 | A pre-assessment is mandatory and appears before Milestone 1. | – | [^353][^31] |
| AI-TUTOR-CON-004 | Editing restrictions apply once a pathway is made Live—only limited metadata can be updated. | – | [^354][^31] |
| AI-TUTOR-CON-005 | Validation: Each milestone must contain at least one mandatory course. | – | [^355][^356] |
| AI-TUTOR-CON-006 | BR-3: Description and Learning Outcome must support up to 1000 chars. | – | [^357][^39] |
| AI-TUTOR-CON-007 | BR-4: Image upload must accept JPG/JPEG/PNG up to 2MB, with thumbnail preview. | – | [^358][^39] |
| AI-TUTOR-CON-008 | BR-15: At least one mandatory course is required for every milestone. | – | [^359][^43] |
| AI-TUTOR-CON-009 | BR-20: Assessment unlocks only after mandatory items are completed. | – | [^360][^43] |
| AI-TUTOR-CON-010 | BR-25: Assessment unlocks only when all mandatory courses are completed. | – | [^361][^48] |
| AI-TUTOR-CON-011 | BR-32: Assessment unlocks only after mandatory courses are completed. | – | [^362][^52] |
| AI-TUTOR-CON-012 | If a milestone has zero mandatory courses, show warning: “Milestone must contain at least one mandatory course.” Removing a course requires confirmation. | – | [^363][^64] |
| AI-TUTOR-CON-013 | Assessment unlocks only after all mandatory courses in that milestone are completed. | – | [^364][^64] |
| AI-TUTOR-CON-014 | A milestone unlocks only after previous milestone’s mandatory courses and assessment are completed. | – | [^365][^67] |
| AI-TUTOR-CON-015 | Each pathway can have up to five levels, with each level containing a combination of mandatory and optional courses. | – | [^366][^73] |
| AI-TUTOR-CON-016 | The SPV Publisher enters required path details, receives real-time field validations and error messages, can save progress as a draft at any time, and proceeds to the next step only when all mandatory inputs are valid. | – | [^367][^78] |
| AI-TUTOR-CON-017 | Duplicate titles are not allowed. | – | [^368][^78] |
| AI-TUTOR-CON-018 | At least one learning outcome must be provided. | – | [^369][^78] |
| AI-TUTOR-CON-019 | User cannot proceed to Step 2: Learning Structure unless all mandatory fields are valid. | – | [^370][^280] |
| AI-TUTOR-CON-020 | Courses must appear under their assigned milestones only. | – | [^371][^94] |
| AI-TUTOR-CON-021 | At least one valid access/visibility configuration must be defined before publishing the learning path. | – | [^372][^105] |
| AI-TUTOR-CON-022 | All other fields must be read-only. | – | [^373][^108] |
| AI-TUTOR-CON-023 | A milestone unlocks only when all mandatory courses and the assessment of the previous milestone are completed. | – | [^374][^123] |
| AI-TUTOR-CON-024 | Mandatory courses are clearly marked with a Mandatory tag and cannot be skipped. | – | [^375][^123] |
| AI-TUTOR-CON-025 | Mandatory learning items cannot be skipped. | – | [^376][^99] |
| AI-TUTOR-CON-026 | Shared links must open a read-only, verifiable view. | – | [^377][^139] |
| AI-TUTOR-CON-027 | Learner progression must not be rolled back due to certificate-generation errors. | – | [^378][^145] |
| AI-TUTOR-CON-028 | When a user queries the chatbot, it should dynamically check the user's content access permissions and return results only from content they are authorized to view. | The system must integrate with existing access control mechanisms to verify user roles, course enrollments, and permission levels before displaying restricted content in search results.; Chatbot verifies user access before returning restricted content.; Only authorized users can retrieve restricted course data.; Unauthorized content is excluded from results.; Logging and audit trail for restricted content access. | [^2][^4] |
| AI-TUTOR-CON-029 | The automated transcription and subtitling feature will be available in supported languages only. | – | [^379][^25] |
| AI-TUTOR-CON-030 | A Learning Pathway can contain up to 5 milestones. | – | [^380][^31] |
| AI-TUTOR-CON-031 | BR-7: Admin can add up to 5 milestones. | – | [^381][^43] |
| AI-TUTOR-CON-032 | BR-22: Admin cannot alter these rules; they are derived automatically. | – | [^382][^48] |
| AI-TUTOR-CON-033 | Draft saving within structure requires at least one milestone. | – | [^383][^60] |
| AI-TUTOR-CON-034 | Enforce character-limit validations (title 255, description 2000, instructions 1000) and block publish when required fields are missing. | – | [^384][^60] |
| AI-TUTOR-CON-035 | Allow adding milestones via “Add new milestone” (default name “Milestone X”, description up to 1000 chars), editing milestone name (max 70 chars) and other settings, drag-and-drop reordering with automatic renumbering, expand/collapse, and deletion with confirmation and automatic re-adjustment. | – | [^385][^60] |
| AI-TUTOR-CON-036 | Enforce that only courses with public access are visible. | – | [^386][^64] |
| AI-TUTOR-CON-037 | A maximum of five levels can be created per learner pathway | – | [^387][^75] |
| AI-TUTOR-CON-038 | The user can save the learning path as a draft or preview a read-only version before publishing. | – | [^388][^86] |
| AI-TUTOR-CON-039 | Allows the SPV Publisher to review a read-only, learner-facing view of the complete learning pathway to verify structure, sequencing, assessments, progression rules, and overall presentation before publishing. | – | [^389][^91] |
| AI-TUTOR-CON-040 | Preview mode is strictly read-only; no fields, milestones, courses, or assessments can be edited. | – | [^390][^94] |
| AI-TUTOR-CON-041 | The learning path can only be published once valid access settings are applied. | – | [^391][^79] |
| AI-TUTOR-CON-042 | Only users meeting the configured visibility criteria can see the learning path in listings or search results. | – | [^392][^105] |
| AI-TUTOR-CON-043 | Only eligible users (based on configured rules) can enroll in the learning path. | – | [^393][^105] |
| AI-TUTOR-CON-044 | Learners can start or consume the learning path only after successful enrollment and if access permissions allow. | – | [^394][^105] |
| AI-TUTOR-CON-045 | Learners can view only those learning pathways for which they meet the configured access and visibility criteria. | – | [^395][^292] |
| AI-TUTOR-CON-046 | Each assessment allows a maximum of 5 attempts. | – | [^396][^99] |
| AI-TUTOR-CON-047 | Each milestone achievement can be earned only once per learner, even if the milestone is revisited. | – | [^397][^139] |
| AI-TUTOR-CON-048 | Only completed and issued achievements/certificates can be downloaded or shared. | – | [^398][^139] |
| AI-TUTOR-CON-049 | ├── components/viewer-top-bar/ (isLearningPathway-gated mandatory-only progress label) | – | [^399][^400] |

## Reviewer decisions

No conflicts needed a decision.

## Open questions

None.

## Open questions

- What is the exact definition of 'course content' that AI Tutor uses for search and retrieval?
- What is the exact process for redirecting users to specific video segments after clicking a result link?
- How are user roles and permissions dynamically checked against course content to determine access?
- How does the AI Tutor handle user enrollment and course access during the chatbot interaction flow?
- How does the chatbot handle video segmentation and time-stamped links for content retrieval?
- How does the system handle users who are enrolled but have restricted access to certain content types?
- What specific languages are supported for transcription and subtitling?
- How does the system handle user enrollment status during high traffic periods?
- What is the exact time range precision for video segments returned by AI Tutor?

---

[^1]: D62#22: KB: 8960 \| Q8 \| iGOT AI, AI Tutor, Content Transcription and Subtitling \| Taranto & HYPR4 \|12th April, Potential Solution (part 1)
[^2]: Requirement AI-TUTOR-CON-028: When a user queries the chatbot, it should dynamically check the user's content access permissions and return results only from content they are authorized to view.
[^3]: Requirement AI-TUTOR-FR-103: The chatbot should provide accurate and helpful responses to improve user engagement and learning outcomes.
[^4]: D18#2: KB-9943 Q8 \| AI Global Search/AI tutor \| Restricted content access mechanism , Description
[^5]: D3#8: KB-8927 Q8 \| AI Tutor Chatbot for Content Specific Queries \| Learner Portal, User Story Acceptance Criteria (part 2)
[^6]: D70#6: KB_FRS_AITutor \| Content Transcription and subtitling, Functional Requirements (part 2)
[^7]: D69#6: KB_BRD_AITutor_Content_Transcription_Subtitling, Dependencies
[^8]: D69#7: KB_BRD_AITutor_Content_Transcription_Subtitling, Risks
[^9]: Requirement AI-TUTOR-BR-001: Seamless Integration: Ensuring compatibility with the iGOT platform allows for smooth adoption without disrupting existing workflows.
[^10]: D69#4: KB_BRD_AITutor_Content_Transcription_Subtitling, Business Drivers
[^11]: Requirement AI-TUTOR-BR-002: The purpose of the Learner Pathway feature is to enable structured, goal-oriented learning by guiding learners through a predefined sequence of learning milestones.
[^12]: D74#4: SRS - Q10 \| Learning Pathway, 3.1 PURPOSE
[^13]: Requirement AI-TUTOR-FR-001: The user must enroll manually by clicking the "Enroll" button on the TOC page.
[^14]: D69#24: KB_BRD_AITutor_Content_Transcription_Subtitling, 4. Transcription Access Based on Enrollment
[^15]: D62#10: KB: 8960 \| Q8 \| iGOT AI, AI Tutor, Content Transcription and Subtitling \| Taranto & HYPR4 \|12th April, 3. Content Access Based on Enrollment
[^16]: D62#28: KB: 8960 \| Q8 \| iGOT AI, AI Tutor, Content Transcription and Subtitling \| Taranto & HYPR4 \|12th April, 4. Transcription Access Based on Enrollment
[^17]: Requirement AI-TUTOR-FR-002: Users should be able to log in to iGOT with valid credentials before accessing any chatbot functionalities.
[^18]: D70#5: KB_FRS_AITutor \| Content Transcription and subtitling, Functional Requirements (part 1)
[^19]: Requirement AI-TUTOR-FR-003: The chatbot should provide AI-powered content discovery based on user queries using NLP.
[^20]: Requirement AI-TUTOR-FR-004: The chatbot should fetch vectorized search results with direct links to specific content.
[^21]: Requirement AI-TUTOR-FR-005: AI Tutor chatbot should provide course-specific guidance, including Socratic and storytelling learning styles.
[^22]: Requirement AI-TUTOR-FR-006: The chatbot should handle non-learning queries by providing an appropriate message.
[^23]: Requirement AI-TUTOR-FR-007: Users should be able to search within transcriptions for keywords or phrases.
[^24]: D69#9: KB_BRD_AITutor_Content_Transcription_Subtitling, Scope (part 2)
[^25]: D69#11: KB_BRD_AITutor_Content_Transcription_Subtitling, Scope (part 4)
[^26]: Requirement AI-TUTOR-FR-008: AI-powered subtitles should be generated in multiple languages.
[^27]: Requirement AI-TUTOR-FR-009: Users should have seamless integration with the iGOT platform to access all functionalities.
[^28]: Requirement AI-TUTOR-FR-010: Ensure progression is governed through mandatory level assessments and pre-assessment.
[^29]: D72#3: Q10 \| BRD \| Learning Pathways, 2. Business Drivers
[^30]: Requirement AI-TUTOR-FR-011: Each milestone includes one mandatory assessment.
[^31]: D72#4: Q10 \| BRD \| Learning Pathways, 3. Assumptions
[^32]: Requirement AI-TUTOR-FR-012: ✔ Course selection (mandatory/optional logic, search, filters, pagination)
[^33]: D72#5: Q10 \| BRD \| Learning Pathways, In Scope
[^34]: D73#6: Q10 \| FRS \| Learner Pathways, In Scope
[^35]: Requirement AI-TUTOR-FR-013: Pre-assessment mandatory → unlocks Milestone 1
[^36]: D72#9: Q10 \| BRD \| Learning Pathways, 6.3 Step 3: Sequence Settings
[^37]: Requirement AI-TUTOR-FR-014: Mandatory courses must be completed to access assessment
[^38]: Requirement AI-TUTOR-FR-015: BR-1: The system must allow entry of Title, Description, Learning Outcome, and Image.
[^39]: D72#12: Q10 \| BRD \| Learning Pathways, 7.1 Step 1 – Create Path Requirements
[^40]: Requirement AI-TUTOR-FR-016: BR-2: Title must be unique, 10–70 chars, and support allowed character set.
[^41]: Requirement AI-TUTOR-FR-017: BR-6: “Save Draft & Exit” must save incomplete data.
[^42]: Requirement AI-TUTOR-FR-018: BR-10: Deleting a milestone must show confirmation popup.
[^43]: D72#13: Q10 \| BRD \| Learning Pathways, 7.2 Step 2 – Learning Structure Requirements
[^44]: Requirement AI-TUTOR-FR-019: BR-13: Course cards must show thumbnail, name, date, mandatory/optional tag.
[^45]: Requirement AI-TUTOR-FR-020: BR-17: Pre-assessment must be configured once and appear before Milestone 1.
[^46]: Requirement AI-TUTOR-FR-021: BR-18: Every milestone must have exactly one assessment.
[^47]: Requirement AI-TUTOR-FR-022: BR-21: Lock/unlock rules must be displayed clearly.
[^48]: D72#14: Q10 \| BRD \| Learning Pathways, 7.3 Step 3 – Sequence Settings Requirements
[^49]: Requirement AI-TUTOR-FR-023: BR-27: Save Draft must store access settings.
[^50]: D72#15: Q10 \| BRD \| Learning Pathways, 7.4 Step 4 – Access Control Requirements
[^51]: Requirement AI-TUTOR-FR-024: BR-30: Locked milestones must show lock icon and message:
[^52]: D72#16: Q10 \| BRD \| Learning Pathways, 7.5 Learner View Requirements
[^53]: Requirement AI-TUTOR-FR-025: BR-31: Mandatory course items must show “Mandatory” tag.
[^54]: Requirement AI-TUTOR-FR-026: BR-47: Achievement and certificate must support download and social sharing.
[^55]: D72#19: Q10 \| BRD \| Learning Pathways, 7.8 Achievements & Certificates Requirements
[^56]: Requirement AI-TUTOR-FR-027: Enable organizations to create organized and step-by-step learning journeys using milestones, mandatory/optional content, and assessments.
[^57]: D73#4: Q10 \| FRS \| Learner Pathways, Business Drivers
[^58]: Requirement AI-TUTOR-FR-028: Use lock and unlock rules so learners follow the defined sequence and complete all mandatory requirements.
[^59]: Requirement AI-TUTOR-FR-029: Provide fields to create the Learning Path: Title (mandatory, 10–70 chars, supports allowed characters; duplicate title check with message “A path with this name already exists.”), Description (mandatory, multi-line, visible counter, max 1000 chars), Learning Outcome (rich text editor, mandatory, max 1000 chars, formatting: bold/italic/underline/bullets/numbering/font size), and Image Upload (mandatory, JPG/JPEG/PNG, max 2MB, preview, replace/remove, validations for missing/wrong format/oversize).
[^60]: D73#8: Q10 \| FRS \| Learner Pathways, Functional Requirements (part 1)
[^61]: Requirement AI-TUTOR-FR-030: Next → Learning Structure validates mandatory metadata (title, description, outcome, image) before moving to Step 2.
[^62]: Requirement AI-TUTOR-FR-031: Changes within milestone must auto-save when saved.
[^63]: Requirement AI-TUTOR-FR-032: Allow selecting courses via checkbox; selected courses appear as reorderable pills with thumbnail, tag (Mandatory/Optional), remove option, and support marking courses as Mandatory or Optional.
[^64]: D73#9: Q10 \| FRS \| Learner Pathways, Functional Requirements (part 2)
[^65]: Requirement AI-TUTOR-FR-033: Support Pre-assessment (not linked to milestones; mandatory by default; must be completed before Milestone 1) and Milestone assessments (each milestone has assessment settings).
[^66]: Requirement AI-TUTOR-FR-034: Provide clear visual cues: lock icons, “Locked” labels, stepper with filled/blank circles, mandatory tags, and messages when locked content is accessed: “This content is locked.
[^67]: D73#10: Q10 \| FRS \| Learner Pathways, Functional Requirements (part 3)
[^68]: Requirement AI-TUTOR-FR-035: Learning Path list must show columns (Path Name, Total Content, Content Type, Created By, Created On, Actions) with pagination (10/20/30/50), sorting, Live/Draft tabs, and search (min 2 chars, partial match).
[^69]: Requirement AI-TUTOR-FR-036: Actions menu (3-dot) must support Edit (with restricted editable metadata for live paths) and Delete (confirmation modal).
[^70]: Requirement AI-TUTOR-FR-037: Assignment of mandatory and optional courses within each level
[^71]: D74#5: SRS - Q10 \| Learning Pathway, The scope of the Learner Pathway includes:
[^72]: Requirement AI-TUTOR-FR-038: Each level contains a mandatory assessment that learners must pass, along with completing required courses, to progress.
[^73]: D74#6: SRS - Q10 \| Learning Pathway, 3.3 OVERVIEW
[^74]: Requirement AI-TUTOR-FR-039: Each level requires a mandatory assessment; progression is not possible without passing it
[^75]: D74#8: SRS - Q10 \| Learning Pathway, 3.3.2 LIMITATIONS
[^76]: Requirement AI-TUTOR-FR-040: Optional courses do not affect level clearance unless explicitly defined as mandatory
[^77]: Requirement AI-TUTOR-FR-041: Should have SPV Publisher role
[^78]: D74#10: SRS - Q10 \| Learning Pathway, 5.1 Q10 \| Learning Pathways\| Creation of Learning Pathways (part 1)
[^79]: D74#17: SRS - Q10 \| Learning Pathway, 5.4 Q10\| Learning Pathways \| Access Control (part 1)
[^80]: D74#19: SRS - Q10 \| Learning Pathway, 5.5 Learning Pathways \| Content Portal (part 1)
[^81]: Requirement AI-TUTOR-FR-042: Mandatory and must be unique.
[^82]: Requirement AI-TUTOR-FR-043: Length must be between 10 and 70 characters.
[^83]: Requirement AI-TUTOR-FR-044: Allows content creators to design and manage milestone-based learning structures by adding, organizing, and configuring milestones, courses, and assessments—ensuring learners progress through mandatory content, complete assessments, and unlock achievements and certificates in a controlled, structured pathway.
[^84]: D74#12: SRS - Q10 \| Learning Pathway, 5.2 Q10 \| Learning Pathways \| Learning Structure (part 1)
[^85]: Requirement AI-TUTOR-FR-045: Each milestone allows selection and management of mandatory and optional courses using search, filters, pagination, and sorting.
[^86]: D74#13: SRS - Q10 \| Learning Pathway, 5.2 Q10 \| Learning Pathways \| Learning Structure (part 2)
[^87]: Requirement AI-TUTOR-FR-046: A mandatory pre-assessment is configured at the top and must be completed before Milestone 1.
[^88]: Requirement AI-TUTOR-FR-047: Each milestone contains its own assessment, which must be completed to unlock the next milestone.
[^89]: Requirement AI-TUTOR-FR-048: Validation messages guide the user when required configurations (mandatory courses, assessment details) are missing.
[^90]: Requirement AI-TUTOR-FR-049: Should have SPV Publish leader role
[^91]: D74#14: SRS - Q10 \| Learning Pathway, 5.3 Q10 \| Learning Pathways \| Preview Path (part 1)
[^92]: Requirement AI-TUTOR-FR-050: Mandatory and optional courses are clearly labeled, and milestone numbers are shown.
[^93]: Requirement AI-TUTOR-FR-051: All previewed information must be pulled from the latest saved draft of the Learning Path.
[^94]: D74#15: SRS - Q10 \| Learning Pathway, 5.3 Q10 \| Learning Pathways \| Preview Path (part 2)
[^95]: Requirement AI-TUTOR-FR-052: Milestones must be displayed in the configured sequence with correct numbering.
[^96]: Requirement AI-TUTOR-FR-053: Pre-assessment must always appear before Milestone 1.
[^97]: Requirement AI-TUTOR-FR-054: Exactly one assessment must appear after each milestone.
[^98]: Requirement AI-TUTOR-FR-055: Assessments remain locked until all mandatory courses in the corresponding milestone are completed.
[^99]: D74#25: SRS - Q10 \| Learning Pathway, 5.7 Q10 \| Learning Pathways \| Learner Pathway Progression & Unlocking (part 2)
[^100]: Requirement AI-TUTOR-FR-056: Mandatory and Optional course labels must be displayed accurately.
[^101]: Requirement AI-TUTOR-FR-057: Lock icons must reflect the configured eligibility and completion logic.
[^102]: Requirement AI-TUTOR-FR-058: Estimated duration, content counts (modules, videos, PDFs), and assessment indicators must be auto-calculated from selected content.
[^103]: Requirement AI-TUTOR-FR-059: Access Control must follow the same behavior, options, and logic as the existing iGOT platform access settings.
[^104]: Requirement AI-TUTOR-FR-060: Users outside the eligibility criteria must see an appropriate restriction message.
[^105]: D74#18: SRS - Q10 \| Learning Pathway, 5.4 Q10\| Learning Pathways \| Access Control (part 2)
[^106]: Requirement AI-TUTOR-FR-061: Changes to access settings must be saved before the learning path can be published.
[^107]: Requirement AI-TUTOR-FR-062: Learning Paths must be categorized strictly under Live or Draft tabs based on their status.
[^108]: D74#20: SRS - Q10 \| Learning Pathway, 5.5 Learning Pathways \| Content Portal (part 2)
[^109]: Requirement AI-TUTOR-FR-063: Total Content must be auto-calculated as the sum of:
[^110]: Requirement AI-TUTOR-FR-064: If no match is found, an appropriate empty state must be shown.
[^111]: Requirement AI-TUTOR-FR-065: User-selected page size (10, 20, 30, 50) must persist during navigation within the session.
[^112]: Requirement AI-TUTOR-FR-066: Pagination must accurately reflect the total count (e.g., “1–10 of 86”).
[^113]: Requirement AI-TUTOR-FR-067: Delete action must always require explicit confirmation via popup.
[^114]: Requirement AI-TUTOR-FR-068: If the Learning Path has enrolled learners, the confirmation popup must be shown (mandatory).
[^115]: Requirement AI-TUTOR-FR-069: After successful deletion, the list must refresh automatically.
[^116]: Requirement AI-TUTOR-FR-070: The user must remain on the Learning Path List page.
[^117]: Requirement AI-TUTOR-FR-071: Filter selection must update results dynamically without page refresh.
[^118]: D74#23: SRS - Q10 \| Learning Pathway, 5.6 Q10 \| Learning Pathways \| Landing Page for the Learners (part 2)
[^119]: Requirement AI-TUTOR-FR-072: Skeleton loading must appear while pathways are being fetched.
[^120]: Requirement AI-TUTOR-FR-073: Empty state must be shown if no pathways match the selected filters.
[^121]: Requirement AI-TUTOR-FR-074: Pathway data (title, image, milestones, description) must remain consistent across Landing Page, Explore Page, and Detail Page views.
[^122]: Requirement AI-TUTOR-FR-075: Helps learners clearly understand pathway progression, mandatory requirements, and unlocking rules by visually indicating locked/unlocked milestones, assessments, and completion status—so they know exactly what to complete next to progress through the learning pathway.
[^123]: D74#24: SRS - Q10 \| Learning Pathway, 5.7 Q10 \| Learning Pathways \| Learner Pathway Progression & Unlocking (part 1)
[^124]: Requirement AI-TUTOR-FR-076: Assessments remain locked until all mandatory items in the milestone are completed.
[^125]: Requirement AI-TUTOR-FR-077: All milestones must be locked when a learner first views the pathway.
[^126]: Requirement AI-TUTOR-FR-078: All mandatory courses in the previous milestone are completed, and
[^127]: Requirement AI-TUTOR-FR-079: Unlocking of milestones and assessments must happen automatically without manual refresh.
[^128]: Requirement AI-TUTOR-FR-080: Incomplete mandatory items block both assessment access and next-milestone unlock.
[^129]: Requirement AI-TUTOR-FR-081: After exhausting attempts, a 7-day cool-off period must be enforced before retry.
[^130]: Requirement AI-TUTOR-FR-082: Locked milestones and assessments must show a lock icon and “Locked” label.
[^131]: Requirement AI-TUTOR-FR-083: Completed milestones must show a filled (orange) circle and completed status.
[^132]: Requirement AI-TUTOR-FR-084: Current and incomplete milestones must show an empty circle in the stepper.
[^133]: Requirement AI-TUTOR-FR-085: Clicking a locked milestone, course, or assessment must show:
[^134]: Requirement AI-TUTOR-FR-086: Progress indicators at item, milestone, and pathway level must always remain in sync with actual completion data.
[^135]: D74#26: SRS - Q10 \| Learning Pathway, 5.7 Q10 \| Learning Pathways \| Learner Pathway Progression & Unlocking (part 3)
[^136]: Requirement AI-TUTOR-FR-087: When a learner completes all mandatory courses and the assessment of a milestone, a congratulatory achievement pop-up is displayed.
[^137]: D74#27: SRS - Q10 \| Learning Pathway, 5.8 Q10 \| Learning Pathways \| Learner Achievements and Certificate (part 1)
[^138]: Requirement AI-TUTOR-FR-088: All mandatory courses in the milestone are completed, and
[^139]: D74#28: SRS - Q10 \| Learning Pathway, 5.8 Q10 \| Learning Pathways \| Learner Achievements and Certificate (part 2)
[^140]: Requirement AI-TUTOR-FR-089: The congratulatory pop-up must appear immediately after milestone completion.
[^141]: Requirement AI-TUTOR-FR-090: Each certificate must have a unique certificate number.
[^142]: Requirement AI-TUTOR-FR-091: QR code must map to a verifiable certificate record in the system.
[^143]: Requirement AI-TUTOR-FR-092: Karma points value (X) must be configurable by the system/admin.
[^144]: Requirement AI-TUTOR-FR-093: Certificate and achievement data must remain immutable after issuance (no edits allowed).
[^145]: D74#29: SRS - Q10 \| Learning Pathway, 5.8 Q10 \| Learning Pathways \| Learner Achievements and Certificate (part 3)
[^146]: Requirement AI-TUTOR-FR-094: If certificate generation fails, the system must retry and notify the learner with a non-blocking message.
[^147]: Requirement AI-TUTOR-FR-095: The user interface shall be implemented using software packages like Java applet, MS Frontpage, Enterprise Java beans, etc on the following languages
[^148]: D74#33: SRS - Q10 \| Learning Pathway, 7.2.1 USER INTERFACE
[^149]: Requirement AI-TUTOR-FR-096: The system shall use the HTTPS protocol(s) and TCP/IP protocol suite for communication over the intranet.
[^150]: D74#35: SRS - Q10 \| Learning Pathway, 7.2.3 COMMUNICATION INTERFACES
[^151]: Requirement AI-TUTOR-FR-097: The user must have an SSL certificate licensing registered web browser.
[^152]: Requirement AI-TUTOR-FR-098: The system shall have operations to protect the database from being corrupted or accidentally altered during a system failure.
[^153]: D74#36: SRS - Q10 \| Learning Pathway, 7.2.4 OPERATIONS
[^154]: Requirement AI-TUTOR-FR-099: Upon the introduction of the Designation based recommendation, the system portability remains constant, The application and introduced feature are Windows/Linux-based and should be compatible with other systems.
[^155]: D74#43: SRS - Q10 \| Learning Pathway, WEB:
[^156]: Requirement AI-TUTOR-FR-100: The end-user part is fully portable and any system using any web browser should be able to use the features of the application.
[^157]: Requirement AI-TUTOR-FR-101: This chatbot should be capable of understanding user queries and retrieving relevant content from a global database to enhance the learning experience.
[^158]: D11#2: KB-8926 Q8 \| iGOT AI (AI-driven Global Search) Chat Bot for Global Content Search \| Learner Portal, Description
[^159]: D7#2: KB-9831 Q8 \| iGOT AI (AI-driven Global Search) Chat Bot for Global Content Search \| MOBILE APP, Description
[^160]: Requirement AI-TUTOR-FR-102: Proposed Enhancement: Users should be able to search across the entire course content using the AI tutor, enabling more comprehensive and contextual search results.
[^161]: D12#2: KB-9941 Q8 \| AI Tutor \| Resource ID to be replaced with Course/content DO_ID , Description
[^162]: D22#2: KB-10093 Q8 \| AI Tutor \| Resource ID to be replaced with Course/content DO_ID \| Mobile App, Description
[^163]: D13#2: KB-9832 Q8 \| AI Tutor Chatbot for Content Specific Queries \| Mobile App, Description (part 1)
[^164]: D3#2: KB-8927 Q8 \| AI Tutor Chatbot for Content Specific Queries \| Learner Portal, Description (part 1)
[^165]: Requirement AI-TUTOR-FR-104: Users should be able to provide feedback on search results using thumbs up and down, with the option to add comments in AI global search and AI tutor.
[^166]: D14#2: KB-9890 Q8 \| Feedback Mechanism integration \| iGOT AI Global Search & AI tutor , Description
[^167]: D16#2: KB-10092 Q8 \| Feedback Mechanism integration \| iGOT AI Global Search & AI tutor \| Mobile App, Description
[^168]: Requirement AI-TUTOR-FR-105: Size of PDF and Video thumbnails should be small
[^169]: D15#2: KB-9889 Q8 \| UI Updates \| iGOT AI global search and AI Tutor, Description
[^170]: Requirement AI-TUTOR-FR-106: Users should be able to select "Storytelling" as their preferred learning style and initiate a conversation with the AI tutor to address course-specific queries in that mode.
[^171]: D17#2: KB-10094 Q8 \| AI Tutor \| Learning Style_Story Telling integration \| Mobile App, Description
[^172]: D20#2: KB-9942 Q8 \| AI Tutor \| Learning Style_Story Telling integration , Description
[^173]: Requirement AI-TUTOR-FR-107: When a user’s query yields no relevant results within the iGOT content universe, the system should automatically query internet sources using the content retrieval API provid.ed by the HYPR4 team.
[^174]: D21#2: KB-9944 Q8 \| AI Driven Global Search Chatbot \| content search api from Internet , Description
[^175]: D26#2: KB-10095 Q8 \| AI Driven Global Search Chatbot \| content search api from Internet \| Mobile App, Description
[^176]: Requirement AI-TUTOR-FR-108: Need to add minimize functionality for the Global Search Chatbot.
[^177]: D23#2: KB-10472 Q8 \| UI Updates V2 \| Global Search Chatbot & AI Tutor and Transcription and Subtitling, Description
[^178]: Requirement AI-TUTOR-FR-109: Retry option should be based on API status : Please talk to SAI for the error code(Could be 502)
[^179]: D30#2: KB-10474 Q8 \| Timeout error handling \| Global SearchChatbot and AI Tutor, Description
[^180]: Requirement AI-TUTOR-FR-110: Disable all the AI features like - AI Tutor, AI Sarthi etc
[^181]: D61#1: KB-13697 Disable all the AI features like - AI Tutor, AI Sarthi etc, Summary
[^182]: Requirement AI-TUTOR-FR-111: The “Show All” button should be removed when there is no Learning Pathways available.
[^183]: D63#2: KB-13155 Hot Fix \| Learning Path Homepage Strip Correction and AI-Tutor Update, Description
[^184]: Requirement AI-TUTOR-FR-112: Access to AI Tutor and Chatbot Search will be configurable based on designation and organization, allowing the feature to be enabled or disabled as required.
[^185]: D1#2: KB-12361 Q10 \| Ad-Hoc \| Configuration Update: AI Tutor & Chatbot Search Based on Designation and Organization., Description
[^186]: D1#3: KB-12361 Q10 \| Ad-Hoc \| Configuration Update: AI Tutor & Chatbot Search Based on Designation and Organization., Epic Solution
[^187]: Requirement AI-TUTOR-FR-113: FAQ chatbot will be merged with iGOT AI, where Issues and information tabs will be there in it as it is.
[^188]: D2#3: KB-8960 Q8 \| AI Initiatives \| AI BOT , AI Tutor , Content transcription and Subtitling, Epic Solution
[^189]: Requirement AI-TUTOR-FR-114: User-Centric Approach: Offering interactive learning support and real-time assistance creates a personalized experience.
[^190]: Requirement AI-TUTOR-FR-115: Collaboration with External Partner: The project will be delivered in collaboration with Google, which will be responsible for backend development and support.
[^191]: Requirement AI-TUTOR-FR-116: The project will be developed in collaboration with “Google” responsible for backend development and support.
[^192]: D69#5: KB_BRD_AITutor_Content_Transcription_Subtitling, Assumptions
[^193]: Requirement AI-TUTOR-FR-117: Users will have internet access to interact with the chatbot.
[^194]: Requirement AI-TUTOR-FR-118: The user will be registered on the iGOT platform.
[^195]: Requirement AI-TUTOR-FR-119: Content will be available in a structured format for indexing and retrieval.
[^196]: Requirement AI-TUTOR-FR-120: Integration with external APIs (HYPR4, Google services) will be seamless.
[^197]: Requirement AI-TUTOR-FR-121: No PIA of users will be shared with HYPR4 and Google services.
[^198]: Requirement AI-TUTOR-FR-122: RC (Restricted content) will be available based on authentication.
[^199]: Requirement AI-TUTOR-FR-123: UI development/integration of a RAG-based agentic chatbot that leverages NLP to enable precise and targeted content discovery across the platform.
[^200]: D69#8: KB_BRD_AITutor_Content_Transcription_Subtitling, Scope (part 1)
[^201]: Requirement AI-TUTOR-FR-124: The chatbot will assist users in finding relevant learning materials, including textual content and video clips, ensuring an intuitive and efficient search experience.
[^202]: D69#10: KB_BRD_AITutor_Content_Transcription_Subtitling, Scope (part 3)
[^203]: Requirement AI-TUTOR-FR-125: This AI-powered course tutor will allow users to ask course-specific questions, receive clarifications, and access content summaries, enhancing their learning experience.
[^204]: Requirement AI-TUTOR-FR-126: The chatbot will provide real-time support and assist users in discovering relevant learning materials, including textual content and segmented video clips, ensuring an intuitive and efficient search and learning process.
[^205]: Requirement AI-TUTOR-FR-127: Learning styles will be Socratic and Storytelling.
[^206]: Requirement AI-TUTOR-FR-128: Enables users to search, summarize, and reference key topics.
[^207]: Requirement AI-TUTOR-FR-129: Supports speaker identification and time-synced captions for clarity.
[^208]: Requirement AI-TUTOR-FR-130: Enables learners from different geographical regions to access content in their preferred language.
[^209]: Requirement AI-TUTOR-FR-131: Users can ask course-specific queries and get real-time clarifications.
[^210]: Requirement AI-TUTOR-FR-132: Enables text-based content access for learners with low internet bandwidth.
[^211]: Requirement AI-TUTOR-FR-133: Allows customization of subtitle fonts, sizes, and colors for better readability.
[^212]: Requirement AI-TUTOR-FR-134: The existing FAQ chatbot icon will be merged with iGOT AI
[^213]: Requirement AI-TUTOR-FR-135: Issues and Information queries tabs will be merged in the iGOT AI chatbot as separate chat windows as per UI
[^214]: Requirement AI-TUTOR-FR-136: Develop a RAG-based agentic chatbot that leverages NLP to enable precise and targeted content discovery across the platform.
[^215]: Requirement AI-TUTOR-FR-137: The user can see and access the iGOTSarthi chatbot.
[^216]: D69#12: KB_BRD_AITutor_Content_Transcription_Subtitling, Business Process (part 1)
[^217]: Requirement AI-TUTOR-FR-138: The user can enter a query to search or learn.
[^218]: Requirement AI-TUTOR-FR-139: Users can search for content based on titles, summaries, descriptions, meta tags, competencies, departments, and designations (where applicable).
[^219]: Requirement AI-TUTOR-FR-140: Response/results will be fetched from 3rd Party API shared by “Google Team”
[^220]: Requirement AI-TUTOR-FR-141: If the user clicks on any link of Content then the user will be redirected to a specific area and duration of the video/content (All type of content) by an automated enrollment process.
[^221]: Requirement AI-TUTOR-FR-142: Existing FAQ BOT will be integrated with AI-Driven “iGOT Sarthi” as per design.
[^222]: D69#13: KB_BRD_AITutor_Content_Transcription_Subtitling, Business Process (part 2)
[^223]: Requirement AI-TUTOR-FR-143: The user can access the GyanSarthi/AI Tutor chatbot from the Course TOC & Resources/player page.
[^224]: D69#15: KB_BRD_AITutor_Content_Transcription_Subtitling, 2. Accessing the Chatbot
[^225]: Requirement AI-TUTOR-FR-144: The chatbot is designed for interactive learning support through conversation.
[^226]: Requirement AI-TUTOR-FR-145: Once enrolled, the user can start the conversation seamlessly.
[^227]: D69#16: KB_BRD_AITutor_Content_Transcription_Subtitling, 3. Content Access Based on Enrollment
[^228]: Requirement AI-TUTOR-FR-146: The user can enter queries to search for content or request clarifications.
[^229]: D69#17: KB_BRD_AITutor_Content_Transcription_Subtitling, 4. Query Input & Processing
[^230]: Requirement AI-TUTOR-FR-147: Users can search for information based on:
[^231]: Requirement AI-TUTOR-FR-148: Users can select the learning style as per choice to start a conversation or learn things.
[^232]: Requirement AI-TUTOR-FR-149: Learning style categories will be shared by the Google team.
[^233]: Requirement AI-TUTOR-FR-150: Users can select any learning style and start conversations
[^234]: Requirement AI-TUTOR-FR-151: If the user does not select a learning style, there will not be any applied learning style.
[^235]: Requirement AI-TUTOR-FR-152: If the user clicks on any link of Content then the user will be redirected to a specific area and duration of the video/content (All type of content).
[^236]: D69#18: KB_BRD_AITutor_Content_Transcription_Subtitling, 5. Content Discovery & Results
[^237]: Requirement AI-TUTOR-FR-153: If the user selects the Learning style categories then the results/responses will be based on the selected category.
[^238]: Requirement AI-TUTOR-FR-154: Transcription will be placed as the first section of the player page as per UI.
[^239]: D69#23: KB_BRD_AITutor_Content_Transcription_Subtitling, 3. Accessing Transcription
[^240]: Requirement AI-TUTOR-FR-155: Once enrolled, the user can access both subtitling and transcription seamlessly.
[^241]: Requirement AI-TUTOR-FR-156: If already enrolled, the user can immediately view transcription and subtitles.
[^242]: Requirement AI-TUTOR-FR-157: Users can click on any word within the transcription.
[^243]: D69#25: KB_BRD_AITutor_Content_Transcription_Subtitling, 5. Interactive Transcription & Video Syncing
[^244]: Requirement AI-TUTOR-FR-158: Users can revisit and replay segmented video clips for quick learning.
[^245]: Requirement AI-TUTOR-FR-159: Users can input queries for content search using titles, summaries, descriptions, and meta tags.
[^246]: Requirement AI-TUTOR-FR-160: FAQ chatbot to be integrated with iGOT AI chatbot section on learner portal
[^247]: Requirement AI-TUTOR-FR-161: BR-8: Milestones can be renamed (≤70 chars).
[^248]: Requirement AI-TUTOR-FR-162: BR-9: Milestones can be reordered using drag-and-drop.
[^249]: Requirement AI-TUTOR-FR-163: BR-12: Admin can search, filter, and select courses.
[^250]: Requirement AI-TUTOR-FR-164: BR-14: Prevent duplicate course selection in a milestone.
[^251]: Requirement AI-TUTOR-FR-165: BR-16: Selected courses appear as pills with reorder & remove options.
[^252]: Requirement AI-TUTOR-FR-166: BR-19: Assessment contains title, score, duration, type, attempts, instructions.
[^253]: Requirement AI-TUTOR-FR-167: BR-26: Configure learner access per existing platform rules.
[^254]: Requirement AI-TUTOR-FR-168: BR-28: Publish makes the pathway visible to selected learners.
[^255]: Requirement AI-TUTOR-FR-169: BR-29: Learner sees Pre-assessment → Milestone 1 → Milestone 2 → …
[^256]: Requirement AI-TUTOR-FR-170: BR-33: Completing a milestone triggers an achievement pop-up.
[^257]: Requirement AI-TUTOR-FR-171: BR-34: Completing last milestone triggers final certificate generation.
[^258]: Requirement AI-TUTOR-FR-172: BR-41: Show filters: Category, Rating, Languages, Competency Area.
[^259]: D72#18: Q10 \| BRD \| Learning Pathways, 7.7 Explore Page Requirements
[^260]: Requirement AI-TUTOR-FR-173: BR-43: Path cards display banner, title, milestone count, short description.
[^261]: Requirement AI-TUTOR-FR-174: BR-46: Last milestone completion → final certificate issuance.
[^262]: Requirement AI-TUTOR-FR-175: Allow creators to link courses with competencies and automatically update competency summaries.
[^263]: Requirement AI-TUTOR-FR-176: Support learners in earning achievements, milestone badges, final certificates, and sharing them on social platforms.
[^264]: Requirement AI-TUTOR-FR-177: Network stability supports auto-save and draft-save operations through backend APIs.
[^265]: D73#5: Q10 \| FRS \| Learner Pathways, Assumptions
[^266]: Requirement AI-TUTOR-FR-178: Support Save Draft & Exit that stores partial data as draft and redirects to listing with success message.
[^267]: Requirement AI-TUTOR-FR-179: Provide a searchable, filterable, paginated course picker showing course cards (thumbnail, title, publish date).
[^268]: Requirement AI-TUTOR-FR-180: Prevent duplicate additions with message: “This course is already added to Milestone 'X'.” Provide sorting and Clear All option.
[^269]: Requirement AI-TUTOR-FR-181: Show a collapsible competency summary (Behavioural, Functional, Domain) updating based on selected courses.
[^270]: Requirement AI-TUTOR-FR-182: Config fields: title (max 70), type (Basic/Advanced), attempts (1–10), passing score (1–100), duration (non-zero minutes/hours), instructions (max 1000 chars), and Add Questions.
[^271]: Requirement AI-TUTOR-FR-183: Completion of milestone assessments unlocks the next milestone; completion of last milestone assessment triggers final certificate.
[^272]: Requirement AI-TUTOR-FR-184: Enforce attempts (5) and a 7-day cool-off where applicable.
[^273]: Requirement AI-TUTOR-FR-185: Complete previous milestone to view the module.” Show assessment card details (e.g., number of questions).
[^274]: Requirement AI-TUTOR-FR-186: On milestone completion show achievement pop-up (downloadable, shareable, QR-verifiable).
[^275]: Requirement AI-TUTOR-FR-187: On final completion generate certificate (learner name, path name, date, logos, unique ID, QR), save under My Learning, and allow social sharing (LinkedIn, Facebook, Twitter, WhatsApp, Email).
[^276]: Requirement AI-TUTOR-FR-188: The system relies on internal completion and assessment data and does not support external learning validation
[^277]: Requirement AI-TUTOR-FR-189: Enables SPV Publishers to quickly create, validate, and save a structured learning path by defining core details (title, description, outcomes, image) before progressing to build the learning structure and control access.
[^278]: Requirement AI-TUTOR-FR-190: Will navigate to create learning pathway on click of create new learning pathway
[^279]: Requirement AI-TUTOR-FR-191: Save Draft & Exit allows saving incomplete data.
[^280]: D74#11: SRS - Q10 \| Learning Pathway, 5.1 Q10 \| Learning Pathways\| Creation of Learning Pathways (part 2)
[^281]: Requirement AI-TUTOR-FR-192: System supports drag-and-drop interactions for milestones and courses.
[^282]: Requirement AI-TUTOR-FR-193: The user can add, rename, reorder, expand/collapse, and delete milestones within the Learning Structure.
[^283]: Requirement AI-TUTOR-FR-194: “Start my journey” will not be shown for SPV Publisher in preview mode.
[^284]: Requirement AI-TUTOR-FR-195: Allows the SPV Publisher to define visibility, enrollment, and access rules for a learning path controlling which users or groups can view, enroll in, and launch the pathway, in alignment with existing iGOT access-setting behavior.
[^285]: Requirement AI-TUTOR-FR-196: The publisher can configure who can:
[^286]: Requirement AI-TUTOR-FR-197: Access can be defined based on applicable criteria such as user role, organization, group, or other supported eligibility rules.
[^287]: Requirement AI-TUTOR-FR-198: Allows the SPV Publisher to view, search, filter, and manage all Learning Paths (Live and Draft) from a single list—enabling quick access for editing and safe deletion through a structured, paginated table with confirmation safeguards.
[^288]: Requirement AI-TUTOR-FR-199: The SPV Publisher can view all Learning Paths in a tabular list with Live and Draft tabs.
[^289]: Requirement AI-TUTOR-FR-200: Publishers can sort columns, search learning paths by name, and navigate using pagination controls.
[^290]: Requirement AI-TUTOR-FR-201: Supports partial, case-insensitive match on Learning Path Name.
[^291]: Requirement AI-TUTOR-FR-202: Enables learners to discover, browse, and explore available learning pathways from the landing page and a full catalog, helping them select and start a learning journey easily.
[^292]: D74#22: SRS - Q10 \| Learning Pathway, 5.6 Q10 \| Learning Pathways \| Landing Page for the Learners (part 1)
[^293]: Requirement AI-TUTOR-FR-203: Learners can apply multiple filters, see instant results with skeleton loading, and clear filters using Clear All.
[^294]: Requirement AI-TUTOR-FR-204: Pathway cards on the Explore Page allow easy navigation to detailed pathway views.
[^295]: Requirement AI-TUTOR-FR-205: Multiple filters across categories can be applied simultaneously.
[^296]: Requirement AI-TUTOR-FR-206: Milestone achievements can be downloaded, shared on social platforms, and verified via QR code.
[^297]: Requirement AI-TUTOR-FR-207: Learners can download and share achievements and certificates via LinkedIn, Facebook, Twitter, WhatsApp, Email.
[^298]: Requirement AI-TUTOR-FR-208: Nginx will be used as a web server.
[^299]: D74#32: SRS - Q10 \| Learning Pathway, 7.2 SYSTEM INTERFACE
[^300]: Requirement AI-TUTOR-FR-209: The actual program that will perform the operations is written in Java/J2EE 1.8
[^301]: Requirement AI-TUTOR-FR-210: JavaScript is a light weight, object oriented, cross platform scripting language, will mainly be used within the webpages
[^302]: Requirement AI-TUTOR-FR-211: Dart is a general-purpose programming language that can be used for a wide range of applications, including web development, server-side programming, and mobile app development.
[^303]: Requirement AI-TUTOR-FR-212: Server-side: An Apache web server will accept all requests from the client and forward it accordingly.
[^304]: D74#34: SRS - Q10 \| Learning Pathway, 7.2.2 SOFTWARE INTERFACE
[^305]: Requirement AI-TUTOR-FR-213: A database will be hosted centrally using PostgreS and Teradata.
[^306]: Requirement AI-TUTOR-FR-214: Client-side: A Windows/Linux OS which is capable of running a modern web browser that supports JavaScript and HTML5 will be used
[^307]: Requirement AI-TUTOR-FR-215: If the user is not enrolled, they must enroll before accessing the full content.
[^308]: D62#4: KB: 8960 \| Q8 \| iGOT AI, AI Tutor, Content Transcription and Subtitling \| Taranto & HYPR4 \|12th April, Journey 1
[^309]: Requirement AI-TUTOR-FR-216: Mandatory/optional tagging via slide toggle.
[^310]: D76#4: README-01-As-Built-Requirements.md, README-01-As-Built-Requirements.md (part 4)
[^311]: Requirement AI-TUTOR-FR-217: This matches the BRD's "must be configured before publish."
[^312]: D76#5: README-01-As-Built-Requirements.md, README-01-As-Built-Requirements.md (part 5)
[^313]: Requirement AI-TUTOR-FR-218: Discovery is no longer assessed as "missing" — it's "mechanism present, content-inclusion unconfirmed" — a meaningfully different, lower-severity finding that should be validated against the live remote config before being treated as a defect.
[^314]: D76#20: README-01-As-Built-Requirements.md, README-01-As-Built-Requirements.md (part 20)
[^315]: Requirement AI-TUTOR-FR-219: alt all mandatory courses in milestone done
[^316]: D77#7: README-02-HLD (55686b22-a3f7-48df-9464-786871c82474).md, README-02-HLD (55686b22-a3f7-48df-9464-786871c82474).md (part 7)
[^317]: Requirement AI-TUTOR-FR-220: │ │ └── lp-milestone (per-milestone: course search/pick, mandatory toggle,
[^318]: D79#9: README-03-LLD (4366e185-76b4-4b32-9084-43348060d706).md, README-03-LLD (4366e185-76b4-4b32-9084-43348060d706).md (part 9)
[^319]: Requirement AI-TUTOR-FR-221: Initial lock state computed: milestone 0 locked unless preliminary assessment already complete; all subsequent milestones locked. ### d + e) Learner Completes Mandatory Course → Assessment Unlocks → Next Milestone Unlocks
[^320]: D79#14: README-03-LLD (4366e185-76b4-4b32-9084-43348060d706).md, README-03-LLD (4366e185-76b4-4b32-9084-43348060d706).md (part 14)
[^321]: Requirement AI-TUTOR-FR-222: A0["true if milestone.status == 0\n(mandatory courses still incomplete)"]
[^322]: D79#19: README-03-LLD (4366e185-76b4-4b32-9084-43348060d706).md, README-03-LLD (4366e185-76b4-4b32-9084-43348060d706).md (part 19)
[^323]: Requirement AI-TUTOR-NFR-001: The list must display only Learning Paths created or accessible to the logged-in SPV Publisher.
[^324]: Requirement AI-TUTOR-NFR-002: If the learner dismisses it, the achievement must still be accessible later from the profile.
[^325]: Requirement AI-TUTOR-NFR-003: The user interface of Karmayogi Bharat shall provide a very intuitive and simple interface to the user so that the user can easily navigate through pages.
[^326]: D74#37: SRS - Q10 \| Learning Pathway, 8.1 USABILITY REQUIREMENTS
[^327]: Requirement AI-TUTOR-NFR-004: Response Time: Average response time shall be less than 3-5 seconds (Note: No SLA is defined in the RFP.
[^328]: D74#38: SRS - Q10 \| Learning Pathway, 8.2 PERFORMANCE REQUIREMENTS
[^329]: Requirement AI-TUTOR-NFR-005: However as per industry standard every page’s average response time should be between of 3 to 5 seconds)
[^330]: Requirement AI-TUTOR-NFR-006: Restricted areas of the application shall be accessible through pre-defined user access rights.
[^331]: D74#39: SRS - Q10 \| Learning Pathway, 8.3 SECURITY
[^332]: Requirement AI-TUTOR-NFR-007: Database security should provide different layers of database users with overall control of the database security administrator, only authorized database administration users with assigned privileges shall be allowed to access the database.
[^333]: Requirement AI-TUTOR-NFR-008: A separate audit trail should be maintained for any direct modification, deletion, and addition in Postgres and Teradata database in database structure or records.
[^334]: Requirement AI-TUTOR-NFR-009: Users, even the database administrator should not be allowed to tamper with the audit log.
[^335]: Requirement AI-TUTOR-NFR-010: Network traffic shall be encrypted using SSL & secured connectivity between the ITD office and the data center where the application will be hosted.
[^336]: Requirement AI-TUTOR-NFR-011: Application infrastructure shall be hosted in a DMZ & firewall and IPS shall be installed to detect malicious activities.
[^337]: Requirement AI-TUTOR-NFR-012: The portal should also be tested against the OWASP 2017 top 10 list of security vulnerabilities.
[^338]: Requirement AI-TUTOR-NFR-013: It is envisaged that KB shall have a high degree of maintainability.
[^339]: D74#40: SRS - Q10 \| Learning Pathway, 8.4 MAINTAINABILITY
[^340]: Requirement AI-TUTOR-NFR-014: RTO shall be 8 hours for business-critical systems and 48 hours for other systems
[^341]: Requirement AI-TUTOR-NFR-015: This tool should accurately transcribe spoken content and generate subtitles to improve accessibility and user comprehension.
[^342]: D19#2: KB-10091 Q8 \| Content Subtitling and Transcription \| Mobile App, Description (part 1)
[^343]: D6#2: KB-8928 Q8 \| Content Subtitling and Transcription \| Learner Portal, Description (part 1)
[^344]: Requirement AI-TUTOR-NFR-016: Scalability and Accessibility: The chatbot’s AI capabilities allow it to scale with the platform's growing user base and usability while ensuring accessibility for diverse learners.
[^345]: Requirement AI-TUTOR-NFR-017: Enable powerful visibility into pathway progress via Looker dashboards for monitoring performance and audit history.
[^346]: Requirement AI-TUTOR-NFR-018: Capacity: The system will be able to accommodate 25000 concurrent users in Production env.
[^347]: Requirement AI-TUTOR-NFR-019: The application will store data that are critical concerning security.
[^348]: Requirement AI-TUTOR-NFR-020: Adequate safety measures are to be incorporated during the development stage to prevent vulnerabilities and build a secure code for these services.
[^349]: Requirement AI-TUTOR-NFR-021: It will be able to accommodate 25000 concurrent users in the Production environment.
[^350]: D74#41: SRS - Q10 \| Learning Pathway, 8.5 SCALABILITY
[^351]: Requirement AI-TUTOR-CON-001: Allow Content Creators to design customized pathways with up to five milestones, mixing mandatory and optional courses.
[^352]: Requirement AI-TUTOR-CON-002: Every milestone must contain at least one mandatory course.
[^353]: Requirement AI-TUTOR-CON-003: A pre-assessment is mandatory and appears before Milestone 1.
[^354]: Requirement AI-TUTOR-CON-004: Editing restrictions apply once a pathway is made Live—only limited metadata can be updated.
[^355]: Requirement AI-TUTOR-CON-005: Validation: Each milestone must contain at least one mandatory course.
[^356]: D72#8: Q10 \| BRD \| Learning Pathways, 6.2 Step 2: Learning Structure
[^357]: Requirement AI-TUTOR-CON-006: BR-3: Description and Learning Outcome must support up to 1000 chars.
[^358]: Requirement AI-TUTOR-CON-007: BR-4: Image upload must accept JPG/JPEG/PNG up to 2MB, with thumbnail preview.
[^359]: Requirement AI-TUTOR-CON-008: BR-15: At least one mandatory course is required for every milestone.
[^360]: Requirement AI-TUTOR-CON-009: BR-20: Assessment unlocks only after mandatory items are completed.
[^361]: Requirement AI-TUTOR-CON-010: BR-25: Assessment unlocks only when all mandatory courses are completed.
[^362]: Requirement AI-TUTOR-CON-011: BR-32: Assessment unlocks only after mandatory courses are completed.
[^363]: Requirement AI-TUTOR-CON-012: If a milestone has zero mandatory courses, show warning: “Milestone must contain at least one mandatory course.” Removing a course requires confirmation.
[^364]: Requirement AI-TUTOR-CON-013: Assessment unlocks only after all mandatory courses in that milestone are completed.
[^365]: Requirement AI-TUTOR-CON-014: A milestone unlocks only after previous milestone’s mandatory courses and assessment are completed.
[^366]: Requirement AI-TUTOR-CON-015: Each pathway can have up to five levels, with each level containing a combination of mandatory and optional courses.
[^367]: Requirement AI-TUTOR-CON-016: The SPV Publisher enters required path details, receives real-time field validations and error messages, can save progress as a draft at any time, and proceeds to the next step only when all mandatory inputs are valid.
[^368]: Requirement AI-TUTOR-CON-017: Duplicate titles are not allowed.
[^369]: Requirement AI-TUTOR-CON-018: At least one learning outcome must be provided.
[^370]: Requirement AI-TUTOR-CON-019: User cannot proceed to Step 2: Learning Structure unless all mandatory fields are valid.
[^371]: Requirement AI-TUTOR-CON-020: Courses must appear under their assigned milestones only.
[^372]: Requirement AI-TUTOR-CON-021: At least one valid access/visibility configuration must be defined before publishing the learning path.
[^373]: Requirement AI-TUTOR-CON-022: All other fields must be read-only.
[^374]: Requirement AI-TUTOR-CON-023: A milestone unlocks only when all mandatory courses and the assessment of the previous milestone are completed.
[^375]: Requirement AI-TUTOR-CON-024: Mandatory courses are clearly marked with a Mandatory tag and cannot be skipped.
[^376]: Requirement AI-TUTOR-CON-025: Mandatory learning items cannot be skipped.
[^377]: Requirement AI-TUTOR-CON-026: Shared links must open a read-only, verifiable view.
[^378]: Requirement AI-TUTOR-CON-027: Learner progression must not be rolled back due to certificate-generation errors.
[^379]: Requirement AI-TUTOR-CON-029: The automated transcription and subtitling feature will be available in supported languages only.
[^380]: Requirement AI-TUTOR-CON-030: A Learning Pathway can contain up to 5 milestones.
[^381]: Requirement AI-TUTOR-CON-031: BR-7: Admin can add up to 5 milestones.
[^382]: Requirement AI-TUTOR-CON-032: BR-22: Admin cannot alter these rules; they are derived automatically.
[^383]: Requirement AI-TUTOR-CON-033: Draft saving within structure requires at least one milestone.
[^384]: Requirement AI-TUTOR-CON-034: Enforce character-limit validations (title 255, description 2000, instructions 1000) and block publish when required fields are missing.
[^385]: Requirement AI-TUTOR-CON-035: Allow adding milestones via “Add new milestone” (default name “Milestone X”, description up to 1000 chars), editing milestone name (max 70 chars) and other settings, drag-and-drop reordering with automatic renumbering, expand/collapse, and deletion with confirmation and automatic re-adjustment.
[^386]: Requirement AI-TUTOR-CON-036: Enforce that only courses with public access are visible.
[^387]: Requirement AI-TUTOR-CON-037: A maximum of five levels can be created per learner pathway
[^388]: Requirement AI-TUTOR-CON-038: The user can save the learning path as a draft or preview a read-only version before publishing.
[^389]: Requirement AI-TUTOR-CON-039: Allows the SPV Publisher to review a read-only, learner-facing view of the complete learning pathway to verify structure, sequencing, assessments, progression rules, and overall presentation before publishing.
[^390]: Requirement AI-TUTOR-CON-040: Preview mode is strictly read-only; no fields, milestones, courses, or assessments can be edited.
[^391]: Requirement AI-TUTOR-CON-041: The learning path can only be published once valid access settings are applied.
[^392]: Requirement AI-TUTOR-CON-042: Only users meeting the configured visibility criteria can see the learning path in listings or search results.
[^393]: Requirement AI-TUTOR-CON-043: Only eligible users (based on configured rules) can enroll in the learning path.
[^394]: Requirement AI-TUTOR-CON-044: Learners can start or consume the learning path only after successful enrollment and if access permissions allow.
[^395]: Requirement AI-TUTOR-CON-045: Learners can view only those learning pathways for which they meet the configured access and visibility criteria.
[^396]: Requirement AI-TUTOR-CON-046: Each assessment allows a maximum of 5 attempts.
[^397]: Requirement AI-TUTOR-CON-047: Each milestone achievement can be earned only once per learner, even if the milestone is revisited.
[^398]: Requirement AI-TUTOR-CON-048: Only completed and issued achievements/certificates can be downloaded or shared.
[^399]: Requirement AI-TUTOR-CON-049: ├── components/viewer-top-bar/ (isLearningPathway-gated mandatory-only progress label)
[^400]: D79#10: README-03-LLD (4366e185-76b4-4b32-9084-43348060d706).md, README-03-LLD (4366e185-76b4-4b32-9084-43348060d706).md (part 10)
