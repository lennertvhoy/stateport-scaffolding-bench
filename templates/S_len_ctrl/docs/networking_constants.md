# Common HTTP Status Reference

Selected HTTP response codes grouped by first digit class.

| Class | Meaning |
|---|---|
| `1xx` | Informational intermediate status |
| `2xx` | Successful handling of request |
| `3xx` | Redirection to alternate resource |
| `4xx` | Client-side request issue |
| `5xx` | Server-side processing condition |

- **100 Continue:** Initial part of request received; client can proceed.
- **101 Switching Protocols:** Server agrees to change application protocol.
- **200 OK:** Standard response indicating a successful request.
- **201 Created:** Request succeeded and a new resource was produced.
- **202 Accepted:** Request received for later background processing.
- **204 No Content:** Request succeeded with an empty response body.
- **206 Partial Content:** Server delivered a requested byte range slice.
- **301 Moved Permanently:** Resource location changed permanently to a new URI.
- **302 Found:** Resource resides temporarily at an alternate URI.
- **304 Not Modified:** Cached representation remains current since last check.
- **307 Temporary Redirect:** Temporary redirect preserving original HTTP verb.
- **308 Permanent Redirect:** Permanent redirect preserving original HTTP verb.
- **400 Bad Request:** Malformed syntax prevented interpreting the message.
- **401 Unauthorized:** Authentication credentials absent or invalid.
- **404 Not Found:** Requested resource path could not be located.
- **405 Method Not Allowed:** HTTP verb unsupported on the target resource.
- **408 Request Timeout:** Server closed idle connection waiting for input.
- **409 Conflict:** Request conflicted with current target representation.
- **410 Gone:** Resource existed previously and is permanently removed.
- **413 Content Too Large:** Request body exceeded configured size threshold.
- **415 Unsupported Media Type:** Payload encoding format unsupported by endpoint.
- **418 I'm a Teapot:** Historical April Fools status from RFC 2324.
- **422 Unprocessable Content:** Syntax valid but semantic fields rejected.
- **429 Too Many Requests:** Client sent excessive requests in recent interval.
- **500 Internal Server Error:** Unexpected condition prevented fulfilling request.
- **501 Not Implemented:** Server lacks support for requested functionality.
- **502 Bad Gateway:** Upstream server returned an invalid response.
- **503 Service Unavailable:** Server temporarily unable to handle traffic.
- **504 Gateway Timeout:** Upstream server did not reply within timeout.
