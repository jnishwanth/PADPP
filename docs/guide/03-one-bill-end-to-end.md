# Page 3: One bill, end to end

This page covers the third milestone. Its goal is to take one electricity bill all the way through: upload, read, hide the personal details, ask an LLM, give back clean JSON. Task 6 builds the first part: **safe storage**. It comes before anything is accepted, because nothing may ever be saved unprotected. Later tasks add to this page.

## What Task 6 does

- It makes the one database file (SQLite) and its tables.
- It locks each uploaded file with a key that belongs to that document alone.
- It gives each personal value in a document a **token**, such as `<PERSON_1>`, and keeps the real value in a **vault**, locked with the same key.
- It reads `config/redaction.yaml`, which says what an LLM and our output may see for each kind of value.

## Encryption in plain words

**Encryption** scrambles data with a **key**, a long random number. Without the key the scrambled data (the *ciphertext*) is useless. With it you get the data back. We use AES-256-GCM from the `cryptography` library. AES is the scrambling method; 256 is the key size in bits; GCM is a mode that also makes a **tag**, a short fingerprint of the ciphertext. If anyone changes even one byte, the tag no longer matches and opening fails. So GCM gives us secrecy and also a warning if someone tampers.

**Nonce.** A nonce is a number used once. Each time we lock something we make a fresh random 12-byte nonce and store it in front of the ciphertext. It is not secret. It must never repeat with the same key: if two messages share a key and a nonce, an attacker can combine them and learn about both, and can even forge messages. 12 random bytes make a repeat practically impossible, especially as each document has its own key and holds only a few items.

**Associated data.** This is extra text, here called `context`, that is mixed into the tag but not stored. We use things like `file:<document id>` or `vault:<document id>:<token>`. To open a blob you must give the same context. Suppose someone copies document A's sealed vault entry into document B's row. The key may even be the same, but the context differs, so opening fails. It protects against **moving** data, where the tag alone protects against **changing** it.

**One key per document.** A leaked key then opens one document, not all of them. It also makes erasure simple.

**The master key.** The document keys are themselves stored locked, with a master key that is never in the database. (Task 9 will read it from an environment variable. Until then the tests pass one in.) Stealing the database alone gives nothing readable.

**How deleting a key erases data.** The originals and vault entries are locked with the document key. Delete the key and they are still on disk, but nobody can ever unlock them. That is called *crypto-shredding*. Because even the locked key could sit in old database pages, we do two more things: SQLite's `secure_delete` setting overwrites deleted content with zeros, and `destroy` ends with a *checkpoint*. SQLite first writes changes into a side file called the write-ahead log; the checkpoint copies them into the main file and empties the log, so the old locked key is in neither. A checkpoint cannot finish while another connection is in the middle of reading, and we will not make everyone wait for it. So `destroy` waits half a second, and if it is still blocked it writes the wipe down in a table (`pending_wipes`). `finish_wipes()` tries again later. The key is already deleted at that point, so the data cannot be opened either way.

## Tokens: one person, one token

`TokenBook` hands out `<PERSON_1>`, `<PERSON_2>`, and so on, counting each kind separately.

For people, the same name parts in any order, ignoring case and punctuation, are the same person: "K. Murugan" and "MURUGAN K". A single letter is an **initial**. It may stand for a full word that starts with that letter, but under two rules:

1. **One direction only.** In one comparison, the initials of one name open into the full words of the other, never both ways round. Otherwise "S. Murugan" and "M. Senthil" would match (S for Senthil, M for Murugan), and so would a father and son in "S. Murugan, S/o M. Selvaraj".
2. **One full word in common.** At least one full word must be exactly the same on both sides. Names that share only initials never merge.

So "K. S. Balakrishnan", "Kumar Subramani Balakrishnan" and "Balakrishnan K S" are one person, but "A. Basavaraj" and "B. Anitha" are two. We never merge on a subset either: "Murugan" and "Murugan Selvaraj" can be two people. If a new spelling fits two people already in the book, it gets its own token. A wrong merge mixes two people up; an extra token costs nothing. One limit is known: "Murugan Selvaraj" and "Selvaraj Murugan" get one token, because the same parts in any order are one person. In Tamil naming they could be a father and a son.

Other kinds are compared by what they mean, and when unsure they differ:

- IDs (Aadhaar, PAN, consumer number, phone and so on) match when the characters are the same once spaces, dashes and case are removed.
- Amounts match on their number: "1,000.00" and "1000" are one amount, "10,000.0" is another.
- Survey numbers, plot numbers, extents, addresses and places keep the breaks between groups: "12/3" and "1/23" are different survey numbers, and "1.25 acres" is not "12.5 acres", and "2-10" (2 acres 10 guntas) is not "2.10". Only spacing, punctuation style and case are ignored.

## The vault

`Vault.save` puts each token's real value in the database, locked with the document's key. The token, the kind and the document id are readable (they are not secret); the value is not. **A full Aadhaar number is never stored**, only `XXXX-XXXX-1094`. This includes a 12-digit number that a detector labelled just NUMBER or CODE, because the vault does not trust a label. Two checks do this: the rules file says `vault: mask` for Aadhaar, and the code also refuses to store a full Aadhaar whatever the file says. Each has its own test. Saving a document again replaces its entries, so a later run that finds fewer values cannot leave the earlier run's values behind. The entry's kind is part of what the lock protects, so changing it in the database is noticed. PAN is stored in full, so a permitted person can restore it later; everyone else sees `XXXXX5678X`.

## The rules file

`config/redaction.yaml` lists every kind at every level (`PUBLIC` to `RESTRICTED`), with `llm` (what an LLM is given) and `output` (what we show), each `token`, `mask` or `remove`. If a kind or level is missing, the rule is `remove`. It never falls back to showing the value. A typo in the file stops the service from starting with a message that names the setting, not the text.

## Files to open first

1. `src/padpp/privacy/crypto.py`: `seal`, `unseal`, `KeyRing`.
2. `src/padpp/privacy/tokens.py`: the matching rules for names.
3. `src/padpp/privacy/vault.py` and `redaction.py`, then `config/redaction.yaml`.
4. `src/padpp/storage/db.py` and `files.py`.
5. `tests/privacy/` and `tests/storage/`.

## Try it

`uv run pytest tests/privacy tests/storage -v`. To see the lock work, run `uv run python -c "from padpp.privacy.crypto import seal, unseal; import os; k=os.urandom(32); b=seal(k,b'hi','doc1'); print(b); print(unseal(k,b,'doc1')); unseal(k,b,'doc2')"`. The last call fails with `InvalidTag`.

## What the panel might ask

- **Why AES-GCM and not just AES?** GCM detects tampering. Plain AES would hand back garbage without telling us.
- **What if the nonce repeats?** The attacker can learn the XOR of two messages and forge new ones. Random 12-byte nonces under a per-document key make this negligible.
- **Where is the master key?** It will be read from an environment variable (Task 9; the tests pass one in). If it is lost, every document key is unreadable. If it leaks together with the database, everything is readable. A real deployment would use a key service.
- **Is a deleted original really gone?** The file is removed, and without the key its bytes are noise. Deleting a file does not overwrite its disk blocks, which is why it is sealed in the first place.
- **Why not a library for names?** The rules are short and we must explain each line. The matcher is about 80 lines.
- **Can two different people get one token?** Only if their names have the same parts, or initials that fit. Two people with identical names in one document cannot be told apart by anything in the text.
