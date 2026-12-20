---
title: "I Quit 7 C# Habits in 2026. My Pull Requests Have Never Been Shorter."
subtitle: "A Guid nearly refunded the wrong customer. A client secret expired at 2 a.m. And one new C# 15 keyword deleted a class I'd copied into every project since 2019. Here's what I'm not taking into 2027."
slug: seven-csharp-habits-i-quit-in-2026
format: listicle
tags: [Csharp, Programming, Software Development, Dotnet, Software Engineering]
---

```asset
{"type": "cover", "kicker": "Field Notes", "title": "I Quit 7 C# Habits in 2026. My Pull Requests Have Never Been Shorter.", "subtitle": "A Guid nearly refunded the wrong customer, and one C# 15 keyword deleted a class.", "filename": "Habits2026.cs", "language": "csharp", "code": "- class Result<T> { /* 80 lines */ }\n- Guid orderId, Guid customerId\n- DateTime.Now\n+ union PaymentOutcome(Paid, Declined);\n+ OrderId orderId, CustomerId customerId\n+ TimeProvider clock", "chips": ["Result<T>", "Repositories", "AutoMapper", "Raw Guids", "DateTime.Now", "Client secrets"]}
```
---

At 2:14 a.m. on a Tuesday, our deployment pipeline went red.

Nobody had touched the code. Nobody had touched the pipeline. A client secret that someone created two years earlier had quietly hit its expiry date, and every release to production stopped with a `401`.

The fix took four minutes. Working out *why* took two hours, because the person who created that secret had left the company.

Lying awake afterwards, I realised that the outage wasn't really caused by a secret. It was caused by a **habit**. I had done it that way because I'd always done it that way.

So I went back through everything I shipped in 2026 and asked one uncomfortable question about each habit:

> *Am I doing this because it's right, or because it's familiar?*

Seven habits didn't survive. Each one has a before, an after, and the moment that convinced me.

Habit #4 is the one that nearly cost us real money. Habit #7 is the one that will start arguments in the comments.

---

## Habit 1: Writing my own `Result<T>` class

**Before:** Every project I've started since 2019 had the same file. `Result.cs`. Eighty lines of `IsSuccess`, `Value`, `Error`, implicit operators and a `Match` method. Copied, pasted, slightly different every time.

```csharp
public class Result<T>
{
    public bool IsSuccess { get; }
    public T? Value { get; }
    public string? Error { get; }
    // ...70 more lines you've written too
}
```

The problem was never the eighty lines. The problem was that nothing forced the caller to handle the failure. `result.Value` compiled happily when `IsSuccess` was false.

**After:** C# 15 shipped with .NET 11 on November 10, and it added union types.

```csharp
public record class Paid(string TransactionId);
public record class Declined(string Reason);
public record class FraudHold(Guid CaseId);

public union PaymentOutcome(Paid, Declined, FraudHold);
```

```csharp
string message = outcome switch
{
    Paid p      => $"Paid: {p.TransactionId}",
    Declined d  => $"Declined: {d.Reason}",
    FraudHold f => $"Under review: {f.CaseId}",
};
```

Add a fourth case next month, say `PartiallyRefunded`, and **every `switch` that doesn't handle it lights up as a warning**. The compiler now does the code review I kept forgetting to do.

> **The habit I replaced:** "I'll remember to check `IsSuccess`."
> **The new rule:** If a method has more than one possible outcome, the type should say so.

*I went deeper on this in "The One C# 15 Keyword That Will Delete Your Result<T> Class."*

---

## Habit 2: Wrapping EF Core in a repository "just in case"

**Before:** `IOrderRepository`, `OrderRepository`, `IUnitOfWork`, `UnitOfWork`. Four files to call `_db.Orders.Add(order)`.

The "just in case" was always the same: *in case we change databases.* We never did. Nobody I know ever has.

**After:** The `DbContext` *is* the unit of work. `DbSet<T>` *is* the repository. I query it directly in handlers and put complex queries behind small, named extension methods.

```csharp
public static class OrderQueries
{
    public static IQueryable<Order> AwaitingShipment(this IQueryable<Order> orders) =>
        orders.Where(o => o.Status == OrderStatus.Paid && o.ShippedAt == null);
}

var pending = await db.Orders.AwaitingShipment().ToListAsync(ct);
```

What surprised me most was the tests. With the repository gone, I couldn't mock the database any more, so I started testing against a real one (Testcontainers + SQL Server). Those tests caught bugs the mocks had been politely hiding for years.

> **The new rule:** Don't abstract what you have no plan to replace.

*Full story, and the 21-comment argument it started: "I Deleted the Repository Pattern From Our Codebase. Here's What Happened."*

---

## Habit 3: Installing AutoMapper and MediatR on day one

**Before:** `dotnet new webapi`, then immediately `dotnet add package AutoMapper` and `dotnet add package MediatR`. Muscle memory.

Then, in 2025, both libraries moved to commercial licences for larger companies. Suddenly, a package I'd added without thinking needed a budget conversation with finance.

That forced the real question: *what were they actually giving me?*

**After:** For mapping, I write it by hand. It's boring, which is exactly the point: when a property gets renamed, the compiler tells me instead of a runtime exception in production.

```csharp
public static OrderDto ToDto(this Order o) =>
    new(o.Id, o.CustomerName, o.Total, o.Status.ToString());
```

If a project truly has hundreds of mappings, a source generator like Mapperly does the same thing at compile time, with no reflection and no surprises.

For MediatR, most of my "handlers" were one class calling one method. A plain service injected into a Minimal API endpoint does the same job with one fewer jump when you press F12.

> **The new rule:** Every dependency is a decision. "Everyone uses it" isn't a reason.

---

## Habit 4: Passing raw `Guid`s around as IDs

This is the one that nearly cost real money.

**Before:**

```csharp
public Task RefundAsync(Guid orderId, Guid customerId, decimal amount);
```

Spot the bug in the call site:

```csharp
await payments.RefundAsync(customer.Id, order.Id, 49.99m);
```

It compiles. It passes code review, because both arguments are `Guid` and both look right. In our case it reached staging before a tester noticed refunds were looking up orders that didn't exist.

If that lookup had matched, it would have refunded the wrong thing.

**After:** Strongly typed IDs. A `readonly record struct` costs almost nothing at runtime.

```csharp
public readonly record struct OrderId(Guid Value);
public readonly record struct CustomerId(Guid Value);

public Task RefundAsync(OrderId orderId, CustomerId customerId, decimal amount);
```

Now the swapped call is a **compile error**, not a production incident.

> **The new rule:** If two values must never be swapped, they must never share a type.

*How to wire these into EF Core and JSON: "Your OrderId Is Just a Guid. Nothing Stops You Passing a CustomerId."*

---

**Quick pause.** Without scrolling back up, how many of the first four habits are in your current codebase right now?

If the answer is "all four", you're in good company. It was four for me in January too. Keep going, because the next three are less obvious.

---

## Habit 5: Calling `DateTime.Now` in business logic

**Before:**

```csharp
public bool IsTrialExpired(User user) =>
    DateTime.Now > user.TrialStartedAt.AddDays(14);
```

How do you test day 13 versus day 15? You don't. You write a test that passes today and fails on a leap year, or on a build server in a different time zone. (Ask me how I know.)

**After:** `TimeProvider`, built into .NET since version 8.

```csharp
public class TrialService(TimeProvider clock)
{
    public bool IsTrialExpired(User user) =>
        clock.GetUtcNow() > user.TrialStartedAt.AddDays(14);
}
```

```csharp
var clock = new FakeTimeProvider();
clock.SetUtcNow(new DateTimeOffset(2026, 3, 1, 0, 0, 0, TimeSpan.Zero));
clock.Advance(TimeSpan.FromDays(15));
```

Time is now an input, like any other dependency. Tests that used to be flaky are now boring.

> **The new rule:** Time is a dependency. Inject it.

---

## Habit 6: Creating client secrets for pipelines

Back to that 2:14 a.m. outage.

**Before:** Create an app registration, generate a client secret, paste it into the pipeline's variables, set a calendar reminder to rotate it, then ignore the calendar reminder.

**After:** Workload identity federation (OIDC). Azure DevOps and GitHub Actions request a short-lived token for each run. **There is no secret to store, leak or forget.**

```yaml
- uses: azure/login@v2
  with:
    client-id: ${{ vars.AZURE_CLIENT_ID }}
    tenant-id: ${{ vars.AZURE_TENANT_ID }}
    subscription-id: ${{ vars.AZURE_SUBSCRIPTION_ID }}
```

Notice what's missing: `client-secret`.

> **The new rule:** The safest secret is the one that doesn't exist.

*Step-by-step migration: "Your Pipeline's Client Secret Will Expire. Workload Identity Federation Deletes It."*

---

## Habit 7: Ignoring `CancellationToken`

Here's the one that starts arguments.

**Before:**

```csharp
app.MapGet("/reports/{id}", async (int id, ReportService svc) =>
    await svc.BuildAsync(id));
```

A user opens a heavy report, gets bored and closes the tab. The browser is gone. Your API doesn't care. It runs the 40-second query anyway, holds a database connection the whole time and then writes the result into the void.

Multiply that by everyone who hits refresh three times when a page is slow.

**After:** ASP.NET Core already gives you a token that fires when the client disconnects. You just have to pass it all the way down.

```csharp
app.MapGet("/reports/{id}", async (int id, ReportService svc, CancellationToken ct) =>
    await svc.BuildAsync(id, ct));
```

```csharp
public async Task<Report> BuildAsync(int id, CancellationToken ct)
{
    var rows = await db.Sales.Where(s => s.ReportId == id).ToListAsync(ct);
    // ...
}
```

"But cancellation makes the code noisier!" Yes, by one parameter. Compare that to a database pegged at 100% by queries nobody is waiting for.

> **The new rule:** If a method is `async` and does I/O, it takes a `CancellationToken`. No exceptions.

*What actually happens when the tab closes: "Your User Closed the Tab. Your API Kept Working for 40 Seconds Anyway."*

---

## The 2026 scorecard

```asset
{"type": "scorecard", "title": "The 2026 scorecard", "subtitle": "Every change moved a mistake from runtime to your own laptop.", "headers": ["Quit", "Replaced with", "Win"], "rows": [{"before": "Result<T> class", "after": "C# 15 union types", "win": "Compile-time"}, {"before": "Repository over EF Core", "after": "DbContext + query extensions", "win": "Fewer files"}, {"before": "AutoMapper / MediatR by default", "after": "Hand mapping, plain services", "win": "No licence surprise"}, {"before": "Raw Guid IDs", "after": "Strongly typed IDs", "win": "Compile-time"}, {"before": "DateTime.Now", "after": "TimeProvider", "win": "Testable"}, {"before": "Pipeline client secrets", "after": "Workload identity (OIDC)", "win": "Nothing to leak"}, {"before": "No CancellationToken", "after": "Pass ct all the way down", "win": "Less wasted load"}]}
```

Here's what I noticed when I put all seven side by side. Not one of these changes made the code more clever. Every single one made it **more boring**: fewer files, fewer packages, fewer secrets, fewer surprises.

And almost every one moved a mistake from **runtime** (a 2 a.m. page, a wrong refund, a flaky test) to **compile time** (a red squiggle on your own laptop).

That's the real lesson of 2026 for me:

> **Good habits don't make you faster at writing code. They make you slower at shipping bugs.**

---

## Your 60-second revision sheet

```asset
{"type": "revision", "title": "60-Second Revision", "points": [{"term": "Unions", "line": "More than one outcome? The type should say so."}, {"term": "Repositories", "line": "Don't abstract what you have no plan to replace."}, {"term": "Dependencies", "line": "Every package is a decision."}, {"term": "Typed IDs", "line": "Values that must never be swapped never share a type."}, {"term": "TimeProvider", "line": "Time is a dependency. Inject it."}, {"term": "OIDC", "line": "The safest secret is the one that doesn't exist."}, {"term": "CancellationToken", "line": "async + I/O = takes a token."}]}
```

---

## Check yourself

Answer these without scrolling up:

1. What does the compiler do when you add a new case to a C# 15 `union` and forget a `switch`?
2. Why did testing get *better* after removing the repository layer?
3. What does `RefundAsync(customer.Id, order.Id, ...)` look like with strongly typed IDs?
4. Which built-in .NET type replaces `DateTime.Now` in testable code?
5. Which line is missing from the GitHub Actions login step, and why is that the whole point?

*(If you got all five, you're ahead of most senior developers I've interviewed this year.)*

---

## Coming next

Seven habits I quit is only half of the story. Next week: **the 5 habits I'm starting in 2027**, including one .NET 11 feature I think almost everyone is ignoring.

Follow **The Curly Brace** so you don't miss it.

---

**Which one would you add to this list? Drop it in the responses — the best ones go into a follow-up, with credit.**
