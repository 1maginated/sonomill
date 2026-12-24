- System > Health says when a scheduled job on your computer needs a file that is gone, which file, and what to use instead.
  Such a job can fail every night and still report success. `python -m sonomill.ops.lost_files` shows the full paths.
- Updates: a version that removes a file one of your own scheduled jobs uses isn't installed by itself. You get one message,
  and Settings > System > Updates names the job. **Install anyway** goes ahead.
