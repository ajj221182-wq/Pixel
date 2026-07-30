# Naming, Layout, and Style

Sourced from the official C# Coding Conventions in `dotnet/docs`, and the
internal `dotnet/runtime` coding-style guide the .NET team applies to its own
PRs. Where the two differ slightly (they're written for different
audiences — public docs vs. an internal runtime team), both variants are
noted; flag whichever the codebase under review is already using
consistently, and only raise it as an issue when the codebase is
inconsistent with *itself*.

## Naming

| Element | Convention | Example |
|---|---|---|
| Public types, methods, properties, events, namespaces | `PascalCase` | `class OrderProcessor`, `Task ProcessAsync()` |
| Local variables, method parameters | `camelCase` | `int orderId` |
| Private/internal fields | `_camelCase` (leading underscore) | `private readonly ILogger _logger;` |
| Static private/internal fields | `s_camelCase` | `private static int s_count;` |
| Thread-static fields | `t_camelCase` | `[ThreadStatic] private static int t_current;` |
| Constants (local or field, any accessibility) | `PascalCase` | `const int MaxRetries = 3;` |
| Interfaces | `IPascalCase` | `interface IOrderRepository` |
| Type parameters | `TPascalCase` | `class Repository<TEntity>` |
| Record primary-constructor parameters | `PascalCase` (they become public properties) | `record Point(int X, int Y);` |
| Class/struct primary-constructor parameters | `camelCase` (unless assigned straight to a field, matching normal parameter rules) | `class Service(ILogger logger)` |
| Async methods | Always suffix `Async` (rare grandfathered exceptions only) | `Task<Order> GetOrderAsync(...)` |

Flag: Hungarian-style prefixes (`strName`, `iCount`), abbreviations that
aren't standard (`btn`, `mgr` as a whole identifier), and single-letter
names outside of trivial loop counters or LINQ lambdas.

**Static member access** — call static members through the class name
(`ClassName.StaticMember`), never through an instance. This is a readability
rule: the reader needs to see immediately that no instance state is involved.

**`nameof`** — prefer `nameof(paramName)` over a string literal for anything
that refers to a symbol (argument exceptions, property-changed
notifications, logging a member name). It survives renames; a string literal
silently doesn't.

## Layout

- Four spaces per indent level. No tabs, ever — flag any tab characters
  found in a file, since they usually indicate a stray paste from an editor
  with different settings.
- **Allman brace style**: the opening brace goes on its own new line, not at
  the end of the previous line. This is the .NET-wide convention (contrast
  with the "K&R" style common in C/Java/JS/Go) — flag `if (x) {` on one line.
- One statement, and one declaration, per line. `int a = 1, b = 2;` merges
  two declarations — flag it. `if (x) DoA(); DoB();` is a well-known trap
  precisely because it *looks* like both statements are guarded by the `if`.
- A blank line between method/property definitions; avoid stacks of more
  than one blank line in a row (it's noise, not structure).
- Explicit visibility on every member (`private`, `internal`, `public`,
  `protected`) — never rely on the language default. This makes intent
  explicit rather than implicit, and catches the surprisingly common bug of
  a field or method meant to be `private` sitting at the (wrong) default
  accessibility for its context.
- Visibility modifier is the first keyword; `readonly`/`static` follow it
  (`private static readonly`, not `static private readonly`).
- Avoid a leading `this.` unless required to disambiguate (e.g. inside a
  constructor when a parameter shadows a field).
- Namespace `using` directives go outside the namespace declaration, sorted
  alphabetically with `System.*` first. A `using` placed *inside* a
  namespace block changes how the compiler resolves ambiguous names —
  outside is both the convention and the safer default.
- Prefer file-scoped namespaces (`namespace MySampleCode;`) over the
  brace-block form in any file targeting C# 10+ — it's one less
  indentation level for zero cost.
- Conditional statements: never write a single-line `if` without braces
  when there's any chance of a later line being added underneath it by
  mistake. `dotnet/runtime`'s specific rule: braces are required as soon as
  *any* branch of an `if`/`else if`/`else` chain needs them or spans
  multiple lines; they may be omitted only when *every* branch is a single
  line.

## `var` vs. explicit type

The two source guides differ in strictness — apply whichever the file
already uses, don't force a switch:

- **Public docs (dotnet/docs) rule**: use `var` when the type is obvious from
  the right-hand side (`var stream = new FileStream(...)`); use an explicit
  type when it isn't (`var result = ParseInput(x);` — don't make the reader
  infer the type from a method name). `foreach` loop variables should stay
  explicitly typed since a collection's element type usually isn't visible
  at the call site; LINQ query result variables are the standing exception,
  since anonymous types make an explicit type impossible anyway.
- **dotnet/runtime rule** (stricter, used in the runtime's own source): `var`
  only when the type is *explicitly named on the same line* — via a `new`
  expression or a cast. `var stream = new FileStream(...)` is fine; `var
  stream = OpenStandardInput()` is not, even though the type is still
  "obvious" to someone who knows the API.

Either way, flag `var` used where the right-hand side gives the reader no
type information at all (an opaque method call with a non-descriptive name)
— that's the shared spirit of both rules.

## Comments

- Single-line `//` comments for anything short; avoid block `/* */`
  comments for prose, since they don't get localized in generated docs and
  tend to rot when only part of the block is updated.
- A comment describing code lives on its own line above the code, not
  trailing at the end of a busy line.
- Comment text starts capitalized and ends with a period, with one space
  after `//` — small thing, but it's a reliable signal a codebase has
  consistent tooling/formatting in place.
- Public members (including `protected` members a consumer can call, even
  ones commented "internal use only") get XML doc comments (`///`);
  everything else generally doesn't need them. A comment restating what the
  code already says (`// increment count` above `count++`) is worse than no
  comment — flag it as a nit, since it's noise a future editor has to keep
  in sync with no benefit.

## Strings and collections

- String interpolation (`$"{a} {b}"`) for short concatenations, over `+`
  chains or positional `string.Format`.
- `StringBuilder` for strings built in a loop, especially over many
  iterations — repeated `+=` in a loop is a classic hidden-allocation bug
  (see `references/async-and-performance.md`).
- Raw string literals (`"""..."""`, C# 11+) over verbatim strings (`@"..."`)
  or escape-heavy literals, when the project's language version supports
  them.
- Collection expressions (`[1, 2, 3]`, C# 12+) to initialize arrays, lists,
  and spans, when available — but don't flag their absence in a codebase
  targeting an older C# version.
- Use the language type keywords (`string`, `int`, `bool`) rather than the
  BCL type names (`String`, `Int32`, `Boolean`) — except when calling
  `nameof()` on a static member where only the BCL name resolves.
- Prefer `int` over unsigned integer types unless interop with a native API
  specifically requires them — `uint`/`ulong` in ordinary business logic is
  usually friction for no benefit and a source of accidental underflow bugs.
