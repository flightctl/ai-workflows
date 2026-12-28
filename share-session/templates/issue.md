# Bug Report Format

Use exactly these three headings, in this order, for a new issue and for a comment.
Do not add others. The first two lines are for the workflow only: post what is below
them, with the title passed separately.

`<place>` is one of these, written exactly like this:

- `new issue in flightctl/ai-workflows`
- `comment on https://github.com/flightctl/ai-workflows/issues/<number> (<its title>)`

The title is as public as the text. It names the workflow and the problem, such as `demo-video: <what went wrong>`.

```markdown
Title: <title, or "none" for a comment>
Goes to: <place>

**Description of the problem:**

<The mismatch in one or two sentences. Then how it came up: what the user was trying to do
in general words, the workflow and step, and what they already tried, if anything.>

<Workflow> <version in the original session>, commit <short hash>, <AI tool>. A private log
is available from the reporter, reference `<reference code>`.

**Actual results:**

- Steps: <what led to the result, in order>
- The user reports: <what they did, saw, and found when they checked>
- The agent said: <what it claimed, such as that it had finished successfully>
- The recorded tool results show: <what they confirm or contradict, or "Not available">

<Where these disagree, if they do.>

**Expected results:**

<What the user expected, and why: a requirement agreed in the session, a workflow
instruction, or their own expectation. "Unknown" if they cannot say.>
```

The points under "Actual results" keep the accounts apart. Leave out one that does not
apply, but never merge them. Describe an error in your own words, and do not present its
absence as success.

Use the version and commit that the original session loaded, if the chat shows them. Write
"unknown" otherwise. Never use the version that is installed now.

Include the sentence about the private log only when `01-chat.md` says that the zip was
saved.
