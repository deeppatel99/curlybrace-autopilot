# Your Trace Dies at the Service Bus. OpenTelemetry Isn't Broken. Propagation Is.

## Why Application Insights shows one failed order as two unrelated traces, the experimental flag behind half of it, and the async hops no auto-instrumentation will ever see.

![Your Trace Dies at the Service Bus. OpenTelemetry Isn't Broken. Propagation Is.](https://raw.githubusercontent.com/deeppatel99/curlybrace-autopilot/main/posts/your-trace-dies-at-the-service-bus-opentelemetry-isnt-broken-propagation-is/images/01-cover.png)

It's 10:40 on a Tuesday. Support forwards you order 88213: paid, never fulfilled.

You open Application Insights and find the request. `POST /orders`, 201 Created, 140 ms. The end-to-end transaction view shows the SQL insert, then the Service Bus send. Then nothing.

The fulfilment worker did fail. You can see the exception. It sits in a completely different trace, with its own operation ID, and no parent.

One order. Two strangers.

This is a reconstruction of how this failure usually plays out. The question it answers: **why does a trace stop at the queue, and who is actually responsible for carrying it across?**

## The guesses that made sense

**Guess one: sampling.** The Azure Monitor OpenTelemetry Distro defaults to rate-limited sampling at up to 5 traces per second. That's according to the 1.6.0 [distro readme](https://learn.microsoft.com/en-us/dotnet/api/overview/azure/monitor.opentelemetry.aspnetcore-readme), so check the changelog for your version. If one half of the trace gets dropped, you'd see a trace that stops at the send. That's a reasonable guess, but it doesn't explain this case. The worker's half wasn't missing. It was there, under a different operation ID. Sampling loses telemetry. It doesn't re-parent it.

**Guess two: two Application Insights resources.** If the worker reports to a different resource, the transaction view can come up short. You check both connection strings. They're the same.

**Guess three: Service Bus drops custom headers.** This one is worth checking rather than arguing about. You open Service Bus Explorer in the portal, peek a message on the queue and expand its application properties.

## The clue was sitting on the message

```json
{
  "Diagnostic-Id": "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
}
```

That's a W3C `traceparent`: version, trace ID, parent span ID, flags. The trace ID matches the API request's operation ID.

So the producer did its job, and Service Bus delivered the context intact. **The consumer received the trace context and ignored it.**

Think of it like checked luggage on a connecting flight. The tag on the bag says which passenger it belongs to, and the tag survives the hub. But if the handlers at the destination never read tags, the bag still arrives. It just arrives as nobody's bag.

![Where the trace context goes](https://raw.githubusercontent.com/deeppatel99/curlybrace-autopilot/main/posts/your-trace-dies-at-the-service-bus-opentelemetry-isnt-broken-propagation-is/images/02-gif-flow-1.gif)

## Root cause one: the messaging tracing switch is off by default

Here's the part almost nobody expects. Azure SDK tracing for **messaging** libraries is still experimental. The Azure Core diagnostics guide says so directly: tracing support in `Azure.Messaging.ServiceBus` and `Azure.Messaging.EventHubs` "remains experimental" ([Azure.Core diagnostics](https://github.com/Azure/azure-sdk-for-net/blob/main/sdk/core/Azure.Core/samples/Diagnostics.md)). The distro readme lists Azure SDK tracing as something you opt into with the experimental flag. Until you set it, the Service Bus processor emits no spans.

That explains why the producer still stamped the header. The SDK writes `Diagnostic-Id` from whatever `Activity.Current` is at send time. Inside an ASP.NET Core request, that's the request span, so the flag doesn't matter on that side.

The consumer is where it bites. `ServiceBusProcessor` only creates its `ProcessMessage` span, parented to the message, when its tracing is enabled. With the flag off there's no span, so `Activity.Current` is null inside your handler. Every database call and HTTP call then starts a fresh trace.

This often shows up right after moving from the classic Application Insights SDK to the OpenTelemetry distro. Microsoft's [Service Bus tracing guide](https://learn.microsoft.com/azure/service-bus-messaging/service-bus-end-to-end-tracing) describes the classic SDK tracking and correlating processor messages automatically. The OpenTelemetry path needs you to opt in.

### The first fix: one switch and one source, on each side

The API uses the ASP.NET Core distro:

```csharp
using Azure.Monitor.OpenTelemetry.AspNetCore;
using OpenTelemetry.Trace;

AppContext.SetSwitch("Azure.Experimental.EnableActivitySource", true);

var builder = WebApplication.CreateBuilder(args);

builder.Services.AddOpenTelemetry().UseAzureMonitor();
builder.Services.ConfigureOpenTelemetryTracerProvider(tracing => tracing
    .AddSource("Azure.Messaging.ServiceBus.*")
    .AddSource("Orders.*"));
```

The fulfilment worker is a Worker Service on the generic host, so it shouldn't pull in the ASP.NET Core distro. Wire the Azure Monitor exporter directly, with the same switch and sources:

```csharp
using Azure.Monitor.OpenTelemetry.Exporter;
using OpenTelemetry.Resources;
using OpenTelemetry.Trace;

AppContext.SetSwitch("Azure.Experimental.EnableActivitySource", true);

var builder = Host.CreateApplicationBuilder(args);

builder.Services.AddOpenTelemetry()
    .ConfigureResource(r => r.AddService("orders-worker"))
    .WithTracing(tracing => tracing
        .AddSource("Azure.Messaging.ServiceBus.*")
        .AddSource("Orders.*")
        .AddSqlClientInstrumentation()
        .AddHttpClientInstrumentation()
        .AddAzureMonitorTraceExporter());
```

That needs the `Azure.Monitor.OpenTelemetry.Exporter`, `OpenTelemetry.Extensions.Hosting`, `OpenTelemetry.Instrumentation.SqlClient` and `OpenTelemetry.Instrumentation.Http` packages.

On both sides, set the switch before any Service Bus client exists. You can also set the `AZURE_EXPERIMENTAL_ENABLE_ACTIVITY_SOURCE` environment variable to `true`, or add a `RuntimeHostConfigurationOption` in the project file. The distro readme documents all three. Listing the Service Bus sources explicitly costs nothing and doesn't depend on what the distro happens to add.

Verification is simple: place a new order and open its transaction view. The worker's `ProcessMessage` span now sits under the send, and the handler's SQL calls sit under that.

Most orders now joined up. Order 88213 still didn't.

## Root cause two: the outbox carried someone else's context

Order 88213 wasn't published from the request. It went through the transactional outbox. The request writes the event to an outbox table in the same transaction as the order, and a background dispatcher sends it later. (If you're not using one, [the dual-write bug](https://medium.com/@thecurlybrace/your-system-is-quietly-losing-data-right-now-the-dual-write-bug-explained-ecbf4f5d592b) is why you probably should.)

Now go back to that rule: the SDK stamps whatever `Activity.Current` is **at send time**. In the dispatcher, that isn't the request. It's either nothing, or the dispatcher's own polling span. If each poll cycle runs inside an activity, every message in the batch inherits the same trace. You get one "transaction" holding fifty unrelated orders, which is arguably worse than no trace at all.

No auto-instrumentation can fix this. The context it would need was gone the moment the HTTP request ended. The only place it still exists is the place you choose to save it.

### The second fix: store the traceparent with the row

Capture the context in the request, next to the data:

```csharp
using System.Diagnostics;
using System.Text.Json;

public sealed class OutboxMessage
{
    public Guid Id { get; init; } = Guid.NewGuid();
    public required string Body { get; init; }
    public string? TraceParent { get; init; }
    public string? TraceState { get; init; }

    public static OutboxMessage For<T>(T evt) => new()
    {
        Body = JsonSerializer.Serialize(evt),
        TraceParent = Activity.Current?.Id,
        TraceState = Activity.Current?.TraceStateString
    };
}
```

`Activity.Id` is in W3C format by default since .NET 5, so it's a valid `traceparent` as it stands.

Then restore it when publishing:

```csharp
using System.Diagnostics;
using Azure.Messaging.ServiceBus;

public static class OutboxPublisher
{
    private static readonly ActivitySource Source = new("Orders.Outbox");

    public static async Task PublishAsync(
        ServiceBusSender sender, OutboxMessage row, CancellationToken ct)
    {
        if (!ActivityContext.TryParse(row.TraceParent, row.TraceState, out var origin))
        {
            Activity.Current = null;
        }

        using var activity = Source.StartActivity(
            "outbox publish", ActivityKind.Producer, origin);

        var message = new ServiceBusMessage(row.Body);
        var traceParent = activity?.Id ?? row.TraceParent;
        if (traceParent is not null)
        {
            message.ApplicationProperties["traceparent"] = traceParent;
            message.ApplicationProperties["Diagnostic-Id"] = traceParent;
        }

        var traceState = activity?.TraceStateString ?? row.TraceState;
        if (traceState is not null)
        {
            message.ApplicationProperties["tracestate"] = traceState;
        }

        await sender.SendMessageAsync(message, ct);
    }
}
```

Why clear `Activity.Current`? Rows written before this deploy, or by code outside a request, have no `traceparent`. Without a parsed origin, `StartActivity` falls back to `Activity.Current` as the parent. That's the poll span, and it brings the fifty-orders trace right back. Clearing it makes those messages honest roots. Because `PublishAsync` is async, the change only applies inside this call.

Why write both keys? With the flag on, the SDK's consumer side prefers `traceparent`. Otherwise it falls back to `Diagnostic-Id`. The SDK also only stamps a message that carries neither key, so your value wins. You can check that in [`MessagingClientDiagnostics`](https://github.com/Azure/azure-sdk-for-net/blob/main/sdk/core/Azure.Core/src/Shared/MessagingClientDiagnostics.cs). The publish span now appears in the original request's trace, even if it runs two seconds later.

### If you don't use the processor, extract it yourself

Do you run a manual `ServiceBusReceiver` loop, or want a span you control regardless of an experimental flag? Then read the context yourself:

```csharp
using System.Diagnostics;
using Azure.Messaging.ServiceBus;

public static class MessageTrace
{
    public static ActivityContext ParentOf(ServiceBusReceivedMessage message)
    {
        var props = message.ApplicationProperties;
        var traceParent = props.GetValueOrDefault("traceparent") as string
            ?? props.GetValueOrDefault("Diagnostic-Id") as string;
        var traceState = props.GetValueOrDefault("tracestate") as string;

        return ActivityContext.TryParse(traceParent, traceState, out var ctx) ? ctx : default;
    }
}
```

Start an `ActivityKind.Consumer` activity with that parent around your handler. Pick one approach per consumer, though. If the SDK's processor span is already on, your own span just becomes a child of it. That isn't wrong, but it's noise.

## My position: own the contract, not the plumbing

Auto-instrumentation works well on synchronous hops: HTTP in, SQL out, HTTP out. Every async boundary is different. A queue, an outbox, a scheduled message or a batch is a point where the code that has the context and the code that needs it don't run at the same time. A library can't guess what you meant across that gap.

So treat trace context like any other field your system promises to carry. Decide which keys you write. Decide where the context is captured. Test that it survives. Let the SDK do the stamping where it can, but don't make an experimental switch the only thing between you and a blind incident.

## The ways it will still surprise you

![Where trace context dies on async hops](https://raw.githubusercontent.com/deeppatel99/curlybrace-autopilot/main/posts/your-trace-dies-at-the-service-bus-opentelemetry-isnt-broken-propagation-is/images/03-table-1.png)

One of those needs a sentence.

**Re-publishing:** if a consumer copies `ApplicationProperties` from a received message onto a new one, the SDK sees an existing `Diagnostic-Id` and leaves it alone. The new message then points at the original producer, not at the consumer that sent it. Strip the trace keys when you copy.

## When you shouldn't stitch the trace

Owning the contract doesn't mean parenting everything. A batch or fan-out consumer handles messages from many producers, and a span can only have one parent, so give it an `ActivityLink` to each message's context instead. The same goes for a message that sat for hours: "related to" is true, while "caused by, 6 hours later, inside one trace" makes every duration chart lie. Timer-driven jobs have no upstream at all, and starting their own trace is correct. And if your team can't accept span names and attributes that may change between SDK versions, keep the experimental switch out of anything your dashboards and alerts depend on, and stitch the hops you care about with your own `Orders.*` spans.

## Catch it before support does

A unit test makes the outbox contract explicit:

```csharp
using System.Diagnostics;
using Xunit;

public class OutboxTraceTests
{
    [Fact]
    public void Outbox_row_captures_the_current_trace()
    {
        using var request = new Activity("POST /orders").Start();

        var row = OutboxMessage.For(new { OrderId = 88213 });

        Assert.Equal(request.Id, row.TraceParent);
    }
}
```

In production, look for orphans. Don't query `requests` alone. With the flag off, the worker never creates a processing span, so nothing it does lands in `requests`. Its SQL calls arrive as root `dependencies`, and the exception hangs off those. A `requests`-only query returns zero in exactly the state you're trying to catch. This one counts the worker's operations, from any table, whose trace never touched the API:

```kusto
union requests, dependencies, exceptions
| where timestamp > ago(1h) and cloud_RoleName == "orders-worker"
| distinct operation_Id
| join kind=leftanti (
    requests
    | where timestamp > ago(2h) and cloud_RoleName == "orders-api"
    | distinct operation_Id
) on operation_Id
| count
```

Exclude timer-driven work, which correctly starts its own traces. Anything else above zero is a broken hop. Run it once against a worker with the switch off to make sure it fires.

> A queue doesn't break your trace. It hands the context to whoever reads it next, and if nobody reads it, that's on you.

Today, peek one message on your busiest queue and check for a `Diagnostic-Id`. Then check whether its trace ID matches the request that caused it.

Parent or link for a message that waited six hours: which would you pick? Tell me I'm wrong.

**Follow The Curly Brace for more backend war stories — no theory, only scars.**
