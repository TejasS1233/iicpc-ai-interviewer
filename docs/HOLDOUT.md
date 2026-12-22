# Hold-out check on public resumes and job descriptions

Date: 2026-12-23.

The sample set in `starter-kit/` was written for this project. This check uses
documents the project did not write: public sample resumes from university
career centres and a public CV template, plus three public job postings. The
files are downloaded into `scripts/holdout/` and are **not committed**. The
expected results are recorded in `scripts/holdout_labels.json` (21 rows: 18
resume segments plus 3 job descriptions). Run:

```
python scripts/check_holdout.py
python scripts/check_holdout.py --check
```

`--check` compares the current parser output with the labelled expectations
and exits non-zero on a mismatch.

## Sources

| File | Source |
| --- | --- |
| `psu.pdf` | Penn State IST sample resumes, Nov 2026: https://ist.psu.edu/assets/uploads/documents/IST-Sample-Resumes-Nov.-2026.pdf |
| `harvard.pdf` | Harvard Extension career services sample resumes: https://cdn-careerservices.fas.harvard.edu/wp-content/uploads/sites/161/2026/02/HES-Resume-samples-combined.pdf |
| `smithsonian.pdf` | Smithsonian Folklife sample resume: https://folklife-media.si.edu/docs/festival/jobs/Sample-Resume.pdf |
| `osu.docx` | Oregon State career centre sample resume (DOCX): https://career.oregonstate.edu/sites/career.oregonstate.edu/files/2026-04/Environmental%20Engineering%20Resume%201.docx |
| `nwc1.docx` - `nwc3.docx` | Northwestern College (Iowa) sample resumes 1-3: https://www.nwciowa.edu/compass-center/equip-toolkit/resume-samples |
| `awesome_cv.pdf` | Public LaTeX CV template example: https://raw.githubusercontent.com/posquit0/Awesome-CV/master/examples/resume.pdf |
| `jd_01.txt` - `jd_03.txt` | Public Cloudflare Greenhouse job postings (API content, HTML stripped): https://boards-api.greenhouse.io/v1/boards/cloudflare/jobs |

All people in these files are fictional or template authors. The files stay out
of git.

## Results

Items are non-project resume entries (education, certifications,
publications, activities, achievements, languages, coursework) shown as
total and by tier (T1/T2/T3).

| File | Kind | Name / requirements | Projects | Experience | Skills | Items (T1/T2/T3) | Confidence | Notes |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| awesome_cv.pdf | resume | Byungjin Park | 0 | 7 | 0 | 9 (9/0/0) | 0.99 | |
| harvard.pdf | resume | needs page range | - | - | - | - | - | template packet, unsure, will not guess |
| jd_01.txt | jd | 14 requirement(s) | - | - | - | - | - | |
| jd_02.txt | jd | 8 requirement(s) | - | - | - | - | - | |
| jd_03.txt | jd | 7 requirement(s) | - | - | - | - | - | |
| nwc1.docx | resume | NANCY NORTHWESTERN | 0 | 0 | 0 | 1 (0/0/1) | 0.25 | 41 placeholders removed; template confirmation |
| nwc2.docx | resume | ROMAN RAIDER | 0 | 0 | 0 | 1 (0/0/1) | 0.25 | placeholders removed; template confirmation |
| nwc3.docx | resume | RYKER RAIDER | 0 | 0 | 0 | 1 (0/0/1) | 0.25 | 39 placeholders removed; template confirmation |
| osu.docx | resume | Alexandra O'Connel | 0 | 1 | 11 | 2 (0/1/1) | 0.99 | |
| psu.pdf p.1-1 | resume | Jamar L. Johnson | 1 | 2 | 0 | 1 (0/1/0) | 0.87 | |
| psu.pdf p.2-2 | resume | Farah Bahar | 0 | 3 | 6 | 3 (0/3/0) | 0.98 | |
| psu.pdf p.3-3 | resume | Kingston Brown | 0 | 0 | 10 | 6 (0/0/6) | 1.00 | |
| psu.pdf p.4-4 | resume | Taylor Martin | 0 | 0 | 9 | 2 (0/0/2) | 1.00 | |
| psu.pdf p.5-5 | resume | EMILIALOPEZ | 0 | 0 | 7 | 1 (0/0/1) | 1.00 | |
| psu.pdf p.6-6 | resume | Jin Kim | 0 | 0 | 5 | 5 (0/1/4) | 1.00 | |
| psu.pdf p.7-7 | resume | A RTIE F ISHALL | 0 | 0 | 0 | 0 | 0.00 | jumbled layout, no entries |
| psu.pdf p.8-8 | resume | Michaela G. Colin | 0 | 2 | 6 | 5 (0/4/1) | 0.99 | |
| psu.pdf p.9-9 | resume | Topher McMullen | 0 | 0 | 0 | 8 (3/4/1) | 1.00 | certification/skills overlap |
| psu.pdf p.10-11 | resume | Sarah J. Whitten | 0 | 0 | 0 | 4 (0/3/1) | 1.00 | |
| psu.pdf p.12-13 | resume | G.I. JOSEPH | 0 | 1 | 6 | 8 (0/2/6) | 0.25 | placeholder contact and formatting notes |
| smithsonian.pdf | resume | (none) | 0 | 1 | 0 | 5 (0/0/5) | 0.50 | template, no readable name |

The 21 labelled rows are a fixed regression set for the parser. They record
both what works and what does not: a declining confidence or a missing name is
a visible signal for review, not a hidden failure.

## What the hardening changed

1. **Two-byte CID fonts.** `awesome_cv.pdf` now decodes through its ToUnicode
   CMap (codespace width selects two-byte code units), giving 7 experience
   entries and 9 certifications instead of empty output.
2. **Multi-resume PDFs.** `psu.pdf` is detected as 11 separate resumes and
   each segment is parsed on its own; the last two pages stay attached to the
   final person. `harvard.pdf` is rejected with `NeedsPageRange` because its
   pages carry different template titles but no readable name. A caller must
   pass `pages='start-end'`; the parser never merges or guesses.
3. **Wrapped headings and inline headings.** Section headings split across
   lines (`SKILLS &` / `EXPERTISE`) and headings glued to their first line
   (`EDUCATION:The Pennsylvania State University`) are recognised.
4. **Placeholder and notes filters.** Unfilled template lines and trailing
   `RESUME FORMATTING NOTES` blocks are removed with warnings; the raw text is
   kept. A document that needed placeholder removal is capped at confidence
   0.25 and asks for confirmation.
5. **Header names.** Template labels, locations, contact fragments, job titles
   and section headings no longer win the name heuristic; a name split across
   two DOCX paragraphs is joined.
6. **DOCX content.** Text boxes inside `mc:AlternateContent` read the Choice
   branch only, so text is not doubled; content controls, fields, tables and
   non-breaking hyphens are read; instruction text is ignored.
7. **Non-project items.** Certifications, publications, education, activities,
   achievements, languages and coursework are first-class tiered items. Their
   claims are always `unverifiable` and become resume-only interview probes.
8. **Job descriptions.** `What you'll bring`, `Skills`, `Nice to have` and
   similar headings work for prose postings, and equal-opportunity/legal
   boilerplate is skipped. The three hold-out postings now yield 14, 8 and 7
   requirements (previously 7, 3 and 10).

## Remaining failure modes

- **`harvard.pdf` cannot be split.** Its pages are template placeholders with
  no readable person name, so it needs a page range or manual splitting.
- **Jumbled two-column PDFs.** `psu.pdf` page 7 still yields no entries, and
  pages 3, 4, 5, 6, 9 and 10-11 extract fewer experience entries than a human
  would. On page 9 the skills block runs into the certifications section, so
  some skills lines are tiered as certifications.
- **Template residue.** `smithsonian.pdf` has no readable candidate name and
  its filler education lines (for example "Joseph Smith Professor...") become
  tier 3 items. `nwc1`-`nwc3` keep an institution line and a sample name; the
  placeholder warning and low confidence flag them for review.
- **Placeholder contact lines.** `psu.pdf` pages 12-13 use `(XXX) XXX-XXXX`
  in the contact line, so the template filter caps confidence at 0.25 even
  though the rest of the resume is populated.
- **Confidence is not accuracy.** A high score means a section parsed
  cleanly, not that every claim was read correctly.

These failures do not weaken any fraud check: a missing entry, a credential or
an unreadable template leads to `unverifiable`, a review item or an open
question, never to `contradicted`.
