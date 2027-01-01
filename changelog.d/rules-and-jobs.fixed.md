- Automations: a rule no longer drops songs without a word. More than 500 at once are added over the next checks, an album that
  arrives in parts counts as a whole album, the first songs of an empty library count as new, and a song whose artist, title or
  album is put right in its first three days is looked at again.
- Automations: a job that fails and then runs well between two checks is seen, the alert names the step that failed, a rule says so
  when the job it should start is switched off, and two jobs asked for in the same minute both start.
- Automations card: "A job ends, well or not" can be picked and kept, results show up by themselves, a form left open keeps the
  rule's switch as it is now and can't bring back a rule that was removed, and "Take the tag off" only takes off what it showed.
- Schedule: the time of a job that is switched off can be changed, your own jobs from `schedule.json` are listed, and two heavy
  jobs that start close together can't be moved closer.
- Jobs: a job that is stopped halfway no longer counts as done, and a step that runs for each listener counts when it fails.
