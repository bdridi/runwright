Opportunities are qualified asynchronously, from filing to a verdict on the issue.
  - `runwright file-issue` files every type (Bug, Task, Feature, Capability, Opportunity, Spike); without `--observation-file` the text is kept verbatim.
  - New `qualify` workflow (product and architect), new queue status `qualified`, size `L`. An existing field lacking these options needs them added by hand.
  - The monitor sends `issue.to_qualify` for each `proposed` Opportunity; a shaping launched on an Opportunity closes it when it publishes.
