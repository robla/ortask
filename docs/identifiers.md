A longstanding problem in bug trackers, revision-control systems, and
...well... lots of software is "how do I make human readable identifiers for my
database full of records?".  Git punted on the issue, and just gave us long
checksum hashes, with the "readable" version being the first few digits/letters
of the hash.  Bug trackers still rely on having a central serial number
authority.  As of this writing (November 2026), ortask does too.  It's been a
problem, and I want to figure out how to have/eat cake.

When designing ortask, I followed Phabricator's lead.  It has identifiers that
begin with an uppercase "T", and then the number.  I decided to use lowercase
"t" to distinguish this from Phabricator, at least at first.

Manually numbering tasks has become a problem as I've accidentally given two
tasks the same identifier, even in my own stuff.  Since I have multiple machines
I work with, I don't always keep my git repos in sync.

What I'm thinking is that the task identifiers should use the following scheme:

* t\d\d\d\d (where "\d" is a digit): this is the current scheme, and will remain
  the preferred scheme.
* th.... : this is the beginning of a hash.  The next indeterminate characters
  after "th" can be as long as a valid full-lenght git hash, or it can be
  shorter.
* tb.... : this uses b1060time (see
  https://github.com/robla/base10x60timestamp).  An example of this would be
  "tb20261109-6K2", which translates to "tb" (the prefix for b1060time stamps),
  folowed by "20261109-6K2" , which translates to "2026-11-09 06:20:02 UTC" in
  b1060time.
* tc.... : this is the result of a resolved conflict by ortask.  The algorithm
  for generating the portion after "tc" is still TBD>

