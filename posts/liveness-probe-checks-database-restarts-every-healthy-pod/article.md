# Your Liveness Probe Checks the Database. One Failover Restarts Every Healthy Pod.

## How a 90-second SQL failover becomes a 20-minute outage, the two-endpoint fix, and the places the same bug hides afterwards.

![Your Liveness Probe Checks the Database. One Failover Restarts Every Healthy Pod.](https://raw.githubusercontent.com/deeppatel99/curlybrace-autopilot/main/posts/liveness-probe-checks-database-restarts-every-healthy-pod/images/01-cover.png)

It's 2:14 a.m. The database fails over to its replica.

Ninety seconds later it's back, exactly as designed.

Your API is not back. Six pods, all in `CrashLoopBackOff`. Your code has no bug, your nodes are fine, and the database has been healthy for a quarter of an hour.

So who keeps killing the pods?

This is a reconstruction, not a postmortem: no real company, and the timings are illustrative. But the configuration behind it is common, and there's a fair chance it's in your cluster now.

## The symptom: everything died at once

Here is what the on-call engineer sees:

```text
NAME                   READY   STATUS             RESTARTS
api-7c9f6d5b8-2xkqp    0/1     CrashLoopBackOff   7
api-7c9f6d5b8-8mwzt    0/1     CrashLoopBackOff   7
api-7c9f6d5b8-f4j7n    0/1     CrashLoopBackOff   7
api-7c9f6d5b8-k9rvd    0/1     CrashLoopBackOff   7
api-7c9f6d5b8-pl2hs    0/1     CrashLoopBackOff   7
api-7c9f6d5b8-zt6bc    0/1     CrashLoopBackOff   7
```

Look at the last column before you read on. Six pods, the same restart count. Real crashes are rarely that well coordinated.

## Three reasonable guesses, all wrong

**A bad deploy.** `CrashLoopBackOff` usually means the app can't start. But nothing has shipped since the afternoon, and rolling back changes nothing.

**Memory.** Kubernetes kills containers that exceed their memory limit. But the last termination reason isn't `OOMKilled`, and memory was flat.

**The database.** Closest, and the most misleading. The logs are full of SQL errors, so someone checks the database. It's up. It accepts connections. The team moves on.

That third guess names the trigger, but not the killer.

## The clue is in the events, not the logs

`kubectl logs --previous` shows an app that was running and then received a polite request to shut down. No unhandled exception.

`kubectl describe pod` shows who asked:

```text
Warning  Unhealthy  Liveness probe failed: HTTP probe failed with statuscode: 503
Normal   Killing    Container api failed liveness probe, will be restarted
```

If the check hangs instead of failing fast, the event reports a timeout rather than a 503. Same cause.

The app never crashed. **Kubernetes killed it because the app honestly reported that something else was broken.**

## The root cause is two lines that look like good practice

```csharp
builder.Services.AddHealthChecks()
    .AddDbContextCheck<OrdersDb>();

app.MapHealthChecks("/healthz");
```

By default, `MapHealthChecks` runs every registered check, and an `Unhealthy` result returns HTTP 503. Then the manifest points both probes at that one URL, with default timings and no `startupProbe`:

```yaml
livenessProbe:
  httpGet: { path: /healthz, port: 8080 }
readinessProbe:
  httpGet: { path: /healthz, port: 8080 }
```

The trouble is that the two probes ask different questions.

Think of a restaurant whose supplier's truck is late. Readiness asks, "Can we take orders right now?" Liveness asks, "Is the cook conscious?" With one shared endpoint, a late truck gets every cook fired. The replacements arrive, find no ingredients, and are fired too.

![Two probes, two questions](https://raw.githubusercontent.com/deeppatel99/curlybrace-autopilot/main/posts/liveness-probe-checks-database-restarts-every-healthy-pod/images/02-diagram-compare-1.png)

## Why 90 seconds turns into 20 minutes

The [Kubernetes probe defaults](https://kubernetes.io/docs/concepts/workloads/pods/probes/) are a check every 10 seconds, a 1-second timeout and 3 failures in a row. So each pod gets roughly 30 seconds of database trouble before it's killed.

Every replica shares the same database and the same 10-second period. They all fail within about 10 seconds of each other. Your redundancy was real, right up to the moment one shared check removed it.

Then comes the slow part. When containers keep exiting, the kubelet [waits longer before each restart](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/): 10s, 20s, 40s, and so on, capped at 5 minutes by default.

![One failover, minute by minute (illustrative)](https://raw.githubusercontent.com/deeppatel99/curlybrace-autopilot/main/posts/liveness-probe-checks-database-restarts-every-healthy-pod/images/03-table-1.png)

The row at 2:00 is the cruel one. The database is healthy, but six cold pods arrive together, along with every client that was retrying. A connection check that normally takes milliseconds only has to take longer than one second, three times running, to trigger another round.

On its own, the backoff would cost you a few minutes. It reaches 20 when restarted pods keep failing: the first pod back takes the traffic of six, its connection check passes one second, and with no startup probe a slow cold start counts as failure too. Each extra round makes the next wait longer.

Failovers aren't exotic, either. Microsoft says most Azure SQL reconfigurations [finish in less than 60 seconds](https://learn.microsoft.com/en-us/azure/azure-sql/database/troubleshoot-common-connectivity-issues) and tells you to build for them. Thirty seconds of patience isn't enough.

## The fix is almost insultingly simple

Two endpoints. Tag the dependency checks, and let liveness run none of them.

This is a complete `Program.cs`. It requires .NET 8 or later (C# 12), plus the `Microsoft.EntityFrameworkCore.SqlServer` and `Microsoft.Extensions.Diagnostics.HealthChecks.EntityFrameworkCore` packages:

```csharp
using Microsoft.AspNetCore.Diagnostics.HealthChecks;
using Microsoft.EntityFrameworkCore;

var builder = WebApplication.CreateBuilder(args);

builder.Services.AddDbContext<OrdersDb>(options =>
    options.UseSqlServer(builder.Configuration.GetConnectionString("Orders")));

builder.Services.AddHealthChecks()
    .AddDbContextCheck<OrdersDb>(tags: ["ready"]);

var app = builder.Build();

// Runs no checks. If the process can answer, it is alive.
app.MapHealthChecks("/healthz/live", new HealthCheckOptions
{
    Predicate = _ => false
});

// Runs only the checks tagged "ready".
app.MapHealthChecks("/healthz/ready", new HealthCheckOptions
{
    Predicate = check => check.Tags.Contains("ready")
});

app.Run();

public class OrdersDb(DbContextOptions<OrdersDb> options) : DbContext(options);
```

`Predicate = _ => false` looks like a mistake. It isn't: with no checks to run, the result is always `Healthy`, and it's the pattern in [Microsoft's own docs](https://learn.microsoft.com/en-us/aspnet/core/host-and-deploy/health-checks). A 200 still proves the server accepted a request and had a thread to answer it.

Now point each probe at its own path:

```yaml
startupProbe:
  httpGet: { path: /healthz/live, port: 8080 }
  periodSeconds: 2
  failureThreshold: 30   # up to 60s to start
livenessProbe:
  httpGet: { path: /healthz/live, port: 8080 }
  periodSeconds: 10
  timeoutSeconds: 3
  failureThreshold: 6    # about 60s of silence before a restart
readinessProbe:
  httpGet: { path: /healthz/ready, port: 8080 }
  periodSeconds: 5
  timeoutSeconds: 3
  failureThreshold: 3
```

Treat these numbers as a starting point. The principle is that **readiness should be quick to react and liveness slow to anger.** Being unready costs you a few seconds. A restart costs you a warm process.

## Prove it: break the database on purpose

If your test cluster runs its own SQL Server as a deployment, take it away and watch. Check first that it has a persistent volume: without one, scaling to zero loses the `Orders` database, and readiness won't recover until you recreate it.

```bash
kubectl scale deployment/sqlserver --replicas=0
kubectl get pods -w
```

Keep it down for at least three minutes. The new liveness probe takes about 60 seconds to give up, so a shorter test proves nothing.

You want `READY` to fall to `0/1` while `RESTARTS` doesn't move. Bring SQL Server back, and once it accepts connections the pods should return within a probe or two.

Then lock it in with a test, so nobody "simplifies" the endpoints next year. This uses xUnit and `Microsoft.AspNetCore.Mvc.Testing`:

```csharp
using System.Net;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Mvc.Testing;
using Xunit;

public class ProbeTests
{
    [Fact]
    public async Task Dead_database_makes_us_unready_not_dead()
    {
        await using var factory = new WebApplicationFactory<Program>()
            .WithWebHostBuilder(b => b.UseSetting(
                "ConnectionStrings:Orders",
                "Server=127.0.0.1,1;Database=x;User Id=x;Password=x"));

        var client = factory.CreateClient();

        var live = await client.GetAsync("/healthz/live");
        var ready = await client.GetAsync("/healthz/ready");

        Assert.Equal(HttpStatusCode.OK, live.StatusCode);
        Assert.Equal(HttpStatusCode.ServiceUnavailable, ready.StatusCode);
    }
}
```

Nothing should be listening on port 1, so the connection fails. On .NET 8 and 9, add `public partial class Program;` to the end of `Program.cs` so the test project can see it.

## Three ways this will still surprise you

**Your startup code can do the same damage.** If you run migrations or load reference data before `app.Run()`, a dead database makes the process exit by itself. No probe required.

The same goes for background workers. Since .NET 6, an unhandled exception in a `BackgroundService` [stops the whole host by default](https://learn.microsoft.com/en-us/dotnet/core/compatibility/core-libraries/6.0/hosting-exception-handling). One polling loop without a `try/catch` around its query, and a failover takes down every replica again.

**Blocking code brings the database back into liveness.** If requests block threads while waiting on slow SQL, the thread pool can run dry, and then even an empty health check can't answer in time. (I covered that failure in [One Innocent Line (.Result) Froze My Entire API](https://medium.com/@thecurlybrace/one-innocent-line-result-froze-my-entire-api-i-was-blocking-async-without-knowing-it-8be867b6f4fd).) That's another reason for a patient `failureThreshold`.

**EF Core retries apply to the check too.** With the SQL Server provider, the default `DbContext` check goes through EF's execution strategy. If you've turned on `EnableRetryOnFailure`, the check may still be retrying when the probe times out. Even without it, EF Core's SQL Server existence check retries some connection errors itself, so don't assume the check fails fast. That's harmless in readiness. In liveness, it's one more way to get killed.

## The honest part: readiness isn't free either

Move the database check to readiness, and a full database outage still makes every pod unready together. The Service has nowhere to send traffic, so callers get an error from your ingress instead of from your app.

You haven't prevented the outage. You've made it last as long as the database problem, instead of ten times longer.

So be strict about what earns the `ready` tag. If most of your endpoints work without the database, leave it out: keep the pods in rotation and let the affected endpoints fail fast. An optional dependency, such as a recommendations service, should never be able to empty your load balancer.

**And don't copy this rule to Azure App Service unchanged.** Its Health check takes a single path, and Microsoft [recommends that the path does check critical components](https://learn.microsoft.com/en-us/azure/app-service/monitor-instances-health-check) such as your database. The consequences are far gentler: if all instances are unhealthy, none are removed from the load balancer, and an instance is only replaced after an hour of failures. Same words, different trigger finger. (If you're still choosing between the two worlds, I argued [App Service is still the home for most Web APIs](https://medium.com/@thecurlybrace/your-web-api-doesnt-need-container-apps-app-service-is-still-its-home-7d670f8ff26b).)

![Probe Cheat Sheet](https://raw.githubusercontent.com/deeppatel99/curlybrace-autopilot/main/posts/liveness-probe-checks-database-restarts-every-healthy-pod/images/04-revision.png)

> If a restart can't fix it, your liveness probe has no business checking it.

Open your deployment manifest today and compare the two probe paths. If they match, find out what that endpoint checks before your next failover does.

Now the part people argue about: should the database be in your readiness probe at all, or should pods stay in rotation and fail fast? I say include it only when nothing works without it. Tell me where I'm wrong.

**Follow The Curly Brace for more backend war stories — no theory, only scars.**
