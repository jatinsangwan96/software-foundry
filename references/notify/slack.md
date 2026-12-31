# Chat adapter: slack

Used when config `review.via` is `"slack"`. It sends through the Slack connector's tools (`slack_send_message`). Never use a webhook or a token.

1. Resolve the channel: `review.channel` without the `#`, through `slack_search_channels`. Cache the channel id in the config as `review.channel_id` once it has been found.
2. Render `review.template` with the placeholders from `config-schema.md`. `{reviewers}` is the job's `tag` list if it has one, otherwise `review.reviewers`, and may be empty (config-schema § Who gets mentioned). Mentions use Slack syntax: `@channel` → `<!channel>`, `@here` → `<!here>`, and each `@name` → `<@USERID>`, looked up with `slack_search_users`. If a name matches no one, or more than one person, ask the user rather than guessing.
3. Send. Record `{at, channel, ts}` in `job.json.review_requests`.
4. If the connector is unavailable or the send fails, do not retry in a loop. Print the rendered message for the user to paste, and set `wait` to "review request not sent: paste it".

Send it once per PR when it becomes ready for review. After a new round pushes, reply in the same thread ("Updated: round N, <one line>") rather than posting a new message.

A reply stays in its thread: never also send it to the channel (leave `reply_broadcast` off), also when it asks people for another review. The mention already notifies them.

## After new commits

When comments of a teammate led to new commits, reply once in the thread of the last `review_requests` entry that was sent for this pull request: `<@USERID> the changes you asked for are in: <one line of what changed> · <the commit's address>`, with everyone whose comments they answer. Find a person by the name on their GitHub profile (`gh api users/<login> --jq .name`) or their login with `slack_search_users`. With nobody watching, tag only who matches exactly one person, and write any other name without a tag. Without such a thread, send nothing new to the channel: say in `wait` that they were not told.

Other adapters, such as Teams or Discord, implement the same contract: **send(message, channel) → ref** and **reply(ref, message)**.
