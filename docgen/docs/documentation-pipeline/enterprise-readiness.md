# Enterprise readiness: from the pilot to the whole organisation

State: 17 December 2026. Part of the [architecture](architecture.md).

The application is ready for a **pilot**. The work for enterprise use starts only after the pilot is approved.

```mermaid
flowchart LR
  A["Pilot"] --> B{"Approved?"}
  B -->|Yes| C["Enterprise work"]
  C --> D["Use in the whole organisation"]
  B -->|"Not yet"| E["Correct what was found"]
  E --> A
```

- [The pilot](#the-pilot): what to do, and the checklist for the approvers
- [After the approval](#after-the-approval): what enterprise use needs
- Sections 1 to 3: what is built already for real systems, scans and company sign-in

## The pilot

### What to do

| Nr. | Task | Who |
|---|---|---|
| 1 | Move the app to a server with https, with the [deployment guide](../../frontend/src/guide/deployment.md) | IT |
| 2 | Make new tokens for Jira, Confluence and GitHub, with the smallest rights that are enough | Owner of the accounts |
| 3 | Back up every night, and restore one backup as a test | IT |
| 4 | Do the 8 checks of section 1 with a test project in Jira, a test space in Confluence and a test repository | Documentation team, IT |
| 5 | Bring in a real second organisation with 5 to 10 people | Administrator of the platform |
| 6 | Use real scanned documents | Pilot users |
| 7 | Write down for each document: how much had to be corrected, how long it took, wrong GAP results, and steps that failed | Pilot users |

### Checklist for the approval

These targets are a proposal. The approvers set the numbers before the pilot starts.

| Done | Target | Shown by |
|---|---|---|
| ☐ | All 8 checks with real systems have passed | The table in section 1, with date and name |
| ☐ | Nobody has seen anything of another organisation | A test with one person from each organisation |
| ☐ | A backup was restored, and everything was there | Note of IT |
| ☐ | At least 80 % of the documents were approved with small corrections only | The notes of task 7 |
| ☐ | Wrong GAP results are few enough to be useful, and reviewers found them | The notes of task 7 |
| ☐ | Scanned documents were read well enough to work with | The notes of task 7 |
| ☐ | A product owner has confirmed the [requirements](requirements.md) | Signature |
| ☐ | The targets for enterprise use are written down: users, availability, recovery time, how long data is kept | This document |

| Decision | Name | Date |
|---|---|---|
| Approved for enterprise work, or what must be corrected first | | |

## After the approval

### Needed before the whole organisation uses it

| Nr. | Work | State today |
|---|---|---|
| 1 | Sign-in with the organisation's account, with the second factor of the provider | Base is built, see section 3 |
| 2 | PostgreSQL in daily use, with automatic backups | Built; the tests for organisations pass with it, the rest and daily use are still to be tried |
| 3 | A security test by somebody outside the team, and its findings corrected | Not done |
| 4 | More than one server process, so that one failure does not stop everybody. The largest change: jobs, portal sign-ins and wrong passwords are kept in the memory of one process | Not built, see [Growing](hld.md#growing) |
| 5 | Monitoring and alerts for failures, slow steps and full disks | `/api/health` only |
| 6 | A server with a graphics card, because local models are slow without one: about 4 hours for 8 documents of a large feature on a laptop | To be ordered |

### Should follow soon

- Invitations by e-mail, and a way to reset a forgotten password
- Export of the activity log
- Export and complete deletion of the data of one organisation
- A load test with the agreed number of users
- A named owner for support

### Only if somebody needs it

- Jira or Confluence Data Center, and GitHub Enterprise Server
- Billing
- An installation of its own for an organisation that may not share a server

## What is built so far

| Subject | State |
|---|---|
| 1. Real Jira, Confluence and GitHub | **Base is built** and tested with a made-up server. The test with real accounts is still to be done |
| 2. Scanned PDF files and images (OCR) | **Built** |
| 3. Sign-in with the organisation's account (SSO) | **Base is built.** Nobody can sign in this way yet |

## 1. Real Jira, Confluence and GitHub

### What is built

| Situation | What the app does | Where |
|---|---|---|
| The system says "too many requests" (429, or GitHub's 403 for limits) | Waits as long as it asks, up to 60 seconds, and tries again, 4 times in total. For a longer wait it stops and says when to try again | `tools/http.py` |
| The system is away for a moment (502, 503, 504, no connection) | Reading is tried again. **Writing is not**, because nobody knows whether it was done | `tools/http.py` |
| Somebody changed a file in the docs repository after the preview (step 16) | Step 17 publishes nothing, names the files, and asks for a new preview | `domain/publication.py` (`moved_since`) |
| A file of the docs repository cannot be read for the preview | Step 16 stops. Before, the file was listed as new and could have replaced the old one unseen | `domain/publication.py` |
| The pull request has a merge conflict | Step 18 says so, and what to do | `stage18_complete.py` |

### First check with real accounts

This command only reads. It creates and changes nothing, and never prints a token. Run it in the `backend` folder:

```bash
python -m app.check_access --issue ABC-123 --page 123456 --space KEY --repo owner/name --tickets PROJECT
```

It checks the sign-in, one issue, one page, the rights in the Confluence space, the request limit and end date of the GitHub token, and whether the account may push.

### Still to be tested, with a test project

Use a Jira project, a Confluence space and a repository made for testing. These checks write.

| Nr. | Check | Passed when |
|---|---|---|
| 1 | Write a document to Confluence, change the page there by hand, write again | The app asks before it replaces the change |
| 2 | Write a document with diagrams to Confluence | Text, tables and pictures are right on the page |
| 3 | Publish to the test repository (steps 16 and 17) | One pull request, with exactly the files of the preview |
| 4 | After step 16, change one of these files in the main branch, then approve step 17 | Nothing is published, and the file is named |
| 5 | With the pull request open, change the same lines in the main branch, then press "Check pull request status" in step 18 | The conflict is shown |
| 6 | Run steps 3 to 8 for the largest feature | No step fails because of limits; note how long it takes |
| 7 | Use a token that has expired, and one without write access | The message says what is missing |
| 8 | Create a ticket from the GAP analysis in the test project, with a picture and under an Epic; then one for a type with required fields | Text, links, picture, label and Epic are right in Jira |

### Not covered

GitHub Enterprise Server and Jira or Confluence Data Center use other addresses and have not been built. The app works with github.com and Atlassian Cloud.

## 2. Scanned PDF files and images (OCR)

```mermaid
flowchart TD
  A["PDF in step 8"] --> B{"Does the page have usable text?"}
  B -->|Yes| T["Take the text"]
  B -->|"No: a scan"| C["Draw the page as a picture"]
  C --> D["Find the lines, read each in every language"]
  D --> E{"How sure is the engine?"}
  E -->|"70 % or more"| F["Paragraphs, lists, tables, headings"]
  E -->|"Less, also when turned"| G["Use nothing from this page, and say so"]
  F --> H["Marked 'Check it'; a person compares it with the page"]
```

Scans come from Jira and Confluence, or are uploaded for a feature in step 3 or step 6. A feature can also use uploaded files only, so that old scanned documents can be used without any Jira issue.

| Decision | Reason |
|---|---|
| RapidOCR: the models of PaddleOCR, run with ONNX Runtime | Reads well without a graphics card and needs about 500 MB. PaddleOCR itself and Docling need much larger packages |
| On the own server only | Same rule as for the language models. The network is used once, to fetch a language (`python -m app.ocr_setup`) |
| Page by page | A PDF often mixes typed and scanned pages. Typed text is never replaced by OCR |
| Every line that is found is read or reported | The engine itself drops lines it cannot read without saying so. `domain/ocr.py` calls its steps one by one to prevent that |
| The result is never "Read", always "Check it" | OCR can be wrong in a number and still be sure of it |

**Limits.** Printed text only, no handwriting. Table cells with several lines can get mixed up. English and Hindi are set up by default; Tamil and Telugu can be added with `OCR_LANGUAGES`, and were tried with one sentence each. The engine was tested with made-up scans (crooked, turned, two columns, fax quality, uneven light), not yet with real client documents.

## 3. Sign-in with the organisation's account (SSO)

### Recommendation

Build it with **OpenID Connect (OIDC)**. Keycloak and Microsoft Entra ID (Azure AD) both support it, so one implementation covers both. SAML is only needed for a provider that has nothing else, and Keycloak can translate SAML to OIDC.

### What is built

- The table `account_identities`: which person of which provider owns an account.
- The rules in `app/sso.py`, with tests:
  - A person is recognised by the provider's permanent number (`sub`), never by e-mail address.
  - An existing account is connected only by an administrator, so a sign-in elsewhere cannot take it over.
  - A new person gets an account without projects and without administrator rights.
  - An account that is switched off in the app stays switched off.
- Opening a session is separate from checking a password (`auth.open_session`), so both ways of signing in end in the same session, with the same rights.

### Still to be built

1. Settings: address of the provider, client ID, client secret (only in `backend/.env`), and whether new people get an account.
2. `GET /api/auth/sso/start` and `/api/auth/sso/callback`: authorization code flow with PKCE, `state` and `nonce`, and the check of the signature, issuer, audience and end of the ID token.
3. The button "Sign in with …" on the sign-in page, and "Connect" under Accounts.
4. Sign-out, also at the provider if wanted.
5. A test against a Keycloak in a container, then against the real provider.

Sign-in with a password stays for at least one administrator, for the case that the provider is down.

### Needed from the organisation

| Question | For example |
|---|---|
| Which provider, and its address | `https://login.example.org/realms/staff` |
| A client for this app, with the callback address | `https://docs-app.example.org/api/auth/sso/callback` |
| Who may come in | Everybody in the organisation, or only a group |
| Should groups of the provider give roles in projects? | Recommended at first: no, roles stay in the app |
