- Repo cleanup, area 7 step 6: six helper files that other scripts share (durable, config_lock, dbsnap, safepath, songkey and
  sonokeys) moved from the app folder's root into `sonomill/core/`. Scripts of your own that import them by the old names
  work as before, and your saved keys stay where they are.
