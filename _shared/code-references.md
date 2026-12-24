---
name: code-references
version: 0.1.0
---
# Code References

Shared formatting rule for source-code references in workflow artifacts and
published output.

## Local Artifacts

- In artifacts and user-facing findings, format every source-code reference as
  a clickable Markdown link, not a bare code span.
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
- In interactive chat clients that support absolute `path:line` targets (for
  example T3), that form is acceptable; do not copy it into saved artifacts.

## Published Output

- PR/MR descriptions and issue comments are rendered by the forge, not opened
  from the local filesystem. Do not use artifact-relative filesystem links in
  published output.
- Use a forge blob/permalink URL with a line anchor when available (for example,
  `https://github.com/{owner}/{repo}/blob/{commit}/path/to/file.go#L42`), or
  plain `path:line` text when the destination does not support line anchors.

## Verification

- Verify that every link target exists and every cited line or range is valid.
