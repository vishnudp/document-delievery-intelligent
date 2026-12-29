# AI Tutor: SDD

_Generated from approved source baseline 49f981af25 and requirement baseline v1, code at sunbird-cb-portal@8e13923. Every statement links to its evidence below._

## Design scope

AI Tutor is a course-specific chatbot interface designed to provide real-time assistance to learners through text-based content search, dynamically checking user permissions to ensure only authorized content is displayed, and excluding SCORM content and assessments to maintain platform security.[^1][^2]

The feature was initially intended to support course-specific queries by identifying user intent, tagging learning styles, and retrieving segmented video clips with time-stamped previews, but implementation shifted to focus on text-based search to avoid assessment interactions and ensure compliance with security policies.[^2]

AI Tutor's scope includes mobile-responsive chatbot functionality accessible via the Player Page's bottom navigation, with user eligibility determined by designation, organization, and course enrollment status, while explicitly excluding SCORM content and assessments.[^2][^3]

## Solution at a glance

![Solution at a glance](diagrams/h-solution-a455265e29.svg)

_What this diagram is drawn from:_[^2][^1][^4][^3][^5][^6]

AI Tutor provides a mobile-responsive chatbot interface accessible via the Player Page bottom navigation, designed to help learners with course-specific queries through text-based search. The system dynamically checks user permissions before returning restricted content, ensuring only authorized users can access course materials.[^2][^1]

User access is controlled through integration with existing authentication mechanisms, verifying enrollment status and role to determine authorized content. This prevents unauthorized access to restricted course materials while maintaining compliance with data privacy requirements.[^1][^4]

The chatbot generates video transcriptions and subtitles for learning content, enabling users to search within transcriptions and access multilingual subtitles, particularly beneficial in environments with poor internet connectivity or for users with hearing impairments.[^3]

## Design decisions

AI Tutor was designed to provide course-specific real-time assistance through a chatbot interface that dynamically checks user permissions before returning restricted content, ensuring only authorized users can access relevant course materials.[^1][^2]

The system integrates with existing access control mechanisms to verify user roles, course enrollments, and permission levels before displaying restricted content in search results, preventing unauthorized access to course materials.[^1][^4]

User segmentation for AI Tutor is determined by designation, organization, and enrollment status, with eligibility controlled through the user's authentication and role-based permissions.[^3][^7]

The chatbot interface is mobile-responsive and accessible via the bottom navigation on the Player Page, with functionality restricted to users enrolled in courses and excluding SCORM content and assessments to maintain security.[^2]

AI Tutor generates automated video transcriptions and subtitles for learning content, enabling users to search within transcriptions and access multilingual subtitles, as part of the initial scope.[^3]

The requirement for dynamic access checks was not fully implemented in the code, as the chatbot does not enforce the permission check, leading to potential exposure of unauthorized content.[^8]

Retry functionality for the chatbot is based on API status codes, with specific error handling for 502 errors as defined in the requirements.[^9]

No data models were found in the code for AI Tutor, indicating that the feature relies on existing data structures and access control mechanisms rather than new models.[^10]

## Data design

AI Tutor's data design focuses on user access control and content permissions, ensuring that only authorized users can retrieve restricted course content through dynamic permission checks.[^1][^4][^3]

The system integrates with existing access control mechanisms to verify user roles, course enrollments, and permission levels before displaying restricted content in search results, as defined in the business requirements.[^1][^4]

User access to AI Tutor is determined by designation, organization, and enrollment status, with the system checking these attributes to ensure users can only access content they are authorized to view.[^7][^3]

The chatbot dynamically checks user permissions before returning search results, but the implementation does not enforce this check, leading to potential exposure of unauthorized content.[^8][^3]

No data models were found in the codebase for AI Tutor, indicating that the feature relies on existing access control mechanisms rather than custom data structures.[^10]

## Interfaces

AI Tutor provides a chatbot interface that dynamically checks user permissions before returning search results to ensure only authorized content is displayed, as required by the business rules for restricted content access.[^1][^4]

The system integrates with existing access control mechanisms to verify user roles, course enrollments, and permission levels before displaying restricted content in search results, preventing unauthorized access to course materials.[^1][^4]

AI Tutor's user segmentation and eligibility are determined by the user's designation, organization, and enrollment status, ensuring that only authorized users can retrieve restricted course data.[^3]

The chatbot interface is accessible via the bottom navigation on the Player Page and is mobile-responsive, allowing users to interact with course-specific content through text-based queries.[^2]

AI Tutor dynamically checks user access permissions before returning search results, but the implementation does not enforce this check, leading to potential exposure of unauthorized content.[^8]

## Security and access

AI Tutor dynamically checks user access permissions before returning search results to ensure only authorized content is displayed, as defined in the business requirements for content access control.[^1][^4][^3]

The system integrates with existing access control mechanisms to verify user roles, course enrollments, and permission levels before displaying restricted content in search results.[^1][^4][^3]

User access to AI Tutor and Chatbot Search is configurable based on designation and organization, allowing administrators to enable or disable the feature as required.[^7][^4]

Restricted content is available only to users who have been authenticated and authorized through the system's access control mechanisms.[^11][^3]

Unauthorized content is excluded from search results to prevent exposure of restricted course materials.[^1][^3]

The chatbot does not enforce user permission checks in the current implementation, leading to potential exposure of unauthorized content.[^8]

## Requirement traceability

| Requirement | Statement | Sources |
|---|---|---|
| AI-TUTOR-BR-001 | Seamless Integration: Ensuring compatibility with the iGOT platform allows for smooth adoption without disrupting existing workflows. | [^12] |
| AI-TUTOR-BR-002 | The purpose of the Learner Pathway feature is to enable structured, goal-oriented learning by guiding learners through a predefined sequence of learning milestones. | [^13] |
| AI-TUTOR-CON-001 | Allow Content Creators to design customized pathways with up to five milestones, mixing mandatory and optional courses. | [^14] |
| AI-TUTOR-CON-002 | Every milestone must contain at least one mandatory course. | [^15] |
| AI-TUTOR-CON-003 | A pre-assessment is mandatory and appears before Milestone 1. | [^16] |
| AI-TUTOR-CON-004 | Editing restrictions apply once a pathway is made Live—only limited metadata can be updated. | [^17] |
| AI-TUTOR-CON-005 | Validation: Each milestone must contain at least one mandatory course. | [^18] |
| AI-TUTOR-CON-006 | BR-3: Description and Learning Outcome must support up to 1000 chars. | [^19] |
| AI-TUTOR-CON-007 | BR-4: Image upload must accept JPG/JPEG/PNG up to 2MB, with thumbnail preview. | [^20] |
| AI-TUTOR-CON-008 | BR-15: At least one mandatory course is required for every milestone. | [^21] |
| AI-TUTOR-CON-009 | BR-20: Assessment unlocks only after mandatory items are completed. | [^22] |
| AI-TUTOR-CON-010 | BR-25: Assessment unlocks only when all mandatory courses are completed. | [^23] |
| AI-TUTOR-CON-011 | BR-32: Assessment unlocks only after mandatory courses are completed. | [^24] |
| AI-TUTOR-CON-012 | If a milestone has zero mandatory courses, show warning: “Milestone must contain at least one mandatory course.” Removing a course requires confirmation. | [^25] |
| AI-TUTOR-CON-013 | Assessment unlocks only after all mandatory courses in that milestone are completed. | [^26] |
| AI-TUTOR-CON-014 | A milestone unlocks only after previous milestone’s mandatory courses and assessment are completed. | [^27] |
| AI-TUTOR-CON-015 | Each pathway can have up to five levels, with each level containing a combination of mandatory and optional courses. | [^28] |
| AI-TUTOR-CON-016 | The SPV Publisher enters required path details, receives real-time field validations and error messages, can save progress as a draft at any time, and proceeds to the next step only when all mandatory inputs are valid. | [^29] |
| AI-TUTOR-CON-017 | Duplicate titles are not allowed. | [^30] |
| AI-TUTOR-CON-018 | At least one learning outcome must be provided. | [^31] |
| AI-TUTOR-CON-019 | User cannot proceed to Step 2: Learning Structure unless all mandatory fields are valid. | [^32] |
| AI-TUTOR-CON-020 | Courses must appear under their assigned milestones only. | [^33] |
| AI-TUTOR-CON-021 | At least one valid access/visibility configuration must be defined before publishing the learning path. | [^34] |
| AI-TUTOR-CON-022 | All other fields must be read-only. | [^35] |
| AI-TUTOR-CON-023 | A milestone unlocks only when all mandatory courses and the assessment of the previous milestone are completed. | [^36] |
| AI-TUTOR-CON-024 | Mandatory courses are clearly marked with a Mandatory tag and cannot be skipped. | [^37] |
| AI-TUTOR-CON-025 | Mandatory learning items cannot be skipped. | [^38] |
| AI-TUTOR-CON-026 | Shared links must open a read-only, verifiable view. | [^39] |
| AI-TUTOR-CON-027 | Learner progression must not be rolled back due to certificate-generation errors. | [^40] |
| AI-TUTOR-CON-028 | When a user queries the chatbot, it should dynamically check the user's content access permissions and return results only from content they are authorized to view. | [^1] |
| AI-TUTOR-CON-029 | The automated transcription and subtitling feature will be available in supported languages only. | [^41] |
| AI-TUTOR-CON-030 | A Learning Pathway can contain up to 5 milestones. | [^42] |
| AI-TUTOR-CON-031 | BR-7: Admin can add up to 5 milestones. | [^43] |
| AI-TUTOR-CON-032 | BR-22: Admin cannot alter these rules; they are derived automatically. | [^44] |
| AI-TUTOR-CON-033 | Draft saving within structure requires at least one milestone. | [^45] |
| AI-TUTOR-CON-034 | Enforce character-limit validations (title 255, description 2000, instructions 1000) and block publish when required fields are missing. | [^46] |
| AI-TUTOR-CON-035 | Allow adding milestones via “Add new milestone” (default name “Milestone X”, description up to 1000 chars), editing milestone name (max 70 chars) and other settings, drag-and-drop reordering with automatic renumbering, expand/collapse, and deletion with confirmation and automatic re-adjustment. | [^47] |
| AI-TUTOR-CON-036 | Enforce that only courses with public access are visible. | [^48] |
| AI-TUTOR-CON-037 | A maximum of five levels can be created per learner pathway | [^49] |
| AI-TUTOR-CON-038 | The user can save the learning path as a draft or preview a read-only version before publishing. | [^50] |
| AI-TUTOR-CON-039 | Allows the SPV Publisher to review a read-only, learner-facing view of the complete learning pathway to verify structure, sequencing, assessments, progression rules, and overall presentation before publishing. | [^51] |
| AI-TUTOR-CON-040 | Preview mode is strictly read-only; no fields, milestones, courses, or assessments can be edited. | [^52] |
| AI-TUTOR-CON-041 | The learning path can only be published once valid access settings are applied. | [^53] |
| AI-TUTOR-CON-042 | Only users meeting the configured visibility criteria can see the learning path in listings or search results. | [^54] |
| AI-TUTOR-CON-043 | Only eligible users (based on configured rules) can enroll in the learning path. | [^55] |
| AI-TUTOR-CON-044 | Learners can start or consume the learning path only after successful enrollment and if access permissions allow. | [^56] |
| AI-TUTOR-CON-045 | Learners can view only those learning pathways for which they meet the configured access and visibility criteria. | [^57] |
| AI-TUTOR-CON-046 | Each assessment allows a maximum of 5 attempts. | [^58] |
| AI-TUTOR-CON-047 | Each milestone achievement can be earned only once per learner, even if the milestone is revisited. | [^59] |
| AI-TUTOR-CON-048 | Only completed and issued achievements/certificates can be downloaded or shared. | [^60] |
| AI-TUTOR-CON-049 | ├── components/viewer-top-bar/ (isLearningPathway-gated mandatory-only progress label) | [^61] |
| AI-TUTOR-FR-001 | The user must enroll manually by clicking the "Enroll" button on the TOC page. | [^62] |
| AI-TUTOR-FR-002 | Users should be able to log in to iGOT with valid credentials before accessing any chatbot functionalities. | [^63] |
| AI-TUTOR-FR-003 | The chatbot should provide AI-powered content discovery based on user queries using NLP. | [^64] |
| AI-TUTOR-FR-004 | The chatbot should fetch vectorized search results with direct links to specific content. | [^65] |
| AI-TUTOR-FR-005 | AI Tutor chatbot should provide course-specific guidance, including Socratic and storytelling learning styles. | [^66] |
| AI-TUTOR-FR-006 | The chatbot should handle non-learning queries by providing an appropriate message. | [^67] |
| AI-TUTOR-FR-007 | Users should be able to search within transcriptions for keywords or phrases. | [^68] |
| AI-TUTOR-FR-008 | AI-powered subtitles should be generated in multiple languages. | [^69] |
| AI-TUTOR-FR-009 | Users should have seamless integration with the iGOT platform to access all functionalities. | [^70] |
| AI-TUTOR-FR-010 | Ensure progression is governed through mandatory level assessments and pre-assessment. | [^71] |
| AI-TUTOR-FR-011 | Each milestone includes one mandatory assessment. | [^72] |
| AI-TUTOR-FR-012 | ✔ Course selection (mandatory/optional logic, search, filters, pagination) | [^73] |
| AI-TUTOR-FR-013 | Pre-assessment mandatory → unlocks Milestone 1 | [^74] |
| AI-TUTOR-FR-014 | Mandatory courses must be completed to access assessment | [^75] |
| AI-TUTOR-FR-015 | BR-1: The system must allow entry of Title, Description, Learning Outcome, and Image. | [^76] |
| AI-TUTOR-FR-016 | BR-2: Title must be unique, 10–70 chars, and support allowed character set. | [^77] |
| AI-TUTOR-FR-017 | BR-6: “Save Draft & Exit” must save incomplete data. | [^78] |
| AI-TUTOR-FR-018 | BR-10: Deleting a milestone must show confirmation popup. | [^79] |
| AI-TUTOR-FR-019 | BR-13: Course cards must show thumbnail, name, date, mandatory/optional tag. | [^80] |
| AI-TUTOR-FR-020 | BR-17: Pre-assessment must be configured once and appear before Milestone 1. | [^81] |
| AI-TUTOR-FR-021 | BR-18: Every milestone must have exactly one assessment. | [^82] |
| AI-TUTOR-FR-022 | BR-21: Lock/unlock rules must be displayed clearly. | [^83] |
| AI-TUTOR-FR-023 | BR-27: Save Draft must store access settings. | [^84] |
| AI-TUTOR-FR-024 | BR-30: Locked milestones must show lock icon and message: | [^85] |
| AI-TUTOR-FR-025 | BR-31: Mandatory course items must show “Mandatory” tag. | [^86] |
| AI-TUTOR-FR-026 | BR-47: Achievement and certificate must support download and social sharing. | [^87] |
| AI-TUTOR-FR-027 | Enable organizations to create organized and step-by-step learning journeys using milestones, mandatory/optional content, and assessments. | [^88] |
| AI-TUTOR-FR-028 | Use lock and unlock rules so learners follow the defined sequence and complete all mandatory requirements. | [^89] |
| AI-TUTOR-FR-029 | Provide fields to create the Learning Path: Title (mandatory, 10–70 chars, supports allowed characters; duplicate title check with message “A path with this name already exists.”), Description (mandatory, multi-line, visible counter, max 1000 chars), Learning Outcome (rich text editor, mandatory, max 1000 chars, formatting: bold/italic/underline/bullets/numbering/font size), and Image Upload (mandatory, JPG/JPEG/PNG, max 2MB, preview, replace/remove, validations for missing/wrong format/oversize). | [^90] |
| AI-TUTOR-FR-030 | Next → Learning Structure validates mandatory metadata (title, description, outcome, image) before moving to Step 2. | [^91] |
| AI-TUTOR-FR-031 | Changes within milestone must auto-save when saved. | [^92] |
| AI-TUTOR-FR-032 | Allow selecting courses via checkbox; selected courses appear as reorderable pills with thumbnail, tag (Mandatory/Optional), remove option, and support marking courses as Mandatory or Optional. | [^93] |
| AI-TUTOR-FR-033 | Support Pre-assessment (not linked to milestones; mandatory by default; must be completed before Milestone 1) and Milestone assessments (each milestone has assessment settings). | [^94] |
| AI-TUTOR-FR-034 | Provide clear visual cues: lock icons, “Locked” labels, stepper with filled/blank circles, mandatory tags, and messages when locked content is accessed: “This content is locked. | [^95] |
| AI-TUTOR-FR-035 | Learning Path list must show columns (Path Name, Total Content, Content Type, Created By, Created On, Actions) with pagination (10/20/30/50), sorting, Live/Draft tabs, and search (min 2 chars, partial match). | [^96] |
| AI-TUTOR-FR-036 | Actions menu (3-dot) must support Edit (with restricted editable metadata for live paths) and Delete (confirmation modal). | [^97] |
| AI-TUTOR-FR-037 | Assignment of mandatory and optional courses within each level | [^98] |
| AI-TUTOR-FR-038 | Each level contains a mandatory assessment that learners must pass, along with completing required courses, to progress. | [^99] |
| AI-TUTOR-FR-039 | Each level requires a mandatory assessment; progression is not possible without passing it | [^100] |
| AI-TUTOR-FR-040 | Optional courses do not affect level clearance unless explicitly defined as mandatory | [^101] |
| AI-TUTOR-FR-041 | Should have SPV Publisher role | [^102] |
| AI-TUTOR-FR-042 | Mandatory and must be unique. | [^103] |
| AI-TUTOR-FR-043 | Length must be between 10 and 70 characters. | [^104] |
| AI-TUTOR-FR-044 | Allows content creators to design and manage milestone-based learning structures by adding, organizing, and configuring milestones, courses, and assessments—ensuring learners progress through mandatory content, complete assessments, and unlock achievements and certificates in a controlled, structured pathway. | [^105] |
| AI-TUTOR-FR-045 | Each milestone allows selection and management of mandatory and optional courses using search, filters, pagination, and sorting. | [^106] |
| AI-TUTOR-FR-046 | A mandatory pre-assessment is configured at the top and must be completed before Milestone 1. | [^107] |
| AI-TUTOR-FR-047 | Each milestone contains its own assessment, which must be completed to unlock the next milestone. | [^108] |
| AI-TUTOR-FR-048 | Validation messages guide the user when required configurations (mandatory courses, assessment details) are missing. | [^109] |
| AI-TUTOR-FR-049 | Should have SPV Publish leader role | [^110] |
| AI-TUTOR-FR-050 | Mandatory and optional courses are clearly labeled, and milestone numbers are shown. | [^111] |
| AI-TUTOR-FR-051 | All previewed information must be pulled from the latest saved draft of the Learning Path. | [^112] |
| AI-TUTOR-FR-052 | Milestones must be displayed in the configured sequence with correct numbering. | [^113] |
| AI-TUTOR-FR-053 | Pre-assessment must always appear before Milestone 1. | [^114] |
| AI-TUTOR-FR-054 | Exactly one assessment must appear after each milestone. | [^115] |
| AI-TUTOR-FR-055 | Assessments remain locked until all mandatory courses in the corresponding milestone are completed. | [^116] |
| AI-TUTOR-FR-056 | Mandatory and Optional course labels must be displayed accurately. | [^117] |
| AI-TUTOR-FR-057 | Lock icons must reflect the configured eligibility and completion logic. | [^118] |
| AI-TUTOR-FR-058 | Estimated duration, content counts (modules, videos, PDFs), and assessment indicators must be auto-calculated from selected content. | [^119] |
| AI-TUTOR-FR-059 | Access Control must follow the same behavior, options, and logic as the existing iGOT platform access settings. | [^120] |
| AI-TUTOR-FR-060 | Users outside the eligibility criteria must see an appropriate restriction message. | [^121] |
| AI-TUTOR-FR-061 | Changes to access settings must be saved before the learning path can be published. | [^122] |
| AI-TUTOR-FR-062 | Learning Paths must be categorized strictly under Live or Draft tabs based on their status. | [^123] |
| AI-TUTOR-FR-063 | Total Content must be auto-calculated as the sum of: | [^124] |
| AI-TUTOR-FR-064 | If no match is found, an appropriate empty state must be shown. | [^125] |
| AI-TUTOR-FR-065 | User-selected page size (10, 20, 30, 50) must persist during navigation within the session. | [^126] |
| AI-TUTOR-FR-066 | Pagination must accurately reflect the total count (e.g., “1–10 of 86”). | [^127] |
| AI-TUTOR-FR-067 | Delete action must always require explicit confirmation via popup. | [^128] |
| AI-TUTOR-FR-068 | If the Learning Path has enrolled learners, the confirmation popup must be shown (mandatory). | [^129] |
| AI-TUTOR-FR-069 | After successful deletion, the list must refresh automatically. | [^130] |
| AI-TUTOR-FR-070 | The user must remain on the Learning Path List page. | [^131] |
| AI-TUTOR-FR-071 | Filter selection must update results dynamically without page refresh. | [^132] |
| AI-TUTOR-FR-072 | Skeleton loading must appear while pathways are being fetched. | [^133] |
| AI-TUTOR-FR-073 | Empty state must be shown if no pathways match the selected filters. | [^134] |
| AI-TUTOR-FR-074 | Pathway data (title, image, milestones, description) must remain consistent across Landing Page, Explore Page, and Detail Page views. | [^135] |
| AI-TUTOR-FR-075 | Helps learners clearly understand pathway progression, mandatory requirements, and unlocking rules by visually indicating locked/unlocked milestones, assessments, and completion status—so they know exactly what to complete next to progress through the learning pathway. | [^136] |
| AI-TUTOR-FR-076 | Assessments remain locked until all mandatory items in the milestone are completed. | [^137] |
| AI-TUTOR-FR-077 | All milestones must be locked when a learner first views the pathway. | [^138] |
| AI-TUTOR-FR-078 | All mandatory courses in the previous milestone are completed, and | [^139] |
| AI-TUTOR-FR-079 | Unlocking of milestones and assessments must happen automatically without manual refresh. | [^140] |
| AI-TUTOR-FR-080 | Incomplete mandatory items block both assessment access and next-milestone unlock. | [^141] |
| AI-TUTOR-FR-081 | After exhausting attempts, a 7-day cool-off period must be enforced before retry. | [^142] |
| AI-TUTOR-FR-082 | Locked milestones and assessments must show a lock icon and “Locked” label. | [^143] |
| AI-TUTOR-FR-083 | Completed milestones must show a filled (orange) circle and completed status. | [^144] |
| AI-TUTOR-FR-084 | Current and incomplete milestones must show an empty circle in the stepper. | [^145] |
| AI-TUTOR-FR-085 | Clicking a locked milestone, course, or assessment must show: | [^146] |
| AI-TUTOR-FR-086 | Progress indicators at item, milestone, and pathway level must always remain in sync with actual completion data. | [^147] |
| AI-TUTOR-FR-087 | When a learner completes all mandatory courses and the assessment of a milestone, a congratulatory achievement pop-up is displayed. | [^148] |
| AI-TUTOR-FR-088 | All mandatory courses in the milestone are completed, and | [^149] |
| AI-TUTOR-FR-089 | The congratulatory pop-up must appear immediately after milestone completion. | [^150] |
| AI-TUTOR-FR-090 | Each certificate must have a unique certificate number. | [^151] |
| AI-TUTOR-FR-091 | QR code must map to a verifiable certificate record in the system. | [^152] |
| AI-TUTOR-FR-092 | Karma points value (X) must be configurable by the system/admin. | [^153] |
| AI-TUTOR-FR-093 | Certificate and achievement data must remain immutable after issuance (no edits allowed). | [^154] |
| AI-TUTOR-FR-094 | If certificate generation fails, the system must retry and notify the learner with a non-blocking message. | [^155] |
| AI-TUTOR-FR-095 | The user interface shall be implemented using software packages like Java applet, MS Frontpage, Enterprise Java beans, etc on the following languages | [^156] |
| AI-TUTOR-FR-096 | The system shall use the HTTPS protocol(s) and TCP/IP protocol suite for communication over the intranet. | [^157] |
| AI-TUTOR-FR-097 | The user must have an SSL certificate licensing registered web browser. | [^158] |
| AI-TUTOR-FR-098 | The system shall have operations to protect the database from being corrupted or accidentally altered during a system failure. | [^159] |
| AI-TUTOR-FR-099 | Upon the introduction of the Designation based recommendation, the system portability remains constant, The application and introduced feature are Windows/Linux-based and should be compatible with other systems. | [^160] |
| AI-TUTOR-FR-100 | The end-user part is fully portable and any system using any web browser should be able to use the features of the application. | [^161] |
| AI-TUTOR-FR-101 | This chatbot should be capable of understanding user queries and retrieving relevant content from a global database to enhance the learning experience. | [^162] |
| AI-TUTOR-FR-102 | Proposed Enhancement: Users should be able to search across the entire course content using the AI tutor, enabling more comprehensive and contextual search results. | [^163] |
| AI-TUTOR-FR-103 | The chatbot should provide accurate and helpful responses to improve user engagement and learning outcomes. | [^164] |
| AI-TUTOR-FR-104 | Users should be able to provide feedback on search results using thumbs up and down, with the option to add comments in AI global search and AI tutor. | [^165] |
| AI-TUTOR-FR-105 | Size of PDF and Video thumbnails should be small | [^166] |
| AI-TUTOR-FR-106 | Users should be able to select "Storytelling" as their preferred learning style and initiate a conversation with the AI tutor to address course-specific queries in that mode. | [^167] |
| AI-TUTOR-FR-107 | When a user’s query yields no relevant results within the iGOT content universe, the system should automatically query internet sources using the content retrieval API provid.ed by the HYPR4 team. | [^168] |
| AI-TUTOR-FR-108 | Need to add minimize functionality for the Global Search Chatbot. | [^169] |
| AI-TUTOR-FR-109 | Retry option should be based on API status : Please talk to SAI for the error code(Could be 502) | [^9] |
| AI-TUTOR-FR-110 | Disable all the AI features like - AI Tutor, AI Sarthi etc | [^170] |
| AI-TUTOR-FR-111 | The “Show All” button should be removed when there is no Learning Pathways available. | [^171] |
| AI-TUTOR-FR-112 | Access to AI Tutor and Chatbot Search will be configurable based on designation and organization, allowing the feature to be enabled or disabled as required. | [^7] |
| AI-TUTOR-FR-113 | FAQ chatbot will be merged with iGOT AI, where Issues and information tabs will be there in it as it is. | [^172] |
| AI-TUTOR-FR-114 | User-Centric Approach: Offering interactive learning support and real-time assistance creates a personalized experience. | [^173] |
| AI-TUTOR-FR-115 | Collaboration with External Partner: The project will be delivered in collaboration with Google, which will be responsible for backend development and support. | [^174] |
| AI-TUTOR-FR-116 | The project will be developed in collaboration with “Google” responsible for backend development and support. | [^175] |
| AI-TUTOR-FR-117 | Users will have internet access to interact with the chatbot. | [^176] |
| AI-TUTOR-FR-118 | The user will be registered on the iGOT platform. | [^177] |
| AI-TUTOR-FR-119 | Content will be available in a structured format for indexing and retrieval. | [^178] |
| AI-TUTOR-FR-120 | Integration with external APIs (HYPR4, Google services) will be seamless. | [^179] |
| AI-TUTOR-FR-121 | No PIA of users will be shared with HYPR4 and Google services. | [^6] |
| AI-TUTOR-FR-122 | RC (Restricted content) will be available based on authentication. | [^11] |
| AI-TUTOR-FR-123 | UI development/integration of a RAG-based agentic chatbot that leverages NLP to enable precise and targeted content discovery across the platform. | [^180] |
| AI-TUTOR-FR-124 | The chatbot will assist users in finding relevant learning materials, including textual content and video clips, ensuring an intuitive and efficient search experience. | [^181] |
| AI-TUTOR-FR-125 | This AI-powered course tutor will allow users to ask course-specific questions, receive clarifications, and access content summaries, enhancing their learning experience. | [^182] |
| AI-TUTOR-FR-126 | The chatbot will provide real-time support and assist users in discovering relevant learning materials, including textual content and segmented video clips, ensuring an intuitive and efficient search and learning process. | [^183] |
| AI-TUTOR-FR-127 | Learning styles will be Socratic and Storytelling. | [^184] |
| AI-TUTOR-FR-128 | Enables users to search, summarize, and reference key topics. | [^185] |
| AI-TUTOR-FR-129 | Supports speaker identification and time-synced captions for clarity. | [^186] |
| AI-TUTOR-FR-130 | Enables learners from different geographical regions to access content in their preferred language. | [^187] |
| AI-TUTOR-FR-131 | Users can ask course-specific queries and get real-time clarifications. | [^188] |
| AI-TUTOR-FR-132 | Enables text-based content access for learners with low internet bandwidth. | [^189] |
| AI-TUTOR-FR-133 | Allows customization of subtitle fonts, sizes, and colors for better readability. | [^190] |
| AI-TUTOR-FR-134 | The existing FAQ chatbot icon will be merged with iGOT AI | [^191] |
| AI-TUTOR-FR-135 | Issues and Information queries tabs will be merged in the iGOT AI chatbot as separate chat windows as per UI | [^192] |
| AI-TUTOR-FR-136 | Develop a RAG-based agentic chatbot that leverages NLP to enable precise and targeted content discovery across the platform. | [^193] |
| AI-TUTOR-FR-137 | The user can see and access the iGOTSarthi chatbot. | [^194] |
| AI-TUTOR-FR-138 | The user can enter a query to search or learn. | [^195] |
| AI-TUTOR-FR-139 | Users can search for content based on titles, summaries, descriptions, meta tags, competencies, departments, and designations (where applicable). | [^196] |
| AI-TUTOR-FR-140 | Response/results will be fetched from 3rd Party API shared by “Google Team” | [^197] |
| AI-TUTOR-FR-141 | If the user clicks on any link of Content then the user will be redirected to a specific area and duration of the video/content (All type of content) by an automated enrollment process. | [^198] |
| AI-TUTOR-FR-142 | Existing FAQ BOT will be integrated with AI-Driven “iGOT Sarthi” as per design. | [^199] |
| AI-TUTOR-FR-143 | The user can access the GyanSarthi/AI Tutor chatbot from the Course TOC & Resources/player page. | [^200] |
| AI-TUTOR-FR-144 | The chatbot is designed for interactive learning support through conversation. | [^201] |
| AI-TUTOR-FR-145 | Once enrolled, the user can start the conversation seamlessly. | [^202] |
| AI-TUTOR-FR-146 | The user can enter queries to search for content or request clarifications. | [^203] |
| AI-TUTOR-FR-147 | Users can search for information based on: | [^204] |
| AI-TUTOR-FR-148 | Users can select the learning style as per choice to start a conversation or learn things. | [^205] |
| AI-TUTOR-FR-149 | Learning style categories will be shared by the Google team. | [^206] |
| AI-TUTOR-FR-150 | Users can select any learning style and start conversations | [^207] |
| AI-TUTOR-FR-151 | If the user does not select a learning style, there will not be any applied learning style. | [^208] |
| AI-TUTOR-FR-152 | If the user clicks on any link of Content then the user will be redirected to a specific area and duration of the video/content (All type of content). | [^209] |
| AI-TUTOR-FR-153 | If the user selects the Learning style categories then the results/responses will be based on the selected category. | [^210] |
| AI-TUTOR-FR-154 | Transcription will be placed as the first section of the player page as per UI. | [^211] |
| AI-TUTOR-FR-155 | Once enrolled, the user can access both subtitling and transcription seamlessly. | [^212] |
| AI-TUTOR-FR-156 | If already enrolled, the user can immediately view transcription and subtitles. | [^213] |
| AI-TUTOR-FR-157 | Users can click on any word within the transcription. | [^214] |
| AI-TUTOR-FR-158 | Users can revisit and replay segmented video clips for quick learning. | [^215] |
| AI-TUTOR-FR-159 | Users can input queries for content search using titles, summaries, descriptions, and meta tags. | [^216] |
| AI-TUTOR-FR-160 | FAQ chatbot to be integrated with iGOT AI chatbot section on learner portal | [^217] |
| AI-TUTOR-FR-161 | BR-8: Milestones can be renamed (≤70 chars). | [^218] |
| AI-TUTOR-FR-162 | BR-9: Milestones can be reordered using drag-and-drop. | [^219] |
| AI-TUTOR-FR-163 | BR-12: Admin can search, filter, and select courses. | [^220] |
| AI-TUTOR-FR-164 | BR-14: Prevent duplicate course selection in a milestone. | [^221] |
| AI-TUTOR-FR-165 | BR-16: Selected courses appear as pills with reorder & remove options. | [^222] |
| AI-TUTOR-FR-166 | BR-19: Assessment contains title, score, duration, type, attempts, instructions. | [^223] |
| AI-TUTOR-FR-167 | BR-26: Configure learner access per existing platform rules. | [^224] |
| AI-TUTOR-FR-168 | BR-28: Publish makes the pathway visible to selected learners. | [^225] |
| AI-TUTOR-FR-169 | BR-29: Learner sees Pre-assessment → Milestone 1 → Milestone 2 → … | [^226] |
| AI-TUTOR-FR-170 | BR-33: Completing a milestone triggers an achievement pop-up. | [^227] |
| AI-TUTOR-FR-171 | BR-34: Completing last milestone triggers final certificate generation. | [^228] |
| AI-TUTOR-FR-172 | BR-41: Show filters: Category, Rating, Languages, Competency Area. | [^229] |
| AI-TUTOR-FR-173 | BR-43: Path cards display banner, title, milestone count, short description. | [^230] |
| AI-TUTOR-FR-174 | BR-46: Last milestone completion → final certificate issuance. | [^231] |
| AI-TUTOR-FR-175 | Allow creators to link courses with competencies and automatically update competency summaries. | [^232] |
| AI-TUTOR-FR-176 | Support learners in earning achievements, milestone badges, final certificates, and sharing them on social platforms. | [^233] |
| AI-TUTOR-FR-177 | Network stability supports auto-save and draft-save operations through backend APIs. | [^234] |
| AI-TUTOR-FR-178 | Support Save Draft & Exit that stores partial data as draft and redirects to listing with success message. | [^235] |
| AI-TUTOR-FR-179 | Provide a searchable, filterable, paginated course picker showing course cards (thumbnail, title, publish date). | [^236] |
| AI-TUTOR-FR-180 | Prevent duplicate additions with message: “This course is already added to Milestone 'X'.” Provide sorting and Clear All option. | [^237] |
| AI-TUTOR-FR-181 | Show a collapsible competency summary (Behavioural, Functional, Domain) updating based on selected courses. | [^238] |
| AI-TUTOR-FR-182 | Config fields: title (max 70), type (Basic/Advanced), attempts (1–10), passing score (1–100), duration (non-zero minutes/hours), instructions (max 1000 chars), and Add Questions. | [^239] |
| AI-TUTOR-FR-183 | Completion of milestone assessments unlocks the next milestone; completion of last milestone assessment triggers final certificate. | [^240] |
| AI-TUTOR-FR-184 | Enforce attempts (5) and a 7-day cool-off where applicable. | [^241] |
| AI-TUTOR-FR-185 | Complete previous milestone to view the module.” Show assessment card details (e.g., number of questions). | [^242] |
| AI-TUTOR-FR-186 | On milestone completion show achievement pop-up (downloadable, shareable, QR-verifiable). | [^243] |
| AI-TUTOR-FR-187 | On final completion generate certificate (learner name, path name, date, logos, unique ID, QR), save under My Learning, and allow social sharing (LinkedIn, Facebook, Twitter, WhatsApp, Email). | [^244] |
| AI-TUTOR-FR-188 | The system relies on internal completion and assessment data and does not support external learning validation | [^245] |
| AI-TUTOR-FR-189 | Enables SPV Publishers to quickly create, validate, and save a structured learning path by defining core details (title, description, outcomes, image) before progressing to build the learning structure and control access. | [^246] |
| AI-TUTOR-FR-190 | Will navigate to create learning pathway on click of create new learning pathway | [^247] |
| AI-TUTOR-FR-191 | Save Draft & Exit allows saving incomplete data. | [^248] |
| AI-TUTOR-FR-192 | System supports drag-and-drop interactions for milestones and courses. | [^249] |
| AI-TUTOR-FR-193 | The user can add, rename, reorder, expand/collapse, and delete milestones within the Learning Structure. | [^250] |
| AI-TUTOR-FR-194 | “Start my journey” will not be shown for SPV Publisher in preview mode. | [^251] |
| AI-TUTOR-FR-195 | Allows the SPV Publisher to define visibility, enrollment, and access rules for a learning path controlling which users or groups can view, enroll in, and launch the pathway, in alignment with existing iGOT access-setting behavior. | [^252] |
| AI-TUTOR-FR-196 | The publisher can configure who can: | [^253] |
| AI-TUTOR-FR-197 | Access can be defined based on applicable criteria such as user role, organization, group, or other supported eligibility rules. | [^254] |
| AI-TUTOR-FR-198 | Allows the SPV Publisher to view, search, filter, and manage all Learning Paths (Live and Draft) from a single list—enabling quick access for editing and safe deletion through a structured, paginated table with confirmation safeguards. | [^255] |
| AI-TUTOR-FR-199 | The SPV Publisher can view all Learning Paths in a tabular list with Live and Draft tabs. | [^256] |
| AI-TUTOR-FR-200 | Publishers can sort columns, search learning paths by name, and navigate using pagination controls. | [^257] |
| AI-TUTOR-FR-201 | Supports partial, case-insensitive match on Learning Path Name. | [^258] |
| AI-TUTOR-FR-202 | Enables learners to discover, browse, and explore available learning pathways from the landing page and a full catalog, helping them select and start a learning journey easily. | [^259] |
| AI-TUTOR-FR-203 | Learners can apply multiple filters, see instant results with skeleton loading, and clear filters using Clear All. | [^260] |
| AI-TUTOR-FR-204 | Pathway cards on the Explore Page allow easy navigation to detailed pathway views. | [^261] |
| AI-TUTOR-FR-205 | Multiple filters across categories can be applied simultaneously. | [^262] |
| AI-TUTOR-FR-206 | Milestone achievements can be downloaded, shared on social platforms, and verified via QR code. | [^263] |
| AI-TUTOR-FR-207 | Learners can download and share achievements and certificates via LinkedIn, Facebook, Twitter, WhatsApp, Email. | [^264] |
| AI-TUTOR-FR-208 | Nginx will be used as a web server. | [^265] |
| AI-TUTOR-FR-209 | The actual program that will perform the operations is written in Java/J2EE 1.8 | [^266] |
| AI-TUTOR-FR-210 | JavaScript is a light weight, object oriented, cross platform scripting language, will mainly be used within the webpages | [^267] |
| AI-TUTOR-FR-211 | Dart is a general-purpose programming language that can be used for a wide range of applications, including web development, server-side programming, and mobile app development. | [^268] |
| AI-TUTOR-FR-212 | Server-side: An Apache web server will accept all requests from the client and forward it accordingly. | [^269] |
| AI-TUTOR-FR-213 | A database will be hosted centrally using PostgreS and Teradata. | [^270] |
| AI-TUTOR-FR-214 | Client-side: A Windows/Linux OS which is capable of running a modern web browser that supports JavaScript and HTML5 will be used | [^271] |
| AI-TUTOR-FR-215 | If the user is not enrolled, they must enroll before accessing the full content. | [^272] |
| AI-TUTOR-FR-216 | Mandatory/optional tagging via slide toggle. | [^273] |
| AI-TUTOR-FR-217 | This matches the BRD's "must be configured before publish." | [^274] |
| AI-TUTOR-FR-218 | Discovery is no longer assessed as "missing" — it's "mechanism present, content-inclusion unconfirmed" — a meaningfully different, lower-severity finding that should be validated against the live remote config before being treated as a defect. | [^275] |
| AI-TUTOR-FR-219 | alt all mandatory courses in milestone done | [^276] |
| AI-TUTOR-FR-220 | │ │ └── lp-milestone (per-milestone: course search/pick, mandatory toggle, | [^277] |
| AI-TUTOR-FR-221 | Initial lock state computed: milestone 0 locked unless preliminary assessment already complete; all subsequent milestones locked. ### d + e) Learner Completes Mandatory Course → Assessment Unlocks → Next Milestone Unlocks | [^278] |
| AI-TUTOR-FR-222 | A0["true if milestone.status == 0\n(mandatory courses still incomplete)"] | [^279] |
| AI-TUTOR-NFR-001 | The list must display only Learning Paths created or accessible to the logged-in SPV Publisher. | [^280] |
| AI-TUTOR-NFR-002 | If the learner dismisses it, the achievement must still be accessible later from the profile. | [^281] |
| AI-TUTOR-NFR-003 | The user interface of Karmayogi Bharat shall provide a very intuitive and simple interface to the user so that the user can easily navigate through pages. | [^282] |
| AI-TUTOR-NFR-004 | Response Time: Average response time shall be less than 3-5 seconds (Note: No SLA is defined in the RFP. | [^283] |
| AI-TUTOR-NFR-005 | However as per industry standard every page’s average response time should be between of 3 to 5 seconds) | [^284] |
| AI-TUTOR-NFR-006 | Restricted areas of the application shall be accessible through pre-defined user access rights. | [^285] |
| AI-TUTOR-NFR-007 | Database security should provide different layers of database users with overall control of the database security administrator, only authorized database administration users with assigned privileges shall be allowed to access the database. | [^286] |
| AI-TUTOR-NFR-008 | A separate audit trail should be maintained for any direct modification, deletion, and addition in Postgres and Teradata database in database structure or records. | [^287] |
| AI-TUTOR-NFR-009 | Users, even the database administrator should not be allowed to tamper with the audit log. | [^288] |
| AI-TUTOR-NFR-010 | Network traffic shall be encrypted using SSL & secured connectivity between the ITD office and the data center where the application will be hosted. | [^289] |
| AI-TUTOR-NFR-011 | Application infrastructure shall be hosted in a DMZ & firewall and IPS shall be installed to detect malicious activities. | [^290] |
| AI-TUTOR-NFR-012 | The portal should also be tested against the OWASP 2017 top 10 list of security vulnerabilities. | [^291] |
| AI-TUTOR-NFR-013 | It is envisaged that KB shall have a high degree of maintainability. | [^292] |
| AI-TUTOR-NFR-014 | RTO shall be 8 hours for business-critical systems and 48 hours for other systems | [^293] |
| AI-TUTOR-NFR-015 | This tool should accurately transcribe spoken content and generate subtitles to improve accessibility and user comprehension. | [^294] |
| AI-TUTOR-NFR-016 | Scalability and Accessibility: The chatbot’s AI capabilities allow it to scale with the platform's growing user base and usability while ensuring accessibility for diverse learners. | [^295] |
| AI-TUTOR-NFR-017 | Enable powerful visibility into pathway progress via Looker dashboards for monitoring performance and audit history. | [^296] |
| AI-TUTOR-NFR-018 | Capacity: The system will be able to accommodate 25000 concurrent users in Production env. | [^297] |
| AI-TUTOR-NFR-019 | The application will store data that are critical concerning security. | [^298] |
| AI-TUTOR-NFR-020 | Adequate safety measures are to be incorporated during the development stage to prevent vulnerabilities and build a secure code for these services. | [^299] |
| AI-TUTOR-NFR-021 | It will be able to accommodate 25000 concurrent users in the Production environment. | [^300] |

## Open questions

- How does AI Tutor handle user access control for restricted content beyond the initial permission checks?
- How does the chatbot handle retry options for API failures?
- Why does the chatbot not enforce user permission checks despite the requirement for dynamic access control?
- What is the specific error code that triggers the retry mechanism for the chatbot?
- How does the system handle user authentication and session management for AI Tutor to ensure secure access checks?
- What specific fields or attributes are used to determine user eligibility for AI Tutor beyond designation and organization?
- Why does the implementation not enforce the dynamic permission check as required, and what is the current status of this gap?
- How does the system handle user authentication and authorization for AI Tutor access?
- What specific error codes are used by the chatbot to determine when to retry API requests?
- Why is the chatbot not enforcing user permission checks despite the requirement?
- How is the user's designation and organization used to determine eligibility for AI Tutor access?
- What specific authentication mechanism is used to verify user roles and course enrollments?
- Why does the chatbot not enforce user permission checks in the current implementation?
- What is the process for administrators to enable or disable AI Tutor based on designation and organization?

---

[^1]: Requirement AI-TUTOR-CON-028: When a user queries the chatbot, it should dynamically check the user's content access permissions and return results only from content they are authorized to view.
[^2]: AI Tutor: SRS, section 'Introduction and scope'
[^3]: AI Tutor: HLD, section 'Quality requirements'
[^4]: D18#2: KB-9943 Q8 \| AI Global Search/AI tutor \| Restricted content access mechanism , Description
[^5]: K3#3: KB-iGOT/sunbird-cb-portal project/ws/viewer/src/lib/components/ai-tutor/socket.service.ts @ 8e13923701, KB-iGOT/sunbird-cb-portal project/ws/viewer/src/lib/components/ai-tutor/socket.service.ts lines 121-125
[^6]: Requirement AI-TUTOR-FR-121: No PIA of users will be shared with HYPR4 and Google services.
[^7]: Requirement AI-TUTOR-FR-112: Access to AI Tutor and Chatbot Search will be configurable based on designation and organization, allowing the feature to be enabled or disabled as required.
[^8]: AI Tutor – Evolution and Consumption Overview Summary, section 'Requirement-to-implementation gap analysis'
[^9]: Requirement AI-TUTOR-FR-109: Retry option should be based on API status : Please talk to SAI for the error code(Could be 502)
[^10]: AI Tutor: LLD, section 'Data models'
[^11]: Requirement AI-TUTOR-FR-122: RC (Restricted content) will be available based on authentication.
[^12]: Requirement AI-TUTOR-BR-001: Seamless Integration: Ensuring compatibility with the iGOT platform allows for smooth adoption without disrupting existing workflows.
[^13]: Requirement AI-TUTOR-BR-002: The purpose of the Learner Pathway feature is to enable structured, goal-oriented learning by guiding learners through a predefined sequence of learning milestones.
[^14]: Requirement AI-TUTOR-CON-001: Allow Content Creators to design customized pathways with up to five milestones, mixing mandatory and optional courses.
[^15]: Requirement AI-TUTOR-CON-002: Every milestone must contain at least one mandatory course.
[^16]: Requirement AI-TUTOR-CON-003: A pre-assessment is mandatory and appears before Milestone 1.
[^17]: Requirement AI-TUTOR-CON-004: Editing restrictions apply once a pathway is made Live—only limited metadata can be updated.
[^18]: Requirement AI-TUTOR-CON-005: Validation: Each milestone must contain at least one mandatory course.
[^19]: Requirement AI-TUTOR-CON-006: BR-3: Description and Learning Outcome must support up to 1000 chars.
[^20]: Requirement AI-TUTOR-CON-007: BR-4: Image upload must accept JPG/JPEG/PNG up to 2MB, with thumbnail preview.
[^21]: Requirement AI-TUTOR-CON-008: BR-15: At least one mandatory course is required for every milestone.
[^22]: Requirement AI-TUTOR-CON-009: BR-20: Assessment unlocks only after mandatory items are completed.
[^23]: Requirement AI-TUTOR-CON-010: BR-25: Assessment unlocks only when all mandatory courses are completed.
[^24]: Requirement AI-TUTOR-CON-011: BR-32: Assessment unlocks only after mandatory courses are completed.
[^25]: Requirement AI-TUTOR-CON-012: If a milestone has zero mandatory courses, show warning: “Milestone must contain at least one mandatory course.” Removing a course requires confirmation.
[^26]: Requirement AI-TUTOR-CON-013: Assessment unlocks only after all mandatory courses in that milestone are completed.
[^27]: Requirement AI-TUTOR-CON-014: A milestone unlocks only after previous milestone’s mandatory courses and assessment are completed.
[^28]: Requirement AI-TUTOR-CON-015: Each pathway can have up to five levels, with each level containing a combination of mandatory and optional courses.
[^29]: Requirement AI-TUTOR-CON-016: The SPV Publisher enters required path details, receives real-time field validations and error messages, can save progress as a draft at any time, and proceeds to the next step only when all mandatory inputs are valid.
[^30]: Requirement AI-TUTOR-CON-017: Duplicate titles are not allowed.
[^31]: Requirement AI-TUTOR-CON-018: At least one learning outcome must be provided.
[^32]: Requirement AI-TUTOR-CON-019: User cannot proceed to Step 2: Learning Structure unless all mandatory fields are valid.
[^33]: Requirement AI-TUTOR-CON-020: Courses must appear under their assigned milestones only.
[^34]: Requirement AI-TUTOR-CON-021: At least one valid access/visibility configuration must be defined before publishing the learning path.
[^35]: Requirement AI-TUTOR-CON-022: All other fields must be read-only.
[^36]: Requirement AI-TUTOR-CON-023: A milestone unlocks only when all mandatory courses and the assessment of the previous milestone are completed.
[^37]: Requirement AI-TUTOR-CON-024: Mandatory courses are clearly marked with a Mandatory tag and cannot be skipped.
[^38]: Requirement AI-TUTOR-CON-025: Mandatory learning items cannot be skipped.
[^39]: Requirement AI-TUTOR-CON-026: Shared links must open a read-only, verifiable view.
[^40]: Requirement AI-TUTOR-CON-027: Learner progression must not be rolled back due to certificate-generation errors.
[^41]: Requirement AI-TUTOR-CON-029: The automated transcription and subtitling feature will be available in supported languages only.
[^42]: Requirement AI-TUTOR-CON-030: A Learning Pathway can contain up to 5 milestones.
[^43]: Requirement AI-TUTOR-CON-031: BR-7: Admin can add up to 5 milestones.
[^44]: Requirement AI-TUTOR-CON-032: BR-22: Admin cannot alter these rules; they are derived automatically.
[^45]: Requirement AI-TUTOR-CON-033: Draft saving within structure requires at least one milestone.
[^46]: Requirement AI-TUTOR-CON-034: Enforce character-limit validations (title 255, description 2000, instructions 1000) and block publish when required fields are missing.
[^47]: Requirement AI-TUTOR-CON-035: Allow adding milestones via “Add new milestone” (default name “Milestone X”, description up to 1000 chars), editing milestone name (max 70 chars) and other settings, drag-and-drop reordering with automatic renumbering, expand/collapse, and deletion with confirmation and automatic re-adjustment.
[^48]: Requirement AI-TUTOR-CON-036: Enforce that only courses with public access are visible.
[^49]: Requirement AI-TUTOR-CON-037: A maximum of five levels can be created per learner pathway
[^50]: Requirement AI-TUTOR-CON-038: The user can save the learning path as a draft or preview a read-only version before publishing.
[^51]: Requirement AI-TUTOR-CON-039: Allows the SPV Publisher to review a read-only, learner-facing view of the complete learning pathway to verify structure, sequencing, assessments, progression rules, and overall presentation before publishing.
[^52]: Requirement AI-TUTOR-CON-040: Preview mode is strictly read-only; no fields, milestones, courses, or assessments can be edited.
[^53]: Requirement AI-TUTOR-CON-041: The learning path can only be published once valid access settings are applied.
[^54]: Requirement AI-TUTOR-CON-042: Only users meeting the configured visibility criteria can see the learning path in listings or search results.
[^55]: Requirement AI-TUTOR-CON-043: Only eligible users (based on configured rules) can enroll in the learning path.
[^56]: Requirement AI-TUTOR-CON-044: Learners can start or consume the learning path only after successful enrollment and if access permissions allow.
[^57]: Requirement AI-TUTOR-CON-045: Learners can view only those learning pathways for which they meet the configured access and visibility criteria.
[^58]: Requirement AI-TUTOR-CON-046: Each assessment allows a maximum of 5 attempts.
[^59]: Requirement AI-TUTOR-CON-047: Each milestone achievement can be earned only once per learner, even if the milestone is revisited.
[^60]: Requirement AI-TUTOR-CON-048: Only completed and issued achievements/certificates can be downloaded or shared.
[^61]: Requirement AI-TUTOR-CON-049: ├── components/viewer-top-bar/ (isLearningPathway-gated mandatory-only progress label)
[^62]: Requirement AI-TUTOR-FR-001: The user must enroll manually by clicking the "Enroll" button on the TOC page.
[^63]: Requirement AI-TUTOR-FR-002: Users should be able to log in to iGOT with valid credentials before accessing any chatbot functionalities.
[^64]: Requirement AI-TUTOR-FR-003: The chatbot should provide AI-powered content discovery based on user queries using NLP.
[^65]: Requirement AI-TUTOR-FR-004: The chatbot should fetch vectorized search results with direct links to specific content.
[^66]: Requirement AI-TUTOR-FR-005: AI Tutor chatbot should provide course-specific guidance, including Socratic and storytelling learning styles.
[^67]: Requirement AI-TUTOR-FR-006: The chatbot should handle non-learning queries by providing an appropriate message.
[^68]: Requirement AI-TUTOR-FR-007: Users should be able to search within transcriptions for keywords or phrases.
[^69]: Requirement AI-TUTOR-FR-008: AI-powered subtitles should be generated in multiple languages.
[^70]: Requirement AI-TUTOR-FR-009: Users should have seamless integration with the iGOT platform to access all functionalities.
[^71]: Requirement AI-TUTOR-FR-010: Ensure progression is governed through mandatory level assessments and pre-assessment.
[^72]: Requirement AI-TUTOR-FR-011: Each milestone includes one mandatory assessment.
[^73]: Requirement AI-TUTOR-FR-012: ✔ Course selection (mandatory/optional logic, search, filters, pagination)
[^74]: Requirement AI-TUTOR-FR-013: Pre-assessment mandatory → unlocks Milestone 1
[^75]: Requirement AI-TUTOR-FR-014: Mandatory courses must be completed to access assessment
[^76]: Requirement AI-TUTOR-FR-015: BR-1: The system must allow entry of Title, Description, Learning Outcome, and Image.
[^77]: Requirement AI-TUTOR-FR-016: BR-2: Title must be unique, 10–70 chars, and support allowed character set.
[^78]: Requirement AI-TUTOR-FR-017: BR-6: “Save Draft & Exit” must save incomplete data.
[^79]: Requirement AI-TUTOR-FR-018: BR-10: Deleting a milestone must show confirmation popup.
[^80]: Requirement AI-TUTOR-FR-019: BR-13: Course cards must show thumbnail, name, date, mandatory/optional tag.
[^81]: Requirement AI-TUTOR-FR-020: BR-17: Pre-assessment must be configured once and appear before Milestone 1.
[^82]: Requirement AI-TUTOR-FR-021: BR-18: Every milestone must have exactly one assessment.
[^83]: Requirement AI-TUTOR-FR-022: BR-21: Lock/unlock rules must be displayed clearly.
[^84]: Requirement AI-TUTOR-FR-023: BR-27: Save Draft must store access settings.
[^85]: Requirement AI-TUTOR-FR-024: BR-30: Locked milestones must show lock icon and message:
[^86]: Requirement AI-TUTOR-FR-025: BR-31: Mandatory course items must show “Mandatory” tag.
[^87]: Requirement AI-TUTOR-FR-026: BR-47: Achievement and certificate must support download and social sharing.
[^88]: Requirement AI-TUTOR-FR-027: Enable organizations to create organized and step-by-step learning journeys using milestones, mandatory/optional content, and assessments.
[^89]: Requirement AI-TUTOR-FR-028: Use lock and unlock rules so learners follow the defined sequence and complete all mandatory requirements.
[^90]: Requirement AI-TUTOR-FR-029: Provide fields to create the Learning Path: Title (mandatory, 10–70 chars, supports allowed characters; duplicate title check with message “A path with this name already exists.”), Description (mandatory, multi-line, visible counter, max 1000 chars), Learning Outcome (rich text editor, mandatory, max 1000 chars, formatting: bold/italic/underline/bullets/numbering/font size), and Image Upload (mandatory, JPG/JPEG/PNG, max 2MB, preview, replace/remove, validations for missing/wrong format/oversize).
[^91]: Requirement AI-TUTOR-FR-030: Next → Learning Structure validates mandatory metadata (title, description, outcome, image) before moving to Step 2.
[^92]: Requirement AI-TUTOR-FR-031: Changes within milestone must auto-save when saved.
[^93]: Requirement AI-TUTOR-FR-032: Allow selecting courses via checkbox; selected courses appear as reorderable pills with thumbnail, tag (Mandatory/Optional), remove option, and support marking courses as Mandatory or Optional.
[^94]: Requirement AI-TUTOR-FR-033: Support Pre-assessment (not linked to milestones; mandatory by default; must be completed before Milestone 1) and Milestone assessments (each milestone has assessment settings).
[^95]: Requirement AI-TUTOR-FR-034: Provide clear visual cues: lock icons, “Locked” labels, stepper with filled/blank circles, mandatory tags, and messages when locked content is accessed: “This content is locked.
[^96]: Requirement AI-TUTOR-FR-035: Learning Path list must show columns (Path Name, Total Content, Content Type, Created By, Created On, Actions) with pagination (10/20/30/50), sorting, Live/Draft tabs, and search (min 2 chars, partial match).
[^97]: Requirement AI-TUTOR-FR-036: Actions menu (3-dot) must support Edit (with restricted editable metadata for live paths) and Delete (confirmation modal).
[^98]: Requirement AI-TUTOR-FR-037: Assignment of mandatory and optional courses within each level
[^99]: Requirement AI-TUTOR-FR-038: Each level contains a mandatory assessment that learners must pass, along with completing required courses, to progress.
[^100]: Requirement AI-TUTOR-FR-039: Each level requires a mandatory assessment; progression is not possible without passing it
[^101]: Requirement AI-TUTOR-FR-040: Optional courses do not affect level clearance unless explicitly defined as mandatory
[^102]: Requirement AI-TUTOR-FR-041: Should have SPV Publisher role
[^103]: Requirement AI-TUTOR-FR-042: Mandatory and must be unique.
[^104]: Requirement AI-TUTOR-FR-043: Length must be between 10 and 70 characters.
[^105]: Requirement AI-TUTOR-FR-044: Allows content creators to design and manage milestone-based learning structures by adding, organizing, and configuring milestones, courses, and assessments—ensuring learners progress through mandatory content, complete assessments, and unlock achievements and certificates in a controlled, structured pathway.
[^106]: Requirement AI-TUTOR-FR-045: Each milestone allows selection and management of mandatory and optional courses using search, filters, pagination, and sorting.
[^107]: Requirement AI-TUTOR-FR-046: A mandatory pre-assessment is configured at the top and must be completed before Milestone 1.
[^108]: Requirement AI-TUTOR-FR-047: Each milestone contains its own assessment, which must be completed to unlock the next milestone.
[^109]: Requirement AI-TUTOR-FR-048: Validation messages guide the user when required configurations (mandatory courses, assessment details) are missing.
[^110]: Requirement AI-TUTOR-FR-049: Should have SPV Publish leader role
[^111]: Requirement AI-TUTOR-FR-050: Mandatory and optional courses are clearly labeled, and milestone numbers are shown.
[^112]: Requirement AI-TUTOR-FR-051: All previewed information must be pulled from the latest saved draft of the Learning Path.
[^113]: Requirement AI-TUTOR-FR-052: Milestones must be displayed in the configured sequence with correct numbering.
[^114]: Requirement AI-TUTOR-FR-053: Pre-assessment must always appear before Milestone 1.
[^115]: Requirement AI-TUTOR-FR-054: Exactly one assessment must appear after each milestone.
[^116]: Requirement AI-TUTOR-FR-055: Assessments remain locked until all mandatory courses in the corresponding milestone are completed.
[^117]: Requirement AI-TUTOR-FR-056: Mandatory and Optional course labels must be displayed accurately.
[^118]: Requirement AI-TUTOR-FR-057: Lock icons must reflect the configured eligibility and completion logic.
[^119]: Requirement AI-TUTOR-FR-058: Estimated duration, content counts (modules, videos, PDFs), and assessment indicators must be auto-calculated from selected content.
[^120]: Requirement AI-TUTOR-FR-059: Access Control must follow the same behavior, options, and logic as the existing iGOT platform access settings.
[^121]: Requirement AI-TUTOR-FR-060: Users outside the eligibility criteria must see an appropriate restriction message.
[^122]: Requirement AI-TUTOR-FR-061: Changes to access settings must be saved before the learning path can be published.
[^123]: Requirement AI-TUTOR-FR-062: Learning Paths must be categorized strictly under Live or Draft tabs based on their status.
[^124]: Requirement AI-TUTOR-FR-063: Total Content must be auto-calculated as the sum of:
[^125]: Requirement AI-TUTOR-FR-064: If no match is found, an appropriate empty state must be shown.
[^126]: Requirement AI-TUTOR-FR-065: User-selected page size (10, 20, 30, 50) must persist during navigation within the session.
[^127]: Requirement AI-TUTOR-FR-066: Pagination must accurately reflect the total count (e.g., “1–10 of 86”).
[^128]: Requirement AI-TUTOR-FR-067: Delete action must always require explicit confirmation via popup.
[^129]: Requirement AI-TUTOR-FR-068: If the Learning Path has enrolled learners, the confirmation popup must be shown (mandatory).
[^130]: Requirement AI-TUTOR-FR-069: After successful deletion, the list must refresh automatically.
[^131]: Requirement AI-TUTOR-FR-070: The user must remain on the Learning Path List page.
[^132]: Requirement AI-TUTOR-FR-071: Filter selection must update results dynamically without page refresh.
[^133]: Requirement AI-TUTOR-FR-072: Skeleton loading must appear while pathways are being fetched.
[^134]: Requirement AI-TUTOR-FR-073: Empty state must be shown if no pathways match the selected filters.
[^135]: Requirement AI-TUTOR-FR-074: Pathway data (title, image, milestones, description) must remain consistent across Landing Page, Explore Page, and Detail Page views.
[^136]: Requirement AI-TUTOR-FR-075: Helps learners clearly understand pathway progression, mandatory requirements, and unlocking rules by visually indicating locked/unlocked milestones, assessments, and completion status—so they know exactly what to complete next to progress through the learning pathway.
[^137]: Requirement AI-TUTOR-FR-076: Assessments remain locked until all mandatory items in the milestone are completed.
[^138]: Requirement AI-TUTOR-FR-077: All milestones must be locked when a learner first views the pathway.
[^139]: Requirement AI-TUTOR-FR-078: All mandatory courses in the previous milestone are completed, and
[^140]: Requirement AI-TUTOR-FR-079: Unlocking of milestones and assessments must happen automatically without manual refresh.
[^141]: Requirement AI-TUTOR-FR-080: Incomplete mandatory items block both assessment access and next-milestone unlock.
[^142]: Requirement AI-TUTOR-FR-081: After exhausting attempts, a 7-day cool-off period must be enforced before retry.
[^143]: Requirement AI-TUTOR-FR-082: Locked milestones and assessments must show a lock icon and “Locked” label.
[^144]: Requirement AI-TUTOR-FR-083: Completed milestones must show a filled (orange) circle and completed status.
[^145]: Requirement AI-TUTOR-FR-084: Current and incomplete milestones must show an empty circle in the stepper.
[^146]: Requirement AI-TUTOR-FR-085: Clicking a locked milestone, course, or assessment must show:
[^147]: Requirement AI-TUTOR-FR-086: Progress indicators at item, milestone, and pathway level must always remain in sync with actual completion data.
[^148]: Requirement AI-TUTOR-FR-087: When a learner completes all mandatory courses and the assessment of a milestone, a congratulatory achievement pop-up is displayed.
[^149]: Requirement AI-TUTOR-FR-088: All mandatory courses in the milestone are completed, and
[^150]: Requirement AI-TUTOR-FR-089: The congratulatory pop-up must appear immediately after milestone completion.
[^151]: Requirement AI-TUTOR-FR-090: Each certificate must have a unique certificate number.
[^152]: Requirement AI-TUTOR-FR-091: QR code must map to a verifiable certificate record in the system.
[^153]: Requirement AI-TUTOR-FR-092: Karma points value (X) must be configurable by the system/admin.
[^154]: Requirement AI-TUTOR-FR-093: Certificate and achievement data must remain immutable after issuance (no edits allowed).
[^155]: Requirement AI-TUTOR-FR-094: If certificate generation fails, the system must retry and notify the learner with a non-blocking message.
[^156]: Requirement AI-TUTOR-FR-095: The user interface shall be implemented using software packages like Java applet, MS Frontpage, Enterprise Java beans, etc on the following languages
[^157]: Requirement AI-TUTOR-FR-096: The system shall use the HTTPS protocol(s) and TCP/IP protocol suite for communication over the intranet.
[^158]: Requirement AI-TUTOR-FR-097: The user must have an SSL certificate licensing registered web browser.
[^159]: Requirement AI-TUTOR-FR-098: The system shall have operations to protect the database from being corrupted or accidentally altered during a system failure.
[^160]: Requirement AI-TUTOR-FR-099: Upon the introduction of the Designation based recommendation, the system portability remains constant, The application and introduced feature are Windows/Linux-based and should be compatible with other systems.
[^161]: Requirement AI-TUTOR-FR-100: The end-user part is fully portable and any system using any web browser should be able to use the features of the application.
[^162]: Requirement AI-TUTOR-FR-101: This chatbot should be capable of understanding user queries and retrieving relevant content from a global database to enhance the learning experience.
[^163]: Requirement AI-TUTOR-FR-102: Proposed Enhancement: Users should be able to search across the entire course content using the AI tutor, enabling more comprehensive and contextual search results.
[^164]: Requirement AI-TUTOR-FR-103: The chatbot should provide accurate and helpful responses to improve user engagement and learning outcomes.
[^165]: Requirement AI-TUTOR-FR-104: Users should be able to provide feedback on search results using thumbs up and down, with the option to add comments in AI global search and AI tutor.
[^166]: Requirement AI-TUTOR-FR-105: Size of PDF and Video thumbnails should be small
[^167]: Requirement AI-TUTOR-FR-106: Users should be able to select "Storytelling" as their preferred learning style and initiate a conversation with the AI tutor to address course-specific queries in that mode.
[^168]: Requirement AI-TUTOR-FR-107: When a user’s query yields no relevant results within the iGOT content universe, the system should automatically query internet sources using the content retrieval API provid.ed by the HYPR4 team.
[^169]: Requirement AI-TUTOR-FR-108: Need to add minimize functionality for the Global Search Chatbot.
[^170]: Requirement AI-TUTOR-FR-110: Disable all the AI features like - AI Tutor, AI Sarthi etc
[^171]: Requirement AI-TUTOR-FR-111: The “Show All” button should be removed when there is no Learning Pathways available.
[^172]: Requirement AI-TUTOR-FR-113: FAQ chatbot will be merged with iGOT AI, where Issues and information tabs will be there in it as it is.
[^173]: Requirement AI-TUTOR-FR-114: User-Centric Approach: Offering interactive learning support and real-time assistance creates a personalized experience.
[^174]: Requirement AI-TUTOR-FR-115: Collaboration with External Partner: The project will be delivered in collaboration with Google, which will be responsible for backend development and support.
[^175]: Requirement AI-TUTOR-FR-116: The project will be developed in collaboration with “Google” responsible for backend development and support.
[^176]: Requirement AI-TUTOR-FR-117: Users will have internet access to interact with the chatbot.
[^177]: Requirement AI-TUTOR-FR-118: The user will be registered on the iGOT platform.
[^178]: Requirement AI-TUTOR-FR-119: Content will be available in a structured format for indexing and retrieval.
[^179]: Requirement AI-TUTOR-FR-120: Integration with external APIs (HYPR4, Google services) will be seamless.
[^180]: Requirement AI-TUTOR-FR-123: UI development/integration of a RAG-based agentic chatbot that leverages NLP to enable precise and targeted content discovery across the platform.
[^181]: Requirement AI-TUTOR-FR-124: The chatbot will assist users in finding relevant learning materials, including textual content and video clips, ensuring an intuitive and efficient search experience.
[^182]: Requirement AI-TUTOR-FR-125: This AI-powered course tutor will allow users to ask course-specific questions, receive clarifications, and access content summaries, enhancing their learning experience.
[^183]: Requirement AI-TUTOR-FR-126: The chatbot will provide real-time support and assist users in discovering relevant learning materials, including textual content and segmented video clips, ensuring an intuitive and efficient search and learning process.
[^184]: Requirement AI-TUTOR-FR-127: Learning styles will be Socratic and Storytelling.
[^185]: Requirement AI-TUTOR-FR-128: Enables users to search, summarize, and reference key topics.
[^186]: Requirement AI-TUTOR-FR-129: Supports speaker identification and time-synced captions for clarity.
[^187]: Requirement AI-TUTOR-FR-130: Enables learners from different geographical regions to access content in their preferred language.
[^188]: Requirement AI-TUTOR-FR-131: Users can ask course-specific queries and get real-time clarifications.
[^189]: Requirement AI-TUTOR-FR-132: Enables text-based content access for learners with low internet bandwidth.
[^190]: Requirement AI-TUTOR-FR-133: Allows customization of subtitle fonts, sizes, and colors for better readability.
[^191]: Requirement AI-TUTOR-FR-134: The existing FAQ chatbot icon will be merged with iGOT AI
[^192]: Requirement AI-TUTOR-FR-135: Issues and Information queries tabs will be merged in the iGOT AI chatbot as separate chat windows as per UI
[^193]: Requirement AI-TUTOR-FR-136: Develop a RAG-based agentic chatbot that leverages NLP to enable precise and targeted content discovery across the platform.
[^194]: Requirement AI-TUTOR-FR-137: The user can see and access the iGOTSarthi chatbot.
[^195]: Requirement AI-TUTOR-FR-138: The user can enter a query to search or learn.
[^196]: Requirement AI-TUTOR-FR-139: Users can search for content based on titles, summaries, descriptions, meta tags, competencies, departments, and designations (where applicable).
[^197]: Requirement AI-TUTOR-FR-140: Response/results will be fetched from 3rd Party API shared by “Google Team”
[^198]: Requirement AI-TUTOR-FR-141: If the user clicks on any link of Content then the user will be redirected to a specific area and duration of the video/content (All type of content) by an automated enrollment process.
[^199]: Requirement AI-TUTOR-FR-142: Existing FAQ BOT will be integrated with AI-Driven “iGOT Sarthi” as per design.
[^200]: Requirement AI-TUTOR-FR-143: The user can access the GyanSarthi/AI Tutor chatbot from the Course TOC & Resources/player page.
[^201]: Requirement AI-TUTOR-FR-144: The chatbot is designed for interactive learning support through conversation.
[^202]: Requirement AI-TUTOR-FR-145: Once enrolled, the user can start the conversation seamlessly.
[^203]: Requirement AI-TUTOR-FR-146: The user can enter queries to search for content or request clarifications.
[^204]: Requirement AI-TUTOR-FR-147: Users can search for information based on:
[^205]: Requirement AI-TUTOR-FR-148: Users can select the learning style as per choice to start a conversation or learn things.
[^206]: Requirement AI-TUTOR-FR-149: Learning style categories will be shared by the Google team.
[^207]: Requirement AI-TUTOR-FR-150: Users can select any learning style and start conversations
[^208]: Requirement AI-TUTOR-FR-151: If the user does not select a learning style, there will not be any applied learning style.
[^209]: Requirement AI-TUTOR-FR-152: If the user clicks on any link of Content then the user will be redirected to a specific area and duration of the video/content (All type of content).
[^210]: Requirement AI-TUTOR-FR-153: If the user selects the Learning style categories then the results/responses will be based on the selected category.
[^211]: Requirement AI-TUTOR-FR-154: Transcription will be placed as the first section of the player page as per UI.
[^212]: Requirement AI-TUTOR-FR-155: Once enrolled, the user can access both subtitling and transcription seamlessly.
[^213]: Requirement AI-TUTOR-FR-156: If already enrolled, the user can immediately view transcription and subtitles.
[^214]: Requirement AI-TUTOR-FR-157: Users can click on any word within the transcription.
[^215]: Requirement AI-TUTOR-FR-158: Users can revisit and replay segmented video clips for quick learning.
[^216]: Requirement AI-TUTOR-FR-159: Users can input queries for content search using titles, summaries, descriptions, and meta tags.
[^217]: Requirement AI-TUTOR-FR-160: FAQ chatbot to be integrated with iGOT AI chatbot section on learner portal
[^218]: Requirement AI-TUTOR-FR-161: BR-8: Milestones can be renamed (≤70 chars).
[^219]: Requirement AI-TUTOR-FR-162: BR-9: Milestones can be reordered using drag-and-drop.
[^220]: Requirement AI-TUTOR-FR-163: BR-12: Admin can search, filter, and select courses.
[^221]: Requirement AI-TUTOR-FR-164: BR-14: Prevent duplicate course selection in a milestone.
[^222]: Requirement AI-TUTOR-FR-165: BR-16: Selected courses appear as pills with reorder & remove options.
[^223]: Requirement AI-TUTOR-FR-166: BR-19: Assessment contains title, score, duration, type, attempts, instructions.
[^224]: Requirement AI-TUTOR-FR-167: BR-26: Configure learner access per existing platform rules.
[^225]: Requirement AI-TUTOR-FR-168: BR-28: Publish makes the pathway visible to selected learners.
[^226]: Requirement AI-TUTOR-FR-169: BR-29: Learner sees Pre-assessment → Milestone 1 → Milestone 2 → …
[^227]: Requirement AI-TUTOR-FR-170: BR-33: Completing a milestone triggers an achievement pop-up.
[^228]: Requirement AI-TUTOR-FR-171: BR-34: Completing last milestone triggers final certificate generation.
[^229]: Requirement AI-TUTOR-FR-172: BR-41: Show filters: Category, Rating, Languages, Competency Area.
[^230]: Requirement AI-TUTOR-FR-173: BR-43: Path cards display banner, title, milestone count, short description.
[^231]: Requirement AI-TUTOR-FR-174: BR-46: Last milestone completion → final certificate issuance.
[^232]: Requirement AI-TUTOR-FR-175: Allow creators to link courses with competencies and automatically update competency summaries.
[^233]: Requirement AI-TUTOR-FR-176: Support learners in earning achievements, milestone badges, final certificates, and sharing them on social platforms.
[^234]: Requirement AI-TUTOR-FR-177: Network stability supports auto-save and draft-save operations through backend APIs.
[^235]: Requirement AI-TUTOR-FR-178: Support Save Draft & Exit that stores partial data as draft and redirects to listing with success message.
[^236]: Requirement AI-TUTOR-FR-179: Provide a searchable, filterable, paginated course picker showing course cards (thumbnail, title, publish date).
[^237]: Requirement AI-TUTOR-FR-180: Prevent duplicate additions with message: “This course is already added to Milestone 'X'.” Provide sorting and Clear All option.
[^238]: Requirement AI-TUTOR-FR-181: Show a collapsible competency summary (Behavioural, Functional, Domain) updating based on selected courses.
[^239]: Requirement AI-TUTOR-FR-182: Config fields: title (max 70), type (Basic/Advanced), attempts (1–10), passing score (1–100), duration (non-zero minutes/hours), instructions (max 1000 chars), and Add Questions.
[^240]: Requirement AI-TUTOR-FR-183: Completion of milestone assessments unlocks the next milestone; completion of last milestone assessment triggers final certificate.
[^241]: Requirement AI-TUTOR-FR-184: Enforce attempts (5) and a 7-day cool-off where applicable.
[^242]: Requirement AI-TUTOR-FR-185: Complete previous milestone to view the module.” Show assessment card details (e.g., number of questions).
[^243]: Requirement AI-TUTOR-FR-186: On milestone completion show achievement pop-up (downloadable, shareable, QR-verifiable).
[^244]: Requirement AI-TUTOR-FR-187: On final completion generate certificate (learner name, path name, date, logos, unique ID, QR), save under My Learning, and allow social sharing (LinkedIn, Facebook, Twitter, WhatsApp, Email).
[^245]: Requirement AI-TUTOR-FR-188: The system relies on internal completion and assessment data and does not support external learning validation
[^246]: Requirement AI-TUTOR-FR-189: Enables SPV Publishers to quickly create, validate, and save a structured learning path by defining core details (title, description, outcomes, image) before progressing to build the learning structure and control access.
[^247]: Requirement AI-TUTOR-FR-190: Will navigate to create learning pathway on click of create new learning pathway
[^248]: Requirement AI-TUTOR-FR-191: Save Draft & Exit allows saving incomplete data.
[^249]: Requirement AI-TUTOR-FR-192: System supports drag-and-drop interactions for milestones and courses.
[^250]: Requirement AI-TUTOR-FR-193: The user can add, rename, reorder, expand/collapse, and delete milestones within the Learning Structure.
[^251]: Requirement AI-TUTOR-FR-194: “Start my journey” will not be shown for SPV Publisher in preview mode.
[^252]: Requirement AI-TUTOR-FR-195: Allows the SPV Publisher to define visibility, enrollment, and access rules for a learning path controlling which users or groups can view, enroll in, and launch the pathway, in alignment with existing iGOT access-setting behavior.
[^253]: Requirement AI-TUTOR-FR-196: The publisher can configure who can:
[^254]: Requirement AI-TUTOR-FR-197: Access can be defined based on applicable criteria such as user role, organization, group, or other supported eligibility rules.
[^255]: Requirement AI-TUTOR-FR-198: Allows the SPV Publisher to view, search, filter, and manage all Learning Paths (Live and Draft) from a single list—enabling quick access for editing and safe deletion through a structured, paginated table with confirmation safeguards.
[^256]: Requirement AI-TUTOR-FR-199: The SPV Publisher can view all Learning Paths in a tabular list with Live and Draft tabs.
[^257]: Requirement AI-TUTOR-FR-200: Publishers can sort columns, search learning paths by name, and navigate using pagination controls.
[^258]: Requirement AI-TUTOR-FR-201: Supports partial, case-insensitive match on Learning Path Name.
[^259]: Requirement AI-TUTOR-FR-202: Enables learners to discover, browse, and explore available learning pathways from the landing page and a full catalog, helping them select and start a learning journey easily.
[^260]: Requirement AI-TUTOR-FR-203: Learners can apply multiple filters, see instant results with skeleton loading, and clear filters using Clear All.
[^261]: Requirement AI-TUTOR-FR-204: Pathway cards on the Explore Page allow easy navigation to detailed pathway views.
[^262]: Requirement AI-TUTOR-FR-205: Multiple filters across categories can be applied simultaneously.
[^263]: Requirement AI-TUTOR-FR-206: Milestone achievements can be downloaded, shared on social platforms, and verified via QR code.
[^264]: Requirement AI-TUTOR-FR-207: Learners can download and share achievements and certificates via LinkedIn, Facebook, Twitter, WhatsApp, Email.
[^265]: Requirement AI-TUTOR-FR-208: Nginx will be used as a web server.
[^266]: Requirement AI-TUTOR-FR-209: The actual program that will perform the operations is written in Java/J2EE 1.8
[^267]: Requirement AI-TUTOR-FR-210: JavaScript is a light weight, object oriented, cross platform scripting language, will mainly be used within the webpages
[^268]: Requirement AI-TUTOR-FR-211: Dart is a general-purpose programming language that can be used for a wide range of applications, including web development, server-side programming, and mobile app development.
[^269]: Requirement AI-TUTOR-FR-212: Server-side: An Apache web server will accept all requests from the client and forward it accordingly.
[^270]: Requirement AI-TUTOR-FR-213: A database will be hosted centrally using PostgreS and Teradata.
[^271]: Requirement AI-TUTOR-FR-214: Client-side: A Windows/Linux OS which is capable of running a modern web browser that supports JavaScript and HTML5 will be used
[^272]: Requirement AI-TUTOR-FR-215: If the user is not enrolled, they must enroll before accessing the full content.
[^273]: Requirement AI-TUTOR-FR-216: Mandatory/optional tagging via slide toggle.
[^274]: Requirement AI-TUTOR-FR-217: This matches the BRD's "must be configured before publish."
[^275]: Requirement AI-TUTOR-FR-218: Discovery is no longer assessed as "missing" — it's "mechanism present, content-inclusion unconfirmed" — a meaningfully different, lower-severity finding that should be validated against the live remote config before being treated as a defect.
[^276]: Requirement AI-TUTOR-FR-219: alt all mandatory courses in milestone done
[^277]: Requirement AI-TUTOR-FR-220: │ │ └── lp-milestone (per-milestone: course search/pick, mandatory toggle,
[^278]: Requirement AI-TUTOR-FR-221: Initial lock state computed: milestone 0 locked unless preliminary assessment already complete; all subsequent milestones locked. ### d + e) Learner Completes Mandatory Course → Assessment Unlocks → Next Milestone Unlocks
[^279]: Requirement AI-TUTOR-FR-222: A0["true if milestone.status == 0\n(mandatory courses still incomplete)"]
[^280]: Requirement AI-TUTOR-NFR-001: The list must display only Learning Paths created or accessible to the logged-in SPV Publisher.
[^281]: Requirement AI-TUTOR-NFR-002: If the learner dismisses it, the achievement must still be accessible later from the profile.
[^282]: Requirement AI-TUTOR-NFR-003: The user interface of Karmayogi Bharat shall provide a very intuitive and simple interface to the user so that the user can easily navigate through pages.
[^283]: Requirement AI-TUTOR-NFR-004: Response Time: Average response time shall be less than 3-5 seconds (Note: No SLA is defined in the RFP.
[^284]: Requirement AI-TUTOR-NFR-005: However as per industry standard every page’s average response time should be between of 3 to 5 seconds)
[^285]: Requirement AI-TUTOR-NFR-006: Restricted areas of the application shall be accessible through pre-defined user access rights.
[^286]: Requirement AI-TUTOR-NFR-007: Database security should provide different layers of database users with overall control of the database security administrator, only authorized database administration users with assigned privileges shall be allowed to access the database.
[^287]: Requirement AI-TUTOR-NFR-008: A separate audit trail should be maintained for any direct modification, deletion, and addition in Postgres and Teradata database in database structure or records.
[^288]: Requirement AI-TUTOR-NFR-009: Users, even the database administrator should not be allowed to tamper with the audit log.
[^289]: Requirement AI-TUTOR-NFR-010: Network traffic shall be encrypted using SSL & secured connectivity between the ITD office and the data center where the application will be hosted.
[^290]: Requirement AI-TUTOR-NFR-011: Application infrastructure shall be hosted in a DMZ & firewall and IPS shall be installed to detect malicious activities.
[^291]: Requirement AI-TUTOR-NFR-012: The portal should also be tested against the OWASP 2017 top 10 list of security vulnerabilities.
[^292]: Requirement AI-TUTOR-NFR-013: It is envisaged that KB shall have a high degree of maintainability.
[^293]: Requirement AI-TUTOR-NFR-014: RTO shall be 8 hours for business-critical systems and 48 hours for other systems
[^294]: Requirement AI-TUTOR-NFR-015: This tool should accurately transcribe spoken content and generate subtitles to improve accessibility and user comprehension.
[^295]: Requirement AI-TUTOR-NFR-016: Scalability and Accessibility: The chatbot’s AI capabilities allow it to scale with the platform's growing user base and usability while ensuring accessibility for diverse learners.
[^296]: Requirement AI-TUTOR-NFR-017: Enable powerful visibility into pathway progress via Looker dashboards for monitoring performance and audit history.
[^297]: Requirement AI-TUTOR-NFR-018: Capacity: The system will be able to accommodate 25000 concurrent users in Production env.
[^298]: Requirement AI-TUTOR-NFR-019: The application will store data that are critical concerning security.
[^299]: Requirement AI-TUTOR-NFR-020: Adequate safety measures are to be incorporated during the development stage to prevent vulnerabilities and build a secure code for these services.
[^300]: Requirement AI-TUTOR-NFR-021: It will be able to accommodate 25000 concurrent users in the Production environment.
