# AI Tutor: User manual

_Generated from approved source baseline 49f981af25 and requirement baseline v1, code at sunbird-cb-portal@8e13923. Every statement links to its evidence below._

## What you can do with it

AI Tutor helps users find relevant learning materials quickly by searching through course content, including text, videos, and transcriptions, based on titles, summaries, descriptions, and user-specific factors like departments and designations.[^1][^2][^3][^4]

Users can refine their search results by selecting learning styles such as Socratic or storytelling, and the chatbot ensures they only see content they have access to, including restricted course materials based on their enrollment and permissions.[^5][^6][^7]

## Before you start

End users can access the AI Tutor chatbot from the bottom navigation bar of the Player Page on mobile devices and the web portal, where it functions as a search tool for learning content.[^7][^8]

To use the AI Tutor, users must be enrolled in at least one course, as the chatbot provides seamless access to subtitling and transcription features for enrolled learners.[^9][^10]

The AI Tutor dynamically checks user permissions before returning search results, ensuring that only content the user is authorized to view appears in the results, such as course materials they have access to.[^6][^11]

Users can search for content using titles, summaries, descriptions, meta tags, competencies, departments, designations, and video content transcriptions (where applicable), with the ability to refine results by learning style categories.[^2][^4][^5]

If a user selects a learning style category, the AI Tutor will return results tailored to that category, such as Socratic or Storytelling approaches, which are provided by the Google team.[^7][^5]

The chatbot supports contextual search by allowing users to enter queries for content or request clarifications, and it provides results with reference URLs and direct links to specific parts of the content.[^3][^7]

## The way through

![The way through](diagrams/i-journey-270422cc6d.svg)

_What this diagram is drawn from:_[^7][^6][^5][^12][^13]

End users access AI Tutor through the bottom navigation bar on the Player Page, where it functions identically to the web portal. The chatbot begins by checking the user's content access permissions against their role, course enrollment, and permission levels to ensure only authorized content is returned in search results.[^7][^6]

Users can query content using titles, summaries, descriptions, meta tags, competencies, departments, designations, or video transcriptions. The system dynamically filters results based on the user's selected learning style (e.g., Socratic or Storytelling) if provided, ensuring contextually relevant responses.[^2][^4][^5]

When a user clicks on a result link, they are directed to a specific segment of the video or content. The AI Tutor allows users to revisit and replay segmented video clips for quick learning, with the option to provide feedback via thumbs up/down and optional comments.[^7][^12][^13]

## How to

AI Tutor is a chatbot that helps users find relevant learning materials, including textual content and video clips, by searching across course content based on titles, summaries, descriptions, meta tags, competencies, departments, designations, and video transcriptions.[^1][^2][^3][^4]

1. To find AI Tutor, users open the Player Page and tap the AI tutor icon in the bottom navigation bar.[^7]
2. Users enter their query in the chat input field to search for content or request clarifications.[^3]
3. The chatbot dynamically checks the user's access permissions and returns results only from content they are authorized to view, ensuring restricted content is excluded from search results.[^6][^11]
4. If the user selects a learning style category, the chatbot tailors results to that category, such as Socratic or Storytelling.[^5][^7]
5. Users receive search results with reference URLs and direct links to specific parts of the content, allowing them to quickly navigate to relevant sections.[^7]
6. If the user clicks on a link in the results, they are redirected to a specific area and duration of the video or content.[^7]
7. Users can provide feedback on search results by giving thumbs up or down, with comments required if they select thumbs down.[^13]
8. For users who have enrolled in courses, AI Tutor provides seamless access to video transcriptions and subtitles without requiring additional steps.[^9][^10]
9. Users can revisit and replay segmented video clips for quick learning purposes.[^12]

## If something goes wrong

When users encounter restricted content in AI Tutor search results, the system dynamically checks their access permissions to ensure only authorized content is displayed.[^6][^11]

If a user receives a message like 'Apologies! I specialize in assisting with course-specific queries. Please rephrase your query.', it indicates they asked about non-learning topics such as events or assessments.[^7]

Users cannot access restricted content if they lack proper permissions, such as course enrollment or role-based access, which is enforced by the system before displaying results.[^6]

When users select a learning style category, the AI Tutor filters results to match that category, ensuring personalized responses based on their learning preferences.[^5]

If the AI Tutor returns no relevant results, it provides a user-friendly message to guide them on how to rephrase their query or explore other content.[^7]

## Open questions

- How does AI Tutor handle users who have not enrolled in any courses but still need to access restricted content?
- How does the AI Tutor handle users who are not enrolled in any course?
- What is the exact process for verifying user access permissions before returning restricted content?
- Are there any specific conditions under which the AI Tutor will not return results for a user's query?
- How does the system handle users who do not select a learning style category?
- How does the chatbot handle non-learning queries, such as questions about events or assessments?
- How does the system handle users who have enrolled in multiple courses but need to access restricted content from a specific course?
- What is the exact mechanism for verifying user roles and course enrollments during restricted content access checks?
- Are there any specific error messages or logs generated when users encounter restricted content access issues?

---

[^1]: Requirement AI-TUTOR-FR-124: The chatbot will assist users in finding relevant learning materials, including textual content and video clips, ensuring an intuitive and efficient search experience.
[^2]: Requirement AI-TUTOR-FR-139: Users can search for content based on titles, summaries, descriptions, meta tags, competencies, departments, and designations (where applicable).
[^3]: Requirement AI-TUTOR-FR-146: The user can enter queries to search for content or request clarifications.
[^4]: Requirement AI-TUTOR-FR-147: Users can search for information based on:
[^5]: Requirement AI-TUTOR-FR-153: If the user selects the Learning style categories then the results/responses will be based on the selected category.
[^6]: Requirement AI-TUTOR-CON-028: When a user queries the chatbot, it should dynamically check the user's content access permissions and return results only from content they are authorized to view.
[^7]: D13#5: KB-9832 Q8 \| AI Tutor Chatbot for Content Specific Queries \| Mobile App, Note (part 2)
[^8]: Requirement AI-TUTOR-FR-137: The user can see and access the iGOTSarthi chatbot.
[^9]: Requirement AI-TUTOR-FR-155: Once enrolled, the user can access both subtitling and transcription seamlessly.
[^10]: Requirement AI-TUTOR-FR-156: If already enrolled, the user can immediately view transcription and subtitles.
[^11]: D18#2: KB-9943 Q8 \| AI Global Search/AI tutor \| Restricted content access mechanism , Description
[^12]: Requirement AI-TUTOR-FR-158: Users can revisit and replay segmented video clips for quick learning.
[^13]: Requirement AI-TUTOR-FR-104: Users should be able to provide feedback on search results using thumbs up and down, with the option to add comments in AI global search and AI tutor.
