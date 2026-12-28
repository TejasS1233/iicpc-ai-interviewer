import type { SettingsDocItem, SettingsTextItem } from "../types/components"

export const VERDICT_EXPLANATIONS: readonly SettingsTextItem[] = [
  {
    title: "Verified",
    description:
      "The selected repository contains evidence for the claim. Verification alone does not establish who wrote the code.",
  },
  {
    title: "Contradicted",
    description:
      "Repository evidence conflicts with the claim, such as a required technology missing from both code and manifests.",
  },
  {
    title: "Unverifiable",
    description:
      "The repository cannot confirm or refute the claim. Usage, impact and collaboration often require other evidence.",
  },
  {
    title: "Authorship",
    description:
      "The interview checks ownership separately. An inconclusive result means there was too little evidence to decide.",
  },
]

export const SYSTEM_LIMITS: readonly SettingsTextItem[] = [
  {
    title: "Repository scope",
    description:
      "Only the selected branch is read. Other branches, submodules, Git LFS and private repositories outside the checkout are excluded.",
  },
  {
    title: "Resume parsing",
    description:
      "Scanned images need a text version. A multi-resume PDF requires a page range.",
  },
  {
    title: "Test counts",
    description:
      "The app counts tests in code. It does not run them or measure coverage. Build logs supply separate evidence.",
  },
  {
    title: "Commit identity",
    description: "Shared accounts and changed names can distort attribution.",
  },
  {
    title: "Calibration",
    description:
      "The scoring rules were calibrated on six synthetic candidates. Real-world accuracy is unknown.",
  },
]

export const PROJECT_DOCS: readonly SettingsDocItem[] = [
  { path: "README.md", label: "Installation and CLI" },
  { path: "docs/UI.md", label: "Local API and security" },
  { path: "docs/LIMITS.md", label: "Known limitations" },
  { path: "docs/HOLDOUT.md", label: "Evaluation data" },
  { path: "PROOF.md", label: "Reproducible checks" },
]
