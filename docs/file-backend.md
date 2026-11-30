# Read-only file backend (first slice)

The C backend uses an already-open binary stream and the media ownership state machine. It validates nonzero sector-aligned length, strictly increasing generation, bounded reads, and rejects writes through the ownership model. Read/seek failure quarantines the generation; closing a faulted stream does not clear quarantine. Detach closes the stream before restoring local ownership.

This is deliberately not yet a USB attachment API. The caller must guarantee an immutable file, open read-only, exclusive serialization, and no competing local access. No SD mount, physical I/O, writable file, persistent journal, SCSI integration or host attach/download is implemented by this slice. Host C tests exercise actual temporary-file reads and generation transitions. ESP32-S3 build compiles the same backend.

Next: bind the backend to MSC callbacks and verify no-medium/media-change sense transitions; mount the exact board's SPI SD path without formatting; then implement journaled RW and safe cooperative detach.
