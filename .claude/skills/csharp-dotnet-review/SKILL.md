---
name: csharp-dotnet-review
description: Review C# and .NET code (a diff, a single file, a PR, or a whole project/solution) against Microsoft's own published engineering guidelines (dotnet/docs C# conventions, dotnet/runtime coding style, dotnet/aspnetcore engineering guidelines) plus standard SOLID, security, and performance practice, then produce a structured severity-ranked markdown report with file:line references and concrete fixes. Use this any time someone asks to "review this .cs file", "review this C# PR", "check this .NET code", asks for ".NET code review guidelines", wants a "code review report" for C#/.NET, or pastes/points at C# code and asks if it looks okay, is idiomatic, or is production-ready — even if they don't say "review" explicitly.
---

# C# / .NET Code Review

Ground every review in the same standards Microsoft's own teams use to review
each other's PRs, not generic "clean code" folklore. That's why this skill's
reference files are built directly from `dotnet/docs`, `dotnet/runtime`, and
`dotnet/aspnetcore`'s public engineering guidelines — citing "the runtime
naming convention" or "the ASP.NET Core async guideline" carries more weight
with a reviewee than an unsourced opinion, and it keeps the review consistent
across different pieces of code.

## Workflow

1. **Establish scope.** Figure out what's actually being reviewed before
   reading any guidelines:
   - **Diff / PR** — run `git diff` (or read the PR's changed files) and
     review only the changed/added lines plus enough surrounding context to
     judge them fairly. Don't re-review unchanged code that merely appears in
     the diff context.
   - **Single file** — read the whole file; a single file is small enough
     that partial review misses cross-method issues (e.g. a private helper
     three methods down that duplicates logic).
   - **Project / solution** — find the `.sln`/`.csproj` files first to
     understand the project shape, then prioritize: public API surface,
     anything touching I/O or user input, and recently-changed files (`git
     log --stat` if it's a repo) over generated code, designer files, or
     `obj`/`bin` output. Say up front which parts you actually read in depth
     versus skimmed, so the report's scope is honest.

2. **Load the relevant reference files.** Don't load all of them for every
   review — pick what the code actually touches:
   - `references/naming-and-style.md` — naming, layout, comments, `var`,
     namespaces. Load for basically every review.
   - `references/design-principles.md` — SOLID, dependency injection,
     records, pattern matching, API design surface.
   - `references/async-and-performance.md` — async/await, `Task` usage,
     LINQ cost, allocations, boxing, string building, `Span<T>`.
   - `references/reliability-and-safety.md` — exception handling,
     `IDisposable`/`using`, nullable reference types, and security
     (injection, deserialization, secrets).
   - `references/testing.md` — xUnit/NUnit/MSTest conventions, test
     structure, logging patterns, if the change includes tests or logging.

   Each reference file is a checklist with a rule, the rationale, and a
   do/don't example — apply the rule, don't just recite it back.

3. **Review the code against the checklists**, tracking every finding as you
   go with its exact location (`path/to/File.cs:42`), not just a paraphrase
   of the rule it violates. A finding without a location makes the reviewee
   go hunting; that's the number one way a "helpful" review report gets
   ignored.

4. **Classify each finding's severity** before writing the report — this
   determines both the section it lands in and how prominently it's phrased:
   - **Critical** — will cause incorrect behavior, a security hole, data
     loss, or a crash in production (e.g. SQL built via string
     concatenation, an unhandled `async void`, disposing a shared resource
     twice, a race condition).
   - **Major** — not immediately broken but a real liability: a leaked
     `IDisposable`, blocking on async code (`.Result`/`.Wait()`) risking
     deadlock, an overly broad `catch (Exception)` swallowing errors, a
     public API that breaks encapsulation.
   - **Minor** — works correctly but goes against established convention or
     hurts maintainability: wrong casing, a missed `var`/explicit-type call,
     inefficient-but-not-hot-path LINQ, missing `ConfigureAwait` in library
     code.
   - **Nit** — purely stylistic, would be caught by a formatter, not worth
     blocking a PR over: brace style, spacing, comment punctuation.

   When a rule could plausibly land in two buckets, let impact decide: "would
   shipping this as-is hurt a user or the business" pushes it up; "would this
   only bother the next reader of the code" keeps it down.

5. **Write the report as a colored, self-contained HTML file**, using the
   exact structure and inline CSS in `assets/report-template.html` — copy
   it, fill in every placeholder, and duplicate the `<article
   class="finding">` block per finding. This is the default output format:
   a colored report is far easier to scan by severity than a wall of
   markdown, and the template is already dark-mode aware and needs no
   external stylesheet or network access to render correctly from a plain
   double-click. Only fall back to `assets/report-template.md` (plain
   markdown) when the user specifically needs that — e.g. pasting the
   report body directly into a GitHub PR comment, which renders markdown
   but not arbitrary HTML/CSS.

   Every finding needs a one-line fix suggestion, not just a description of
   the problem — "avoid `catch (Exception)`" is a rule, "catch
   `SqlException` here and log the connection string's *absence* of
   credentials, not the exception's default `ToString()`" is a review
   comment. Delete any severity section with zero findings rather than
   leaving an empty one. If the code is genuinely solid in some area, say so
   briefly in the summary — a report that's 100% criticism reads as
   nitpicking even when every individual point is valid.

6. **Save the report** as a `.html` file (e.g. `review-report.html`, or
   `review-<component>.html` for a multi-part review) unless the user asked
   for inline conversation output instead — a report is meant to be shared
   with a team or attached to a PR, so a real file is usually more useful
   than scrollback. If a way to hand the file back to the user is
   available (e.g. sending it directly, or publishing it as a viewable
   page), prefer that over just naming the path, since the whole point of
   the HTML format is that it's meant to be looked at, not read as source.

## Judgment calls worth making explicitly

- **Generated/scaffolded code** (`*.Designer.cs`, `*.g.cs`, migrations) is
  exempt from style nitpicks — don't flag it unless it contains an actual
  bug.
- **Test code** is held to its own conventions (see
  `references/testing.md`), not production-code style rules like avoiding
  magic values — tests are allowed to be repetitive and literal where
  production code shouldn't be.
- **Legacy/unfamiliar codebase**: if the surrounding code consistently
  breaks a convention (e.g. the whole file uses `Hungarian` prefixes), note
  it once as a pattern rather than flagging every instance — churn-inducing
  reviews that fight the existing style wholesale are usually not what's
  wanted for a single PR.
- **Nullable reference types**: only hold code to NRT discipline if the
  project actually has `<Nullable>enable</Nullable>` (check the `.csproj`)
  or the file has `#nullable enable` — don't invent NRT violations for a
  codebase that hasn't opted in.
