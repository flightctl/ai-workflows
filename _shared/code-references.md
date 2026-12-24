---
name: code-references
version: 0.1.0
---
# Code References

Shared formatting rule for source-code references in workflow artifacts and
published output.

## Saved Artifacts

- In local artifacts that are not intended for publication, format every
  source-code reference as a clickable Markdown link, not a bare code span.
  The Chat Output and Published Output rules below take precedence.
- Keep the visible label repo-relative, such as `path/to/file.go:42`.
- Make the link target relative to the artifact file and put the line in a `#L`
  fragment. For an artifact in `.artifacts/{workflow}/{context}/`, link to a
  repository-root file as:
  `[path/to/file.go:42](../../../path/to/file.go#L42)`. Adjust the number of
  `../` segments to the artifact's depth.
- For a line range, keep the full range in both the label and fragment:
  `[path/to/file.go:42-50](../../../path/to/file.go#L42-L50)`.
- Do not use absolute filesystem targets or append `:line` to an artifact link
  target. Cursor treats a leading `/` as workspace-relative and otherwise keeps
  `:line` as part of the filename, so both forms produce broken links.

## Chat Output

- In chat-only findings, use an absolute `path:line` target in clients that
  support it (for example T3).
- In other clients, use a forge permalink when available, or plain `path:line`
  text.
- Keep artifact-relative links for saved artifacts.

## Published Output

- PR/MR descriptions and issue comments are rendered by the forge, not opened
  from the local filesystem. Do not use artifact-relative filesystem links in
  published output.
- Treat saved publication drafts such as `issue-update.md` and
  `pr-description.md` as published output, even though they are stored under
  `.artifacts/`.
- Use a forge blob/permalink URL with a line anchor when one is available (for
  example, `https://github.com/{owner}/{repo}/blob/{commit}/path/to/file.go#L42`).
  Otherwise use plain `path:line` text, such as when the file is new or
  unpushed, or when the destination does not support line anchors.

## Verification

- Verify that every link target exists and every cited line or range is valid.
