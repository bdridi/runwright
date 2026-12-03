A run no longer spins in its wait loop once it has applied a message: acknowledging a message now also marks it read in Orca, and messages read along with it are kept until acknowledged.
