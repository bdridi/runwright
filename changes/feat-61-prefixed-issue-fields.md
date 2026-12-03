Issue fields are now `Runwright: Status`, `Runwright: Size` and `Runwright: Trust` (configurable in `[fields]`), sizes are words, and the status says who must act.
  Status adds `to-approve` (replaces `review`), `approved` (the director's yes to the waiting gate) and `blocked`. Sizes are `tiny`, `small`, `medium`, `large`; `[launch.by_size]` keys and `--size` use them.
  `size`, `trust` and `mode` are no longer written to or read from the issue block.
  Action needed: create the new fields (`/runwright:init-project`), then `runwright dock`, `runwright migrate-fields --project <p>`, `runwright sail`. Update any `[queue] field`, `[queue] review` or `[launch.by_size]` S/M override. Old fields are not deleted for you.
  Migrate before sailing: until then, a size or trust held only in the old fields or the issue block is ignored. A renamed field must exist before migrating.
