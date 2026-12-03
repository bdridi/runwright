Fix: escalations and facts sent to the first-mate are no longer hidden once 100 acknowledged messages sit unread in Orca; `runwright check` and the monitor see them again. (#46)
  `runwright doctor` now warns when acknowledged mail is still unread in Orca, with the last error if marking it read failed.
  On the first check after upgrading, mail that was hidden until now is delivered at once.
