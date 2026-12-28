# Bug Report Format

Use exactly these three headings, in this order, for a new issue and for a comment.
Do not add others. The first two lines are for the workflow only: post what is below
them, with the title passed separately.

The title names the workflow and the problem, such as `demo-video: <what went wrong>`.

```markdown
Title: <title, or "none" for a comment>
Goes to: <new issue in flightctl/ai-workflows, or the number, title and link of an issue>

**Description of the problem:**

<What the problem is and how it came up: the workflow and phase, what the user was trying
to do in general words, and what they already tried, if anything.>

<Workflow> <version>, ai-workflows commit <short hash>, <AI tool>. A private log is
available from the reporter, reference `<reference code>`.

**Actual results:**

<What the user saw, step by step, with any error in your own words.>

**Expected results:**

<What should have happened instead, or "Unknown".>
```

Take the version from the `SKILL.md` of the workflow in `~/.ai-workflows/`, and the
commit from `git -C ~/.ai-workflows rev-parse --short HEAD`. They show what is installed
now. Write "unknown" when you cannot tell.

Include the sentence about the private log only when `01-chat.md` says that the zip was
saved.
