# The Private Zip

Offer this whatever the outcome, also when nothing is general or nothing will be
posted. First choose the exact path as "Agree where to save it" in
[collecting.md](../../share-session/references/collecting.md) explains, and name the
zip `<reference code>.zip`. Then tell the user the following, and ask whether to
save it there:

- **What is in it:** the masked chat with its logs, details of the tool and
  computer, and a short summary of what you found. Say in a sentence or two what
  the summary will say.
- **Where it goes:** the full path of the file on their own computer. This skill
  does not send it, but a cloud service that syncs that folder would, so they should
  choose another folder if they sync this one.
- **What it is for:** they can send it privately to the maintainers.

If the user does not want it, skip to "Clean up".

## Save it

1. Write a summary in
   [the share-session format](../../share-session/references/summary.md). Start
   with the line `Reference: <reference code>`, and add what you found: the draft
   text, or why nothing was filed.
2. Run `bundle` again with the approved path as `--out`, as
   [collecting.md](../../share-session/references/collecting.md) describes.
3. Tell the user where it is, and pass on the privacy note from the same file.
   They send it themselves. Never attach it to the issue.

Approval covers only that path. If saving there fails, say so, show another exact
path, and ask again before using it. If no zip is saved, do not mention a private log
in a public text.

## Clean up

When the zip and any issue are done, delete the temporary folder.
