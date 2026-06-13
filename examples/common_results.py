import matchering as mg

# Sending all log messages to the default print function
# Just delete the following line to work silently
mg.log(print)

mg.process(
    # The track you want to master
    target="my_song.wav",
    # Some "wet" reference track
    reference="some_popular_song.wav",
    # One-liner for the three most common deliverables:
    #   - 16-bit WAV main master (limiter on, normalized)
    #   - 24-bit normalized output, no limiter
    #   - 32-bit float non-normalized output, no limiter (can exceed 0 dB)
    # Pass your own paths below, or just call mg.common_results() for defaults.
    results=mg.common_results(
        "my_song_master_16bit.wav",
        "my_song_master_24bit_no_limiter.wav",
        "my_song_master_32bit_float_no_limiter.wav",
    ),
)
