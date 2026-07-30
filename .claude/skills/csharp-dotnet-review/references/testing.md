# Testing and Logging Conventions

Sourced from ASP.NET Core's public engineering guidelines, which is one of
the few large .NET codebases with a written-down, enforced testing
convention rather than an implicit house style.

## Test project and naming structure

- Unit test assemblies: `<AssemblyUnderTest>.Tests`. Functional/integration
  test assemblies: `<AssemblyUnderTest>.FunctionalTests`. If a diff adds a
  new test project, check it follows this split rather than dumping both
  kinds of test into one project — functional tests are typically slower
  and less parallelizable, and keeping them separate lets a CI pipeline
  run fast unit tests on every push and reserve functional tests for less
  frequent runs.
- Test classes: named `<ClassUnderTest>Test`, in the same namespace as the
  class under test — this is what makes "find the tests for this class"
  a mechanical lookup instead of a search.
- Test methods: name describes what's being tested, under what condition,
  and the expected outcome. Both `PascalCase` (`GetOrder_WhenNotFound_ReturnsNull`)
  and underscore-separated forms are acceptable — consistency within the
  file/project matters more than which of the two forms is chosen. Flag a
  test named `Test1`, `GetOrderTest`, or similar that gives no hint what
  scenario it covers — when it fails in CI, the name is the first (and
  sometimes only) thing a reader sees.

## Structure: Arrange-Act-Assert

Every test should read as three stages, and it's fine (encouraged, even) to
mark them with `// Arrange` / `// Act` / `// Assert` comments:

```csharp
[Fact]
public void CalculateTotal_WithDiscount_AppliesPercentageOff()
{
    // Arrange
    var order = new Order(subtotal: 100m);
    var calculator = new TotalCalculator();

    // Act
    var total = calculator.Calculate(order, discountPercent: 10);

    // Assert
    Assert.Equal(90m, total);
}
```

- **The Act stage should be exactly one statement** — a single method call.
  If getting to that call requires several steps, those steps belong in
  Arrange. A test with logic (loops, conditionals, multiple calls) spread
  across Act is hard to tell apart from what it's actually testing versus
  incidental setup — flag it and suggest moving setup into Arrange or a
  shared helper/fixture.
- Prefer the test framework's specific assertion methods over generic ones:
  `Assert.Equal(expected, actual)` over asserting a boolean comparison
  yourself, collection-specific assertions (`Assert.Contains`,
  `Assert.Single`) over manually looping and asserting inside the loop.
  Specific assertions produce a useful failure message ("expected 5 but got
  3") automatically; a manual `Assert.True(list.Count == 5)` just says
  "expected True, got False" and forces someone to go add a debugger to
  find out why.
- **Exception assertions**: assert both the exception type and (where the
  message is part of the contract, not an implementation detail) the
  message content — `Assert.Throws<ArgumentException>(...)` alone can pass
  even if the exception is thrown from the wrong line/reason inside the
  method under test.
- **No shared mutable state between tests.** Unit test assemblies are
  expected to run in parallel by default; a test that depends on
  execution order, a shared static field mutated by another test, or a
  fixed external resource (a specific file path, a hardcoded port) will be
  flaky under parallel execution. If a test is marked to disable
  parallelization, that's a signal something is wrong with the test's
  isolation, not a fix for it — the guidance explicitly favors
  investigating the root cause over disabling parallel execution.

## Framework-specific notes

The AAA structure and naming conventions above apply the same way whether
the project uses xUnit, NUnit, or MSTest — flag whichever specific-assertion
equivalent applies to the framework actually in use:

| Concern | xUnit | NUnit | MSTest |
|---|---|---|---|
| Test attribute | `[Fact]` / `[Theory]` | `[Test]` / `[TestCase]` | `[TestMethod]` / `[DataRow]` |
| Setup per-test | constructor | `[SetUp]` | `[TestInitialize]` |
| Teardown | `IDisposable.Dispose` | `[TearDown]` | `[TestCleanup]` |
| Assertion style | `Assert.Equal(expected, actual)` | `Assert.That(actual, Is.EqualTo(expected))` | `Assert.AreEqual(expected, actual)` |

Don't flag a project's choice of framework itself — that's an established
project decision, not a review point — but do flag inconsistent mixing of
two frameworks' idioms within the same test project (e.g. NUnit's
`Assert.That` constraint style suddenly appearing in an otherwise
xUnit-`Assert.Equal` codebase).

## Logging conventions (relevant when a diff touches logging)

- Structured logging only — **never** build a log message with string
  interpolation (`_logger.LogInformation($"Order {id} failed")`). Use the
  template form with named placeholders
  (`_logger.LogInformation("Order {OrderId} failed", id)`) so the
  parameters stay queryable as structured fields in whatever log sink
  consumes them, rather than being baked into an opaque message string.
  This is a common regression to flag — interpolation compiles fine and
  looks identical in a console, so it's easy to introduce without noticing.
- Placeholder names in templates use `PascalCasedCompoundWord` form
  (`{OrderId}`, not `{orderId}` or `{id}`) for consistency across a
  codebase's log queries.
- Give each distinct log call site a stable `EventId` (numeric ID plus a
  matching name) rather than relying on the message text to distinguish log
  events later — this is what lets a log sink filter/alert on a specific
  event reliably even if the message wording changes later.
- High-frequency log call sites (anything in a hot request path) should use
  a pre-compiled `LoggerMessage.Define`/`[LoggerMessage]`-source-generated
  delegate rather than calling `_logger.LogInformation(...)` directly each
  time — the direct call re-parses the message template on every
  invocation, which adds up in a hot path. Flag this as a performance
  finding, not a correctness one, and only in code that's actually
  high-frequency (a per-request/per-item log call), not one-off
  startup/error logging.
