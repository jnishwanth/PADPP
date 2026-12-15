# Page 5: Erasing, expiring and counting

This page covers Task 19. Three jobs that happen after a document is processed: forgetting it when asked, forgetting it when its time is up, and counting what the service did.

## What it does

1. **Expiry.** The worker looks for old data when it starts and every 10 minutes (`Worker._sweep_if_due` in `worker.py`, which calls `sweep` in `storage/retention.py`).
   - After 24 hours (`PADPP_KEEP_ORIGINALS_HOURS`) the sealed original file is deleted.
   - After 30 days (`PADPP_KEEP_VAULT_DAYS`) the vault entries are deleted and the document's key is destroyed.
   - The result stays. It holds only tokens such as `<PERSON_1>`, so there is nothing personal in it.
2. **Erasure.** An admin can remove one document (`DELETE /documents/{id}`), or everything that holds one ID (`POST /erasure-requests` with `{"kind": "PAN", "value": "..."}`). The ID is in the body, so it is never in a web address or a log line.
3. **Metrics.** `GET /metrics` (no key needed, like `/health`) shows counts: documents completed and failed, personal values hidden, and LLM calls.

## Why it is done this way

**The key is the real delete.** Every document has its own encryption key (Task 6). A file or a vault entry that is deleted may still sit as old bytes on a disk. But once the key is destroyed, those bytes are noise that nobody can open, not even us. So erasure destroys the key last, and then scrubs the database file (`KeyRing.destroy` does this; a sweep tries again if a reader was busy).

**Fingerprints let us find a person without keeping their ID.** A fingerprint is a one-way scramble of an ID, made with a secret key (`privacy/fingerprints.py`). When a document is processed we store the fingerprint of each PAN, Aadhaar, phone number and consumer number in it. When an admin asks to erase PAN `ABCDE1234F`, we scramble that the same way and find every document with the same scramble. Spaces, dashes and case are ignored, so `abcde 1234f` finds the same documents. Names and addresses are not fingerprinted: two different people can share them.

**What the panel may press on.**
- *"If the fingerprint secret leaks?"* Someone with the database and the secret could test guesses of IDs. That is why it is a separate secret from the master key, and why only four kinds of ID are fingerprinted.
- *"Erasing a person erases the whole document, even other people's details in it."* Yes. We chose to remove too much rather than too little.
- *"Why does the audit log keep the document ID?"* It records that an erasure happened (who, when, which ID) and holds no personal value. The tables `access_log` and `llm_calls` are the only ones that keep an erased ID.
- *"Why does /metrics need no key?"* It shows four totals (documents completed, documents failed, values hidden, LLM calls) with no IDs and no values, so the most anyone learns is how busy the service is.
- *"Can erasure by consumer number erase too much?"* Yes. The number is fingerprinted without the board's name, so a document from another board with the same number is erased too. We chose the safe side: too much erased, never too little.
- *"Are fingerprints kept after expiry?"* Yes, the ID fingerprints stay when the vault expires, so erasure by ID still reaches old results. Only the file's own fingerprint goes.
- *"Does a phone written as +91 98765 43210 match 98765 43210?"* Yes. A phone is fingerprinted by its last ten digits, and digits in any script (for example Devanagari) are turned into 0-9 first.
- *"After expiry, can I get the real values back?"* No. The reply is `410 expired`. The tokenised result is still readable.
- *"Is uploading the same file again after erasure the same document?"* No. The file's fingerprint is deleted with it, so it is a new document.

## Files to open first

- `src/padpp/storage/retention.py`: `erase_document`, `erase_by_id`, `sweep`. About 70 lines.
- `src/padpp/privacy/fingerprints.py`: how an ID is turned into a fingerprint.
- `src/padpp/api/metrics.py` and the counters in `storage/documents.py`.
- Tests: `tests/test_erasure.py`, `tests/test_retention.py`, `tests/api/test_metrics.py`, `tests/privacy/test_fingerprints.py`.

## Try it

```
uv run pytest tests/test_erasure.py tests/test_retention.py tests/api/test_metrics.py
curl localhost:8080/metrics
curl -X POST localhost:8080/erasure-requests -H "X-API-Key: $ADMIN" \
     -H "Content-Type: application/json" -d '{"kind": "PAN", "value": "ABCDE1234F"}'
```

New words: **HMAC** is a hash that needs a secret key, so nobody can recompute it without the key. **Counter** is a number in the database that only goes up. **Sweep** is one pass that deletes what has expired.
