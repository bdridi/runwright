The test suite closes every SQLite store it opens, so a stray `ResourceWarning` no longer makes a CLI test fail at random on CI.
