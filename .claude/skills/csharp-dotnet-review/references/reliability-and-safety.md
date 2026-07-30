# Exception Handling, Disposal, Nullability, and Security

## Exception handling

- **Catch specific exception types**, not `catch (Exception)`, unless the
  handler is a genuine last-resort boundary (a top-level request/middleware
  handler, a background job runner) that logs and re-throws or converts to
  a safe response. A narrow `catch (SqlException)` or `catch
  (HttpRequestException)` tells the reader exactly what failure mode is
  being handled; a bare `catch (Exception)` around business logic usually
  means "I don't know what can go wrong here," which is worth questioning
  rather than shipping.
- **Never swallow an exception silently** — a `catch` block that does
  nothing (or only logs at a level nobody monitors) hides real failures
  until they show up as a much more confusing symptom downstream. This is a
  **Critical** finding: it doesn't just risk a bug, it actively destroys the
  evidence needed to diagnose one.
- **Don't use exceptions for expected control flow.** If a "failure" is a
  normal, expected outcome (a lookup that legitimately might not find
  something, user input that might be invalid), prefer a return value
  (`TryGetValue`, a result type, a nullable return) over throwing and
  catching. Exceptions are for exceptional conditions; using them as
  goto-by-another-name has a real perf cost and makes normal-path logic
  harder to follow.
- **`using`/`try-finally`**: if a `try-finally`'s only job in the `finally`
  block is calling `Dispose()`, replace it with a `using` statement (or the
  brace-less `using var x = ...;` form in C# 8+) — it's shorter and it's
  the idiom every other .NET developer expects to see.
- **Preserve the original exception** when re-throwing: `throw;` (bare)
  preserves the original stack trace; `throw ex;` resets it to the
  `catch` block's location, destroying the information about where the
  failure actually originated. Flag `throw ex;` used to "rethrow" as a real
  bug, not a style nit — it actively makes production incident debugging
  harder.
- **Exception messages**: should say what failed and, where safe, why —
  but never include secrets, connection strings, tokens, or full request
  payloads that might contain user PII in a message that could end up in a
  log sink or returned to a client.

## Disposal (`IDisposable`/`IAsyncDisposable`)

- Any type holding an unmanaged resource, a `Stream`, `HttpClient`-adjacent
  handler, `DbConnection`, `SemaphoreSlim`, or similar should be wrapped in
  `using`/`await using` at the point it's created, unless its lifetime is
  legitimately longer than the current scope (e.g. a singleton-scoped
  `HttpClient`, which should come from `IHttpClientFactory` instead of being
  disposed per-call anyway). A created-but-never-disposed `IDisposable` is a
  resource leak — flag it as **Major**, **Critical** if it's something with
  a hard OS-level limit (file handles, socket connections) in a
  high-throughput path.
- A class that itself owns `IDisposable` fields must implement
  `IDisposable` and dispose them — implementing the full dispose pattern
  (`protected virtual void Dispose(bool disposing)` + finalizer) is only
  needed if the class directly holds unmanaged resources or is meant to be
  a safe base class for further disposal-pattern subclassing; for the
  common case of "I hold a couple of disposable fields," a simple
  `public void Dispose() => _field.Dispose();` is enough — flag the
  full boilerplate pattern as unnecessary complexity when nothing in the
  class needs it.
- **Double-dispose / dispose-then-use**: calling a method on an object after
  it's been disposed, or disposing the same object twice from two different
  code paths (e.g. both a `using` block and a manual `finally`), is a
  correctness bug — `ObjectDisposedException` at best, undefined behavior
  with some resource types at worst. Flag as **Critical** when found.
- Don't dispose an object you don't own (e.g. a `Stream` passed in as a
  parameter that the caller expects to keep using) — document (or better,
  make explicit via a wrapper) who owns disposal responsibility for any
  `IDisposable` crossing a method boundary.

## Nullable reference types (NRT)

Only apply this section if the project has opted in
(`<Nullable>enable</Nullable>` in the `.csproj`, or `#nullable enable` at
the top of the file) — see the note in `SKILL.md` about not inventing NRT
violations for codebases that haven't opted in.

- A `!` null-forgiving operator used to silence a warning without an actual
  guarantee the value is non-null is a suppressed bug waiting to happen —
  flag every `!` and check whether the surrounding code actually guarantees
  non-null (a prior `is not null` check, a just-constructed object) or
  whether it's papering over a real gap.
- A parameter/property typed as non-nullable (`string`, not `string?`) that
  the method then immediately null-checks (`if (arg == null) throw ...`)
  signals the type should probably be `string?` with the check documenting
  real behavior, or the check is dead code the NRT system already covers at
  compile time — either way it's worth a comment pointing out the
  mismatch between the type's promise and the code's defensiveness.
- Returning `null` from a method whose return type isn't marked `?` is a
  compiler warning that's easy to accidentally suppress project-wide — if
  the diff introduces a new warning suppression (`#pragma warning disable
  CS8603` or similar) rather than fixing the actual nullability, flag it.

## Security

- **SQL/command injection**: any SQL, shell command, or LDAP/XPath query
  built by concatenating or interpolating user input directly into the
  query string is **Critical**, full stop — `$"SELECT * FROM Users WHERE
  Name = '{name}'"` or `Process.Start("cmd", $"/c {userInput}")`. The fix is
  always parameterization (`SqlCommand.Parameters.Add`, an ORM's
  parameterized query builder, `ProcessStartInfo.ArgumentList`) — never
  "sanitize the string first" as the primary defense.
- **Insecure deserialization**: `BinaryFormatter`, and to a lesser extent
  unrestricted `System.Text.Json`/`Newtonsoft.Json` deserialization into a
  polymorphic/`object`-typed target from an untrusted source, can lead to
  remote code execution. `BinaryFormatter` in particular is obsolete and
  removed/blocked in modern .NET for exactly this reason — flag any use of
  it as **Critical** and recommend `System.Text.Json` with an explicit,
  concrete target type instead.
- **Secrets in source**: connection strings, API keys, and credentials
  hardcoded in `.cs` files, `appsettings.json` (committed, not
  `appsettings.Development.json`-gitignored), or checked-in config are
  **Critical** — these end up in source history permanently even if removed
  later. Point at `IConfiguration`/environment variables/a secrets manager
  (User Secrets locally, Key Vault/Parameter Store in production) instead.
- **Logging sensitive data**: passwords, tokens, full credit-card/SSN-shaped
  values, or entire request bodies logged at `Information` level or above
  (routinely shipped to a log aggregator with broad read access) is a real
  data-exposure risk — flag it even though it "isn't a crash."
- **Missing/weak authorization checks**: an endpoint or handler that
  performs a sensitive action (data mutation, another user's data access)
  gated only by authentication (`[Authorize]`) with no ownership/role check
  against the specific resource being acted on is a common IDOR
  (insecure-direct-object-reference) bug — flag when a diff introduces a
  new endpoint or handler taking an ID parameter and doesn't verify the
  caller actually owns/may access that ID.
- **Cryptography**: `MD5`/`SHA1` used for anything security-relevant
  (password hashing, token generation) rather than a purpose-built KDF
  (`Rfc2898DeriveBytes`/`PBKDF2`, `BCrypt`, `Argon2`) is **Critical** for
  passwords specifically; using them for non-security checksums (detecting
  accidental data corruption, cache keys) is fine and not worth flagging.
  Similarly, `Random`/`System.Random` for anything security-sensitive
  (tokens, password reset codes) should be `RandomNumberGenerator`
  (cryptographically secure) instead — flag the mismatch, don't flag
  `Random` used for genuinely non-security randomness (shuffling a display
  list, jitter on a retry delay).
