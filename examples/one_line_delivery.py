import matchering as mg

# Sending all log messages to the default print function
mg.log(print)

# delivery_results() returns a list of three common outputs in one line:
#   - 16-bit master (limiter + normalize)
#   - 24-bit no-limiter, normalized
#   - 32-bit float no-limiter, non-normalized (raw headroom)
mg.process(
    target="my_song.wav",
    reference="some_popular_song.wav",
    results=mg.delivery_results("my_song.wav"),
)

# This is equivalent to:
# results=[
#     mg.pcm16("my_song_16bit_master.wav"),
#     mg.Result("my_song_24bit_nolimiter.wav", "PCM_24", use_limiter=False, normalize=True),
#     mg.Result("my_song_32bit_float_raw.wav", "FLOAT", use_limiter=False, normalize=False),
# ]
