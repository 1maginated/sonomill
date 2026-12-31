- Two-step sign-in: when its file on the server is damaged or can't be read, nobody can sign in on the listener page
  until it is repaired. Before, the password alone was enough then, and the next change could switch two-step sign-in
  off for everybody else. Settings > Sign-in and security says which file it is and what to do: put it back from a
  backup, or start over with `python -m sonoweb.twostep reset`.
- Two-step sign-in: a key file that can't be read is never replaced by a new one, which would have made every
  authenticator app's codes stop working for good.
