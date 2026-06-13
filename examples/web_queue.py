import matchering as mg


# This is what your web worker would push onto a queue (Redis, Celery, a
# WebSocket, etc.). Each event carries a STABLE integer code (see LOG_CODES.md),
# so the frontend can react to progress and warnings regardless of platform or
# wording.
progress_feed = []


def on_event(event: mg.LogEvent):
    # event is a LogEvent(code, name, level, message)
    progress_feed.append(event._asdict())
    # ...or push it straight to the browser, e.g.:
    # websocket.send_json({"code": event.code, "level": event.level})
    print(f"[{event.level.upper()} {event.code}] {event.message}")


# Keep the classic string logging (unchanged) AND add the structured callback.
mg.log(print, code_handler=on_event)

mg.process(
    target="my_song.wav",
    reference="some_popular_song.wav",
    results=[
        mg.pcm16("my_song_master_16bit.wav"),
        mg.pcm24("my_song_master_24bit.wav"),
    ],
)

# After processing, `progress_feed` holds machine-readable events, e.g.:
# [
#     {"code": 2003, "name": "INFO_LOADING", "level": "info", "message": "Loading and analysis"},
#     {"code": 3002, "name": "WARNING_TARGET_LIMITER_IS_APPLIED", "level": "warning", "message": "..."},
#     {"code": 2010, "name": "INFO_COMPLETED", "level": "info", "message": "The task is completed"},
# ]
