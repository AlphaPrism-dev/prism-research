# ZV-E10 registration input, firmware 2.03

The ARM object is an observer for a host linked with libMWF. The ZV-E10 SMOD packer does not bind its 19 external symbols. It has no autonomous source of registration messages. Loading it alone cannot start capture.

## Which message carries an identity?

The recorder supplies a primary pool UID in unsigned parameter 0x10000018 after successful registration. The recorder adds up to three nonzero UID parameters at 0xa1cfd6 through 0xa1d016. The nested ObjMsg in 0x10000003 contains unsigned shot ID 0x1000. These IDs have different roles.

The observer accepts a borrowed registration message from a serialized worker and a matching primary media port. It skips failed registration, absent identity, zero pool UID and additional destinations. The producer must guarantee continued availability of the registered image until acquisition. Registration performs a synchronous GetImage. The first mlv2_frame_poll starts USB transfer after the borrowed message has been discarded. This call may block on USB. Continue polling while pending. Serialize all calls and keep the session alive until detach succeeds. Only one frame can be held at a time. Queuing a bare UID and letting the recorder recycle the image would break that guarantee.

## Why the stock event cannot supply this message

The pool calls SendNotifyEvent with type 0 during RegisterImage at 0xd7d62e. The 20-byte payload built at 0xd7c33a contains the pool port, event type, two requester-supplied words and a progress value derived from total minus remaining registrations. It contains neither per-frame ID. The register operation at 0xd7c1d0 stores one destination per type. A second registration for the same type replaces it. The observer never writes this configuration.

## Verification

Run build_mwf.py and verify_mwf_pool.py from the repository root using the project Python environment. The latter takes the stock ARW fixture path. Eleven independent recorder replays used a simulated registration reply and passed the resulting fields via simulated ObjMsg storage into mwf_pool_registered. The test executes the ARM client and Sony SendAndRecv with simulated OSAL, DMM and USB. It does not establish live delivery, sustained burst speed or SD suppression.
