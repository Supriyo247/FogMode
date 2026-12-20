# Fog Mode

**Will I catch my next train in winter fog?** Compare two departures, see how a late update changes the odds, and prepare a message for family.

[Winter Hacks write-up](WRITEUP.md) · Supriyo Tandi · Solo entry

## Run locally

Use Python 3.12 in the project root. No AWS credentials required.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py
```

On macOS or Linux use `.venv/bin/python` in place of the Windows executable. Open http://127.0.0.1:8080 and keep the terminal open for AWS Lambda Powertools logs. Run tests with `python -m pytest -q` in the installed environment.

## Replay the night

1. Keep the defaults and record the 55-minute delay. The estimate is 88%. The median margin is 17 minutes.
2. Try 85 minutes. The estimate falls to 17.6%. Record that report. The change is pending.
3. Enter 88 minutes, compare and record. A second report confirms PLAN_B and triggers an SNS publish in Moto. Leave at least one second between reports.
4. Inspect the AWS processing panel and terminal logs. Open the family message. Nothing is sent to family automatically.

## How it works

The browser calls the same Python handler locally and through the SAM configuration. GET / serves the interface. POST /simulate accepts JSON.

```json
{"arrival":"21:10","departure":"23:05","backup":"06:15","delay":55,"fog":"dense","platform":15,"extra":10}
```

The engine subtracts reported delay, sampled extra fog delay and walking time from the scheduled layover. It counts positive margins. The same samples score both departures, so comparison noise is limited. The model treats earlier clock times as next-day times. A fixed seed makes regressions reproducible.

Fog growth uses a Gaussian floored at zero. Mean and standard deviation in minutes are clear (2,3), light (8,7), dense (18,14) and severe (32,24). Walking time uses platform plus luggage minutes with a four-minute standard deviation and three-minute floor. The display uses the 10th, 50th and 90th percentiles. Risk cutoffs are 90%, 70% and 40%. These assumptions need calibration with real trips. Station labels do not affect the model. Check railway schedules and seat availability separately.

## Report lifecycle

A preview has no storage side effects. Recording adds a random session trip ID and Unix timestamp. DynamoDB conditional writes guard against competing revisions. EventBridge checks stale records every 15 minutes in the cloud template. Pending changes expire after 30 minutes and trips after 24 hours. The timer cannot independently observe train delays. Reloading starts a new browser trip. Local storage resets on server exit.

## Optional AWS sandbox deployment

Use a configured AWS account with SAM CLI and a Python 3.12 build environment. Run these commands separately.

```sh
sam build
sam deploy --guided
```

Review the changes and possible charges. Open the Website output. ApiUrl ends in /simulate. DemoTopic is a shared demo topic without subscribers by default. Use `sam delete` to remove the stack. This cloud path has not been tested against a live account.

The template exposes a public demo API. Before public production use, add authentication, per-user subscriptions, throttling, a durable notification outbox and indexed expiry. A failed publish after a successful write can lose a notification. Local mode uses the real AWS libraries and mocks service endpoints with Moto. Scheduled events are exercised in tests.

## Credits

The travel scenario comes from the [WeMakeDevs Winter Hacks brief](https://www.wemakedevs.org/aws/winter). The engine builds on the author's FogMode Pro prototype. AI tools used include OpenAI ChatGPT/Codex for coding, tests, documentation and demo production.

Dependencies include [Powertools](https://github.com/aws-powertools/powertools-lambda-python), [Boto3](https://github.com/boto/boto3), [Moto](https://github.com/getmoto/moto) and [AWS SAM](https://github.com/aws/serverless-application-model) under Apache-2.0 and [pytest](https://github.com/pytest-dev/pytest) under MIT. Project code is MIT licensed.
