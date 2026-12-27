# The Private Zip

Offer this whatever the outcome, also when nothing is general or nothing will be
posted. Before asking, tell the user:

- **What is in it:** the masked chat with its logs, details of the tool and
  computer, and a short summary of what you found. Say in a sentence or two what
  the summary will say.
- **Where it goes:** a file on their own computer, normally on the Desktop, or in
  Downloads or the home folder if that does not work. Nothing is sent.
- **What it is for:** they can send it privately to the maintainers.

If the user does not want it, skip to "Clean up".

## Save it

1. Write a summary in
   [the share-session format](../../share-session/references/summary.md). Start
   with the line `Reference: <reference code>`, and add what you found: the draft
   text, or why nothing was filed.
2. Run `bundle` again without `--out`, as
   [collecting.md](../../share-session/references/collecting.md) describes, and
   rename the new zip to `<reference code>.zip`.
3. Tell the user where it is, and pass on the privacy note from the same file.
   They send it themselves. Never attach it to the issue.

If saving fails, say so, and do not mention a private log in a public text.

## Clean up

When the zip and any issue are done, delete the temporary folder.
