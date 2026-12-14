# Chat adapter: slack

Used when config `review.via` is `"slack"`. It sends through the Slack connector's tools (`slack_send_message`). Never use a webhook or a token.

1. Resolve the channel: `review.channel` without the `#`, through `slack_search_channels`. Cache the channel id in the config as `review.channel_id` once it has been found.
2. Render `review.template` with the placeholders from `config-schema.md`. Mentions use Slack syntax: `@channel` → `<!channel>`, `@here` → `<!here>`, and `@name` → `<@USERID>`, looked up with `slack_search_users`. If the job has a `tag` (someone named at job start), it replaces `{mention}`.
3. Send. Record `{at, channel, ts}` in `job.json.review_requests`.
4. If the connector is unavailable or the send fails, do not retry in a loop. Print the rendered message for the user to paste, and set `wait` to "review request not sent: paste it".

Send it once per PR when it becomes ready for review. After a new round pushes, reply in the same thread ("Updated: round N, <one line>") rather than posting a new message.

Other adapters, such as Teams or Discord, implement the same contract: **send(message, channel) → ref** and **reply(ref, message)**.
