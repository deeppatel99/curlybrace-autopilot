# Launch kit

## Headline lab

| # | Pattern | Title | Click pull | Honesty |
|---|---|---|---|---|
| 1 | Stake | Your Liveness Probe Checks the Database. One Failover Restarts Every Healthy Pod. | 9 | 9 |
| 2 | Warning | Stop Checking the Database in Your Kubernetes Liveness Probe | 7 | 10 |
| 3 | Principle | If a Restart Can't Fix It, Your Liveness Probe Shouldn't Check It | 7 | 10 |
| 4 | Challenge | Compare Your Two Kubernetes Probe Paths. If They Match, Treat It as a Bug. | 8 | 9 |
| 5 | Escalation | How a 90-Second Database Failover Becomes a 20-Minute API Outage | 9 | 8 (timings are illustrative) |
| 6 | Reversal | The Database Recovered in 90 Seconds. Kubernetes Kept Killing the Pods. | 9 | 8 (reads like a real incident) |
| 7 | Mystery | Six Pods, the Same Restart Count, and No Bug in the Code | 8 | 8 (same issue) |
| 8 | Numbered | 2 Health Endpoints That Stop a Database Failover From Killing Every Pod | 7 | 8 (the article lists other ways pods can still die) |
| 9 | Numbered | 3 Ways a Dead Database Still Kills Your Pods After You Fix the Probes | 7 | 6 (covers only one section) |
| 10 | Confession | My Code Had No Bug. Kubernetes Killed Every Pod Anyway. | 9 | 3 (the article is a reconstruction, not a personal incident) |

**Pick:** Your Liveness Probe Checks the Database. One Failover Restarts Every Healthy Pod. It names the mistake and the consequence, invites readers to check their own setup, and the article explains both in full.

## Subtitle options

1. How a 90-second SQL failover can become a 20-minute outage, the two-endpoint fix, and the places the same bug hides afterwards.
2. The app never crashed. Kubernetes killed it for honestly reporting that something else was broken.
3. Liveness and readiness ask different questions. Here is the ASP.NET Core setup, the probe YAML and a test that keeps them apart.

## Tags

1. Aspnetcore
2. Software Engineering
3. DevOps
4. Kubernetes
5. Dotnet

**Why:** Aspnetcore is the article's lead tag, Software Engineering and DevOps give it broad reach, and Kubernetes and Dotnet reach the readers most likely to have this exact configuration.

## Where to publish

- **ITNEXT:** the closest fit, with an audience interested in Kubernetes, cloud and platform engineering.
- **Level Up Coding:** a broad developer readership that suits a practical bug hunt with complete code.
- **Stackademic:** a general programming publication that suits the step-by-step fix and the test.

Check each publication's current submission guidelines, and submit to one at a time, starting with ITNEXT. Submit there first; publish on the profile only if none replies in ~48 hours.

## When to publish

Tuesday, 5 January 2027, at 6:30 PM IST / 8:00 AM US Eastern: it avoids the New Year lull and catches the end of the workday in India, the afternoon in Europe and the start of the day on the US East Coast.

## LinkedIn post

The database was down for 90 seconds.
The API was down for 20 minutes.

The code had no bug. The nodes were fine.

So who kept killing the pods?

Kubernetes did, because the liveness probe checked the database.

(This is a reconstructed scenario with illustrative timings, but the configuration behind it is common.)

What happens:

→ With default settings, a pod gets roughly 30 seconds of failed checks before a restart.
→ Every replica shares the database, so they all fail together.
→ Restart backoff grows: 10s, 20s, 40s, up to 5 minutes.
→ Cold pods return to a busy database and can fail again.

The fix is two endpoints:

Liveness: is this process stuck? No dependency checks.
Readiness: can this pod serve traffic now? Only dependencies it can't work without.

The rule I use: if a restart can't fix it, liveness must not check it.

It isn't free. With the database in readiness, a full outage still makes every pod unready. But the outage lasts about as long as the database problem, not many times longer.

Should the database be in your readiness probe at all, or should pods stay in rotation and fail fast?

Link in the first comment.

#dotnet #kubernetes #devops

## X thread

**1/**
Your database fails over and is back in 90 seconds.

Your API stays down for 20 minutes.

No bug in the code. Nothing wrong with the nodes.

The killer is a health check that looks like good practice. (Reconstructed scenario, illustrative timings.)

**2/**
The mistake: liveness and readiness both point at /healthz, and /healthz checks the database.

Readiness asks: can this pod serve traffic now?
Liveness asks: is this process stuck?

A failed liveness check restarts the container. That can't fix a database.

**3/**
Kubernetes defaults: a check every 10s, a 1s timeout, 3 failures in a row.

That's roughly 30 seconds of database trouble before a restart.

Every replica shares the same database, so they all go down together.

**4/**
Then restart backoff takes over: 10s, 20s, 40s, up to 5 minutes.

The database may be healthy again, but cold pods and retrying clients arrive together. If the check takes over 1s three times running, the pods are killed again.

**5/**
The ASP.NET Core fix is two endpoints:

/healthz/live: Predicate = _ => false
/healthz/ready: only checks tagged "ready"

The first looks like a mistake. It isn't. If the process can answer, it's alive.

**6/**
Prove it in a test cluster: take the database away for at least 3 minutes.

READY should drop to 0/1.
RESTARTS should not move.

If you scale down SQL Server, check that it has a persistent volume first.

**7/**
The full write-up has the complete Program.cs, probe YAML, an xUnit test, and three ways this can still catch you after the fix:

[article link]

## Reddit post

**Subreddit:** r/dotnet

**Title:** PSA: if your liveness probe hits a health endpoint with AddDbContextCheck, a DB failover can restart every pod

**Body:**

This setup looks like good practice, but it can turn a short database failover into a much longer outage:

```csharp
builder.Services.AddHealthChecks()
    .AddDbContextCheck<OrdersDb>();

app.MapHealthChecks("/healthz");
```

The problem starts when `livenessProbe` and `readinessProbe` both point at `/healthz`.

By default, `MapHealthChecks` runs every registered check and returns 503 if one is unhealthy. With the default Kubernetes probe settings (10s period, 1s timeout, 3 failures), each pod gets roughly 30 seconds of database trouble before it's restarted. All replicas share the database, so they go down together. Restart backoff can then keep them down after the database has recovered.

The fix is to split the endpoints:

```csharp
builder.Services.AddHealthChecks()
    .AddDbContextCheck<OrdersDb>(tags: ["ready"]);

// Runs no checks. If the process can answer, it is alive.
app.MapHealthChecks("/healthz/live", new HealthCheckOptions
{
    Predicate = _ => false
});

app.MapHealthChecks("/healthz/ready", new HealthCheckOptions
{
    Predicate = check => check.Tags.Contains("ready")
});
```

Then point liveness at `/healthz/live` and readiness at `/healthz/ready`.

A few things that can still catch you:

- Migrations or data loading before `app.Run()` can make the process exit when the database is down.
- Since .NET 6, an unhandled exception in a `BackgroundService` stops the host by default.
- Thread pool starvation can make even an empty health check time out.
- This advice doesn't transfer unchanged to Azure App Service. Its Health check takes a single path, and Microsoft recommends that it covers critical components.

The trade-off is that a full database outage still makes every pod unready if the check is in readiness. My view is that it belongs there only when nothing useful works without the database.

Do you keep the database in readiness, or leave pods in rotation and let the affected endpoints fail fast?

I wrote it up in more detail here: [article link]

*Author reminder (don't post this line): check r/dotnet's current self-promotion rules before posting. If links aren't allowed, post it without the last line.*

## First 48 hours

- [ ] **Reply to every response in the first few hours.** Expect debate about databases in readiness checks, so ask people what still works in their app when the database is down.
- [ ] **Pin the story** to your Medium profile, and check that the title, subtitle, cover and five tags survived any publication edits.
- [ ] **Share in this order:** LinkedIn with the link in the first comment, then the X thread, then Reddit the next day, when you can stay in the comments. If the story is member-only, use the Friend Link.
- [ ] **Cross-link from your newest older article.** If it's one of the two linked in this story, use the natural bridge: thread pool starvation for the `.Result` article, or Health check differences for the App Service article.
- [ ] **Run the break-the-database test and share the result.** Post your own `kubectl get pods -w` output as a follow-up, whatever it shows, and invite readers to compare their two probe paths.