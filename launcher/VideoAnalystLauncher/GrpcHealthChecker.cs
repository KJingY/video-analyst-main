using Grpc.Core;
using Grpc.Net.Client;
using Videoanalyst.Video.V1;
using Videoanalyst.Common.V1;

namespace VideoAnalystLauncher;

/// <summary>
/// Checks whether the Python gRPC server on localhost:50051 is ready by
/// calling VideoService.ListVideos with a minimal request.
///
/// Any response — even an empty list — means the server is accepting
/// connections. Only <see cref="StatusCode.Unavailable"/> is treated as
/// "not yet ready"; all other gRPC status codes mean the server is up.
/// </summary>
internal static class GrpcHealthChecker
{
    private const string GrpcAddress   = "http://localhost:50051";
    private const int    PollIntervalMs = 500;

    /// <summary>
    /// Quick one-shot probe used to detect whether a backend instance is
    /// already running before we attempt to spawn a new one.
    /// </summary>
    public static async Task<bool> IsAlreadyRunningAsync()
    {
        // Allow unencrypted HTTP/2 (h2c) — the backend does not use TLS.
        AppContext.SetSwitch("System.Net.Http.SocketsHttpHandler.Http2UnencryptedSupport", true);

        try
        {
            using var channel = GrpcChannel.ForAddress(GrpcAddress);
            var client = new VideoService.VideoServiceClient(channel);
            await client.ListVideosAsync(
                MakeRequest(),
                deadline: DateTime.UtcNow.AddSeconds(2));
            return true;
        }
        catch (RpcException ex) when (ex.StatusCode == StatusCode.Unavailable)
        {
            return false;
        }
        catch
        {
            return false;
        }
    }

    /// <summary>
    /// Polls every 500 ms until the backend responds or <paramref name="timeout"/> elapses.
    /// Returns <c>true</c> when the backend is ready.
    /// </summary>
    public static async Task<bool> WaitUntilReadyAsync(
        TimeSpan timeout,
        IProgress<string>? progress = null,
        CancellationToken cancellationToken = default)
    {
        AppContext.SetSwitch("System.Net.Http.SocketsHttpHandler.Http2UnencryptedSupport", true);

        using var channel = GrpcChannel.ForAddress(GrpcAddress);
        var client   = new VideoService.VideoServiceClient(channel);
        var deadline = DateTime.UtcNow.Add(timeout);

        while (DateTime.UtcNow < deadline)
        {
            if (cancellationToken.IsCancellationRequested)
                return false;

            try
            {
                await client.ListVideosAsync(
                    MakeRequest(),
                    deadline: DateTime.UtcNow.AddSeconds(2),
                    cancellationToken: cancellationToken);

                return true;
            }
            catch (RpcException ex) when (ex.StatusCode == StatusCode.Unavailable)
            {
                // Server not yet bound — keep polling
                progress?.Report($"Waiting for backend (gRPC {GrpcAddress})");
            }
            catch (RpcException)
            {
                // Any other status code (NOT_FOUND, UNIMPLEMENTED, etc.)
                // proves the server IS running — treat as ready.
                return true;
            }
            catch (OperationCanceledException)
            {
                return false;
            }
            catch
            {
                // Transient network error — keep polling
            }

            try { await Task.Delay(PollIntervalMs, cancellationToken); }
            catch (OperationCanceledException) { return false; }
        }

        return false;
    }

    private static ListVideosRequest MakeRequest() =>
        new()
        {
            Pagination = new PaginationRequest { Page = 1, PageSize = 1 }
        };
}
