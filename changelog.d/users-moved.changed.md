- Repo cleanup, the last move: users.py (who listens and what each person gets) and ndread.py (safe reads of Navidrome's
  database) are in `sonomill/core/`. `python users.py`, `python ndread.py sweep` and scripts of your own that import them
  work as before, and users.json stays where it is.
