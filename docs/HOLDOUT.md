# Hold-out check on public resumes and job descriptions

Date: 2026-12-23.

The sample set in `starter-kit/` was written for this project. This check uses
documents the project did not write: public sample resumes from university
career centres and a public CV template, plus three public job postings. The
files are downloaded into `scripts/holdout/` and are **not committed**. The
expected results are recorded in `scripts/holdout_labels.json` (20 rows: 16
parsed resume segments, one page-range packet row and 3 job descriptions). Run:

```
python scripts/check_holdout.py
python scripts/check_holdout.py --check
python scripts/check_holdout.py --metrics
python scripts/check_holdout.py --write-labels
```

`--check` compares every labelled field with the current parser output,
prints per-field accuracy and exits non-zero on any mismatch or invariant
violation. `--write-labels` refreshes the label file after an intentional
parser improvement; a label change should be reviewed like a code change.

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
total and by tier (T1/T2/T3). `Contact` lists which channels were read from
the header (`email`, `phone`, `url`).

| File | Kind | Name / requirements | Contact | Projects | Experience | Skills | Items (T1/T2/T3) | Confidence | Notes |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| awesome_cv.pdf | resume | Byungjin Park | email,phone,url | 0 | 8 | 0 | 27 (18/9/0) | 0.98 | certifications, honors and awards sections parsed |
| harvard.pdf | resume | needs page range | - | - | - | - | - | - | template packet, unsure, will not guess |
| jd_01.txt | jd | 14 requirement(s) | - | - | - | - | - | - | |
| jd_02.txt | jd | 8 requirement(s) | - | - | - | - | - | - | |
| jd_03.txt | jd | 7 requirement(s) | - | - | - | - | - | - | |
| nwc1.docx | resume | NANCY NORTHWESTERN | - | 0 | 0 | 0 | 1 (0/0/1) | 0.25 | placeholders removed; template confirmation |
| nwc2.docx | resume | ROMAN RAIDER | - | 0 | 0 | 0 | 1 (0/0/1) | 0.25 | placeholders removed; template confirmation |
| nwc3.docx | resume | RYKER RAIDER | - | 0 | 0 | 0 | 1 (0/0/1) | 0.25 | placeholders removed; template confirmation |
| osu.docx | resume | Alexandra O'Connel | email,phone,url | 0 | 2 | 12 | 3 (0/2/1) | 0.99 | two degrees and one activity item |
| psu.pdf p.1-1 | resume | Jamar L. Johnson | email,phone | 2 | 3 | 0 | 1 (0/1/0) | 0.89 | |
| psu.pdf p.2-2 | resume | Farah Bahar | phone | 0 | 7 | 6 | 2 (0/2/0) | 0.88 | |
| psu.pdf p.3-3 | resume | Kingston Brown | phone,url | 0 | 5 | 12 | 2 (0/1/1) | 0.98 | |
| psu.pdf p.4-4 | resume | Taylor Martin | url | 0 | 5 | 12 | 2 (0/1/1) | 0.98 | |
| psu.pdf p.5-5 | resume | EMILIALOPEZ | email,phone,url | 2 | 2 | 9 | 1 (0/1/0) | 0.93 | |
| psu.pdf p.6-7 | resume | Jin Kim | email | 0 | 2 | 5 | 7 (0/1/6) | 0.99 | page 7 dropped as undecodable, stays with page 6 |
| psu.pdf p.8-8 | resume | Michaela G. Colin | email,phone | 0 | 7 | 6 | 4 (0/3/1) | 0.84 | |
| psu.pdf p.9-9 | resume | Topher McMullen | email,phone | 0 | 5 | 20 | 4 (1/2/1) | 0.85 | |
| psu.pdf p.10-11 | resume | Sarah J. Whitten | email,phone | 1 | 8 | 19 | 2 (0/2/0) | 0.85 | running page header ignored |
| psu.pdf p.12-13 | resume | G.I. JOSEPH | email,phone,url | 0 | 2 | 6 | 7 (0/1/6) | 0.25 | placeholder contact and formatting notes |
| smithsonian.pdf | resume | (none) | email,phone | 0 | 1 | 0 | 2 (0/2/0) | 0.50 | template, no readable name |

### Per-field accuracy

`--check` and `--metrics` compare every labelled field. Current result on the
20 rows:

| Field | Matched | Accuracy |
| --- | ---: | ---: |
| `name` | 16/16 | 100.0% |
| `contact` | 16/16 | 100.0% |
| `projects` | 16/16 | 100.0% |
| `experiences` | 16/16 | 100.0% |
| `skills` | 16/16 | 100.0% |
| `items` | 16/16 | 100.0% |
| `tier1` / `tier2` / `tier3` | 16/16 each | 100.0% |
| `confidence` | 16/16 | 100.0% |
| `needs_page_range` | 1/1 | 100.0% |
| `requirements` | 3/3 | 100.0% |

These numbers measure agreement with reviewed expectations on a small public
sample, not general accuracy. They exist so an intentional parser change
updates the expectations in the same review as the code, and an accidental
change fails `--check`.

### Invariants

Every row, labelled or not, must also satisfy these invariants; a violation
fails `--check` even when no label changed:

- the parser does not crash and does not accept a template heading (for
  example "Sample Resume" or "First Name") as a candidate name;
- every claim quote occurs verbatim in the parsed document text;
- a claim verified with no repository is never `contradicted`;
- confidence is within 0..1;
- an unfilled template caps confidence at 0.25;
- an unnamed document caps confidence at 0.5 (unless it is a template);
- a packet marked `needs_page_range` has no extracted projects, experiences or
  items.

`tests/test_holdout.py` checks the same invariants and per-field metrics on a
wider synthetic corpus of plain text, Markdown and DOCX resumes in several
scripts and formats, plus job descriptions, so the harness itself is tested
without the uncommitted hold-out files.

## What the hardening changed

1. **Two-byte CID fonts and transformed layouts.** `awesome_cv.pdf` decodes
   through its ToUnicode CMap, and the layout reader applies the `cm`/`Tm`
   matrices so runs land at the right size and position. Its certifications,
   honors and awards sections now parse into tiered items (27 items, 8
   experiences).
2. **Multi-resume PDFs.** `psu.pdf` is detected as 10 separate resumes (the
   first segment absorbs the unnamed cover page). Page 7 has undecodable text
   and is dropped with a page-scoped warning instead of inventing a name from
   mojibake, so it stays with page 6 as `p.6-7`. `harvard.pdf` is rejected
   with `NeedsPageRange` because its pages carry different template titles but
   no readable name. A caller must pass `--pages` or `pages='start-end'`; the
   parser never merges or guesses.
3. **Wrapped, kerned and inline headings.** Section headings split across
   lines (`SKILLS &` / `EXPERTISE`), kerned headings (`Hon ors & Awards`,
   `EDUCAT ION`) and headings glued to their first line
   (`EDUCATION:The Pennsylvania State University`) are recognised. Known
   headings are excluded from candidate names.
4. **Placeholder, notes and page furniture.** Unfilled template lines
   (including bullet-prefixed instructions), running headers/footers
   (`Name PAGE 2 OF 2`) and trailing `RESUME FORMATTING NOTES` blocks are
   removed with warnings; the raw text is kept. A document that needed
   placeholder removal is capped at confidence 0.25 and asks for confirmation.
5. **Header names and international details.** Template labels, locations,
   contact fragments, job titles and section headings no longer win the name
   heuristic. Caseless scripts, two-character CJK names, name particles and
   international phone formats are accepted, and the country table is wider.
6. **DOCX content.** Text boxes inside `mc:AlternateContent` read the Choice
   branch only, so text is not doubled; content controls, fields, tables and
   non-breaking hyphens are read; instruction text is ignored.
7. **Non-project items.** Certifications, publications, education, activities,
   achievements, languages and coursework are first-class tiered items. Their
   claims are always `unverifiable` and become resume-only interview probes.
8. **Job descriptions.** `What you'll bring`, `Skills`, `Nice to have` and
   similar headings work for prose postings, and equal-opportunity/legal
   boilerplate is skipped. The three hold-out postings yield 14, 8 and 7
   requirements.
9. **Review controls.** `--pages` selects a page range and `--write-review` /
   `--review` create or load a human review payload. A reviewed document skips
   the optional `resume_structure` model fallback and is never second-guessed.

## Remaining failure modes

- **`harvard.pdf` cannot be split.** Its pages are template placeholders with
  no readable person name, so it needs a page range or manual splitting.
- **Undecodable pages.** `psu.pdf` page 7 has a font without usable text
  mapping; without local OCR (`INTERVIEW_OCR=1` with Tesseract and Poppler) the
  page is dropped and only page 6 content survives in that segment.
- **Jumbled two-column PDFs.** Some `psu.pdf` segments still misplace a line
  between sections (for example a skills block running into certifications, or
  a degree split across a page header); low confidence and warnings flag these
  for review.
- **Template residue.** `smithsonian.pdf` has no readable candidate name and
  its filler education line becomes an item. `nwc1`-`nwc3` keep a sample name
  and one tier 3 item; the placeholder warning and 0.25 confidence flag them
  for review.
- **Placeholder contact lines.** `psu.pdf` pages 12-13 use `(XXX) XXX-XXXX`
  in the contact line, so the template filter caps confidence at 0.25 even
  though the rest of the resume is populated.
- **Confidence is not accuracy.** A high score means a section parsed
  cleanly, not that every claim was read correctly.
- **Small sample.** The 20 labelled rows are a regression set, not a benchmark
  of real-world accuracy; synthetic coverage in `tests/test_holdout.py` is
  also written by the project.

These failures do not weaken any fraud check: a missing entry, a credential or
an unreadable template leads to `unverifiable`, a review item or an open
question, never to `contradicted`.
