# Report Template

Copy this structure exactly for the output report — fill in every bracketed
placeholder, and delete any severity section that has zero findings (don't
leave an empty "## Critical" header). If a finding has no reasonable fix
beyond "remove this," say that plainly rather than padding it out.

````markdown
# C# / .NET Code Review — [Component / PR / File name]

**Scope reviewed:** [diff of PR #123 / `Orders/OrderService.cs` (full file) /
`src/Payments/` project — list what was read in depth vs. skimmed]
**Date:** [date]

## Summary

[2-4 sentences: overall impression, the most important 1-2 issues if any
are Critical/Major, and a genuine note on what's done well if applicable.
This is the part a busy reviewee reads first — make it count.]

| Severity | Count |
|---|---|
| Critical | [n] |
| Major | [n] |
| Minor | [n] |
| Nit | [n] |

## Critical

### 1. [One-line description of the problem]
**Location:** `path/to/File.cs:42`
**Issue:** [What's wrong and why it matters — the concrete failure
scenario, not just "this violates rule X".]
**Fix:** [Specific suggested change. Include a short code snippet if it
clarifies the fix faster than prose.]

### 2. [...]

## Major

### 1. [...]
**Location:** `path/to/File.cs:17`
**Issue:** [...]
**Fix:** [...]

## Minor

### 1. [...]
**Location:** `path/to/File.cs:88`
**Issue:** [...]
**Fix:** [...]

## Nit

- `path/to/File.cs:5` — [short description; nits can be one-liners rather
  than the full Issue/Fix structure above, since they're low-stakes]
- `path/to/File.cs:23` — [...]

## What's working well

[Optional but recommended when true: a couple of sentences on genuinely
good patterns in the reviewed code — correct disposal, good test coverage,
clean use of DI, etc. Skip this section entirely rather than writing
something generic just to have positive content.]
````

## Notes on filling this out

- Number findings within each severity section (`### 1.`, `### 2.`, ...) so
  they can be referenced by number in follow-up discussion ("addressed
  Major #2").
- Every Critical/Major/Minor finding needs a `Location` with a real
  `file:line` — if reviewing a diff, line numbers refer to the file *after*
  the change, matching what the reviewee sees in their editor.
- Keep the **Issue** description to what's wrong and its consequence; keep
  the **Fix** to what to actually change. Don't restate the rule from the
  reference file verbatim — apply it to this specific piece of code.
- If a whole category of finding repeats many times (e.g. ten spots with
  the same missing-`ConfigureAwait` issue), group them into one finding
  with all locations listed, rather than ten nearly-identical entries —
  the report should be scannable, not exhaustive to the point of being
  skimmed past.
