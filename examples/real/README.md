# Format test set

These files are synthetic examples of common real-world formats. They are not
real people and they are not evaluation data. They exist to test the parser
outside the six starter-kit candidates:

- `resume_markdown.md`: Markdown headings, title-case sections, a project title
  with a link on the next line, and a plain paragraph description.
- `resume_wrapped.txt`: wrapped bullet lines, `YYYY-MM` dates, a `.git` link
  suffix and a title-case `Projects` heading.
- `job_paragraphs.txt`: a prose job description with no bullets or requirement
  heading, one sentence per requirement.
- `job_table.md`: a Markdown table of requirements, a subheading for nice-to-have
  items, and a benefits section that must not become requirements.

Run the CLI on any of them:

```bash
python -m app.cli resume examples/real/resume_markdown.md
python -m app.cli job examples/real/job_paragraphs.txt
```
