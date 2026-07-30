# Design, SOLID, and API Surface

## SOLID, applied to real C# review (not textbook definitions)

Don't cite "violates SRP" as a finding on its own — that's a label, not a
review comment. Tie it to a concrete consequence:

- **Single Responsibility** — a class doing two unrelated jobs (say, an
  `OrderService` that both computes pricing *and* sends emails) is a finding
  when it means: the class needs a mail-server dependency to unit-test
  pricing logic, or a change to email templates now risks pricing bugs. If
  neither consequence is present, it's a nit at most, not a major finding.
- **Open/Closed** — flag long `switch`/`if-else` chains on a type discriminant
  (`if (shape is Circle) ... else if (shape is Square) ...`) that will need a
  new branch every time a new case is added, *especially* if the same chain
  is duplicated in more than one place. A single well-contained `switch` in
  one place is often fine and simpler than a premature abstraction — don't
  demand a strategy-pattern rewrite for a two-case switch.
- **Liskov Substitution** — a derived class that throws
  `NotSupportedException` from a method the base class/interface promises to
  support, or that narrows a parameter's accepted values, breaks callers
  that only know the base type. This is a real (often Major/Critical)
  finding, not a style nit — it's a correctness trap for every future caller.
- **Interface Segregation** — a consumer forced to implement several methods
  it never uses (typically returning `NotImplementedException`) signals the
  interface should be split. Only worth flagging when it's actually causing
  dead/stub implementations in the diff under review, not as a hypothetical.
- **Dependency Inversion** — a class `new`-ing up its own concrete
  dependencies (a repository, an HTTP client, a clock) instead of receiving
  them makes the class untestable without a real database/network/wall
  clock. Flag `new SqlConnection(...)` or `DateTime.Now` buried in business
  logic; both are near-universal test-pain generators.

## Dependency Injection conventions (ASP.NET Core / generic host style)

- Constructor injection is the default; only reach for property injection or
  a service locator (`IServiceProvider.GetService`) when constructor
  injection is genuinely impossible (e.g. a type instantiated by a
  framework outside DI's control).
- Match a dependency's registered lifetime to how it's used: a `Scoped`
  service (e.g. anything holding a `DbContext`) must never be injected into
  a `Singleton` — this is a well-known "captive dependency" bug where the
  scoped instance lives forever and starts serving stale/shared state across
  requests. Flag any `Singleton` class with a `Scoped` or `Transient`
  constructor dependency unless it's resolved lazily via
  `IServiceScopeFactory`.
- Prefer constructors that take interfaces (`IOrderRepository`) over
  concrete classes (`SqlOrderRepository`) — this is what actually enables
  swapping implementations and mocking in tests; injecting a concrete class
  gets most of DI's registration/lifetime benefits but none of its testing
  benefits.
- Primary constructors (C# 12+) are fine for DI-heavy classes with several
  injected dependencies and no other constructor logic; if the constructor
  body needs validation or setup beyond assignment, a traditional
  constructor is clearer.

## Records and pattern matching

- Use a `record`/`record struct` for a type whose identity is its data
  (value equality, typically immutable) — a DTO, a value object, a message.
  Keep `class` for a type with identity beyond its field values or with
  significant mutable behavior. Flag a hand-rolled `Equals`/`GetHashCode`
  override on a plain-data class where a `record` would give this for free
  with less code to get wrong.
- Prefer pattern matching (`is`, `switch` expressions, property patterns)
  over chains of type-checks and casts:
  ```csharp
  // Avoid
  if (shape is Circle) { var c = (Circle)shape; ... }
  // Prefer
  if (shape is Circle c) { ... }
  ```
  A `switch` expression that must handle every case of a closed hierarchy
  (a sealed base class or enum) is also a good spot to flag a missing
  `default`/discard arm if the code relies on the compiler's exhaustiveness
  warning rather than handling it explicitly — silently falling through is
  a common source of "it worked until we added a new case" bugs.
- `with` expressions for non-destructive mutation of a record
  (`var moved = point with { X = point.X + 1 };`) over manually
  constructing a new instance field-by-field.

## API design surface (relevant to any public class/method in a review)

- **Complete words, not abbreviations**, in public namespaces, types,
  members, and parameter names — `Reference` not `Ref`, `Object` not `Obj`.
  Fine to abbreviate in `private`/local scope where the reader is always
  looking at the whole method at once.
- **Extension methods**: use them only where a plain static method wouldn't
  do (typically to enable a fluent/chainable call on a type you don't own),
  and namespace the extension class by what it *does*, not by what type it
  extends. A `<Target><Feature>Extensions` or `<Feature>Extensions` naming
  pattern is standard; an extension method silently shadowing/hijacking a
  common name (`ToString`, `Equals`-like semantics) is a footgun worth
  flagging regardless of naming.
- **Doc comments** are for public API only — writing full XML doc comments
  on every private helper is wasted ceremony; skipping them entirely on a
  public method that ships in a NuGet package is a real gap, since consumers
  never see the source, only IntelliSense.
- **Breaking changes**: changing a public method's signature, removing a
  public member, or changing observable behavior of a public API is only
  acceptable in a major version bump. If a PR needs to change a public API,
  the safe path is: add the new API, mark the old one `[Obsolete("message
  pointing at the replacement")]`, and file a follow-up to remove it in the
  next major version — flag a direct breaking edit to a public signature as
  at least Major, more if the project ships a public NuGet package with
  external consumers.
