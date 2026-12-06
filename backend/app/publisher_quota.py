from starlette.responses import Response

# Official publisher-proxy refusal: text/plain, shown as written by the chat.
QUOTA_MESSAGE = (
    "Today's free allowance on this site is used up. "
    "To keep going, add your own Otari key in ⚙ AI model settings."
)


def quota_response(retry_after: int) -> Response:
    return Response(
        QUOTA_MESSAGE,
        status_code=429,
        media_type="text/plain",
        headers={"Retry-After": str(retry_after), "Cache-Control": "no-store"},
    )
