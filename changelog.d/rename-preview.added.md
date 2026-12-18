- Rename preview (roadmap 48g step 1): `python -m sonomill.ops.rename_plan` lists where each song Sonomill didn't add
  would go if it were renamed from its tags (`{albumartist}/{album}/{disc}{track} {title}` by default), with clashes,
  songs missing a title or artist, and paths too long for Windows left where they are. It only writes
  digest/rename-preview.json and .md; no file moves yet.
