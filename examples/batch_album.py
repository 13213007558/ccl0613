import os

import matchering as mg

# Let's keep info and warning outputs here, muting out the debug ones
mg.log(info_handler=print, warning_handler=print)

# Master an entire album against a single reference, naming every output
# file automatically from the source track name.
reference = "reference_master.wav"
album_dir = "album"

for track in sorted(os.listdir(album_dir)):
    target = os.path.join(album_dir, track)
    mg.process(
        target=target,
        reference=reference,
        results=[
            # The output name is derived from the target track name.
            # Spaces in track names are preserved, directory parts of the
            # source path are dropped, and the source extension is not
            # duplicated. Available placeholders:
            #   {target}, {reference}, {subtype}, {use_limiter}, {normalize}
            mg.Result(
                filename_template="mastered/{target} [{subtype}].wav",
                subtype="PCM_24",
            ),
        ],
    )
