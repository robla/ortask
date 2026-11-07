# Consolidated TODO report (t0058)

Goal (RobLa): replace TODO.sh with a useful summary of TODO lists scattered
across projects and other sources. ortask should handle only Emacs Org files
and serve as one component of that broader system.

Recommendation (Codex): build a read-only report that combines Org tasks from
ortask with other sources through separate adapters. Group open work by project,
show priority and state, and retain a source link or file/task reference for
every item so edits happen at the source. Identify missing or unreadable sources
so an incomplete report cannot look complete.

The first useful version should summarize explicitly selected Org files across
projects; broader aggregation belongs outside ortask. Source selection, output
format, and adapters remain to be designed; this note does not specify an
implemented command.

Answer (RobLa): the future interface to my broader desktop ecosystem
should be a "--json" switch, at least at first.  Later, it may be
handy for this to be a library with stable interfaces, but ortask.py
isn't at that level of maturity yet.