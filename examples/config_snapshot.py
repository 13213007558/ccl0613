import matchering as mg

# Build the exact configuration you want to use for this experiment.
config = mg.Config(
    internal_sample_rate=44100,
    # Seconds-based values. Internally these are converted to sample counts,
    # but the snapshot below stores them as seconds so a reload reproduces the
    # very same sample counts (no drift).
    max_piece_size=20,
    preview_size=15,
    threshold=0.7079,  # -3 dB
    allow_equality=True,
    # The limiter has its own snapshot-able configuration.
    limiter=mg.LimiterConfig(
        attack=2,
        release=2500,
    ),
)

# Save a reproducible snapshot to a stable, human-readable text file.
# The format is JSON with sorted keys, so it is deterministic and diff-friendly
# (great for committing alongside your experiment results).
config.save("experiment_config.json")

# Here is what the snapshot looks like - note the seconds-based values:
print(config.to_json())

# Later, in another run, load the snapshot back and process again.
loaded_config = mg.Config.load("experiment_config.json")

mg.process(
    target="my_song.wav",
    reference="some_popular_song.wav",
    results=[
        mg.pcm16("my_song_master_16bit.wav"),
        mg.pcm24("my_song_master_24bit.wav"),
    ],
    config=loaded_config,
)
