# Fog Mode | Winter Hacks 2026

**Supriyo Tandi · Solo developer**

A traveller changing trains in New Delhi sees a 55-minute delay. Their next train leaves at 23:05. The missing piece is how much time they will have after fog and a platform change with luggage.

Fog Mode runs 20,000 reproducible simulations using manually entered delays, fog conditions and transfer times. In the demo, the estimated chance of making the connection falls from 88% to 17.6% when the delay reaches 85 minutes. The app shows a 06:15 backup and prepares a family update. These are illustrative estimates, not live railway forecasts.

A warning appears immediately. Two fresh reports must agree on a changed risk level before the handler publishes an alert. Duplicate and older timestamps are rejected.

The demo uses AWS Lambda Powertools for structured decision logs and AWS SDK for Python (Boto3) with local Moto emulation of DynamoDB and SNS. The AWS SAM template defines API Gateway, Lambda and an EventBridge schedule for expiring stale state. No live deployment is claimed.

**AI assistance** — OpenAI ChatGPT/Codex assisted with implementation, testing, documentation and demo preparation.
