from http.server import BaseHTTPRequestHandler, HTTPServer
from backend.app import lambda_handler


class Handler(BaseHTTPRequestHandler):
    def serve(self):
        if (self.command, self.path) not in [("GET", "/"), ("POST", "/simulate")]:
            return self.send_error(404)
        res = lambda_handler(
            {
                "requestContext": {"http": {"method": self.command}},
                "body": self.rfile.read(int(self.headers.get("Content-Length", 0))),
            }
        )
        self.send_response(res["statusCode"])
        for k, v in res["headers"].items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(res["body"].encode())

    do_GET = do_POST = serve


if __name__ == "__main__":
    print("Open http://127.0.0.1:8080")
    import os, boto3
    from moto import mock_aws

    with mock_aws():
        os.environ.update(
            AWS_DEFAULT_REGION="us-east-1",
            TRIPS_TABLE="Trips",
            DEMO_STORAGE="DynamoDB and SNS emulated with Moto",
        )
        boto3.resource("dynamodb").create_table(
            TableName="Trips",
            KeySchema=[dict(AttributeName="trip_id", KeyType="HASH")],
            AttributeDefinitions=[dict(AttributeName="trip_id", AttributeType="S")],
            BillingMode="PAY_PER_REQUEST",
        )
        os.environ["ALERT_TOPIC"] = boto3.client("sns").create_topic(Name="Demo")[
            "TopicArn"
        ]
        HTTPServer(("127.0.0.1", 8080), Handler).serve_forever()
