# Hold-out check on public resumes and job descriptions

Date: 2026-12-22.

The sample set in `starter-kit/` was written for this project. This check uses
documents the project did not write: public sample resumes from university
career centres and a public CV template, plus three public job postings. The
files are downloaded into `scripts/holdout/` and are **not committed**. Run:

```
python scripts/check_holdout.py
```

## Sources

| File | Source |
| --- | --- |
| `psu.pdf` | Penn State IST sample resumes, Nov 2026: https://ist.psu.edu/assets/uploads/documents/IST-Sample-Resumes-Nov.-2026.pdf |
| `harvard.pdf` | Harvard Extension career services sample resumes: https://cdn-careerservices.fas.harvard.edu/wp-content/uploads/sites/161/2026/02/HES-Resume-samples-combined.pdf |
| `smithsonian.pdf` | Smithsonian Folklife sample résumé: https://folklife-media.si.edu/docs/festival/jobs/Sample-Resume.pdf |
| `osu.docx` | Oregon State career centre sample resume (DOCX): https://career.oregonstate.edu/sites/career.oregonstate.edu/files/2026-04/Environmental%20Engineering%20Resume%201.docx |
| `nwc1.docx` – `nwc3.docx` | Northwestern College (Iowa) sample resumes 1–3: https://www.nwciowa.edu/compass-center/equip-toolkit/resume-samples |
| `awesome_cv.pdf` | Public LaTeX CV template example: https://raw.githubusercontent.com/posquit0/Awesome-CV/master/examples/resume.pdf |
| `jd_01.txt` – `jd_03.txt` | Public Cloudflare Greenhouse job postings (API content, HTML stripped): https://boards-api.greenhouse.io/v1/boards/cloudflare/jobs |

All people in these files are fictional or template authors. The files stay out
of git.

## Results

| File | Kind | Name / requirements | Projects | Experience | Skills | Confidence | Notes |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| awesome_cv.pdf | resume | Byungjin Park | 0 | 0 | 0 | 0.00 | no entries extracted |
| harvard.pdf | resume | Sample Resume | 0 | 1 | 15 | 0.45 | name looks like a template heading |
| jd_01.txt | jd | 7 requirement(s) | — | — | — | — | |
| jd_02.txt | jd | 3 requirement(s) | — | — | — | — | |
| jd_03.txt | jd | 10 requirement(s) | — | — | — | — | |
| nwc1.docx | resume | NANCY | 0 | 0 | 0 | 0.00 | no entries extracted |
| nwc2.docx | resume | RRRR | 0 | 0 | 0 | 0.00 | no entries extracted |
| nwc3.docx | resume | RRRR RYKER RAIDER RYKER RAIDER | 0 | 0 | 0 | 0.00 | no entries extracted |
| osu.docx | resume | Alexandra O'Connel | 0 | 1 | 11 | 0.75 | |
| psu.pdf | resume | Sample Resume 1 | 0 | 0 | 80 | 0.00 | name looks like a template heading; no entries extracted |
| smithsonian.pdf | resume | SAMPLE RÉSUMÉ– You must follow this format | 0 | 1 | 0 | 0.45 | name looks like a template heading |

Anonymous single-column resumes from the sample set are the happy path for
this parser. Real-world templates expose these failure modes:

1. **CID/Identity-H fonts (XeLaTeX CV templates).** `awesome_cv.pdf` uses a
   Type 0 font with two-byte glyph codes. The reader decodes simple fonts and
   ToUnicode CMaps, but not two-byte CID strings. The name is found; no project
   or skill is extracted.
2. **Multi-resume documents.** `harvard.pdf` (14 pages) and `psu.pdf` (13 pages)
   each contain many sample resumes. The parser treats a PDF as one candidate,
   so sections from different resumes merge.
3. **DOCX text boxes and template fields.** `nwc1.docx`–`nwc3.docx` return
   fragments like "NANCY" or "RRRR". The DOCX reader walks paragraphs and table
   rows only, not text boxes or altChunk content.
4. **Template cover lines.** Lines such as "Sample Resume" or "SAMPLE RÉSUMÉ"
   can win the name heuristic.
5. **Non-project resumes.** A non-technical resume with no "Projects" section
   has zero projects by design; the parser still extracts experience and
   skills.

Job descriptions extract 3–10 requirement lines with the deterministic
fallback. Postings that put requirements in prose under unusual headings give
fewer items than bullet lists. The optional model reader is the intended path
for those; the deterministic path stays conservative.

These failures do not weaken any fraud check: a missing entry leads to
`unverifiable` or an open question, never to `contradicted`.
