/** The server's push stream of project and run changes (`GET /api/events`). */
export function openEventStream(): EventSource {
  return new EventSource("/api/events");
}
