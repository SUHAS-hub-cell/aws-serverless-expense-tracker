# Serverless Expense Tracker on AWS

A full-stack, multi-user expense tracker running entirely on AWS serverless services, defined as
Infrastructure as Code (AWS SAM / CloudFormation) and deployable with a few commands.

```
Browser ──► CloudFront ──► S3 (private bucket, Origin Access Control)      static frontend
   │
   ├──► Cognito Hosted UI (sign-up / sign-in, OAuth2 code flow + PKCE)
   │
   └──► API Gateway (HTTP API, JWT authorizer) ──► Lambda (Python 3.12) ──► DynamoDB
                                                          └──► CloudWatch Logs
```

## AWS services used
| Service | Purpose |
|---|---|
| S3 + CloudFront | Hosts the static site over HTTPS; the bucket is private and reachable only through CloudFront (OAC) |
| Cognito | User registration and login; issues JWTs |
| API Gateway (HTTP API) | REST endpoints, JWT authorizer, CORS locked to the site origin, throttling |
| Lambda | Business logic, input validation, per-user data access |
| DynamoDB | On-demand table, partition key `userId`, sort key `date_uuid` (newest-first queries), point-in-time recovery |
| IAM | Least-privilege role generated for the function (CRUD on one table only) |
| CloudWatch Logs | Function logs with 14-day retention |
| CloudFormation / SAM | Entire stack in `template.yaml` |

## API
All routes require `Authorization: Bearer <id_token>`.

| Method | Path | Description |
|---|---|---|
| GET | `/expenses` | List the caller's transactions, newest first |
| POST | `/expenses` | Create a transaction (validated) |
| DELETE | `/expenses/{id}` | Delete one of the caller's transactions |
| GET | `/summary` | Income, expense, balance and per-category totals |

## Security decisions
- The user id comes from the **verified JWT claim**, never from the request, so users can only touch their own rows.
- Strict server-side validation (length, amount, enum category/type, ISO date).
- S3 bucket blocks all public access; CloudFront signs requests with Origin Access Control.
- CORS allows only the CloudFront origin; API throttling limits abuse and cost.
- Frontend renders user text with `textContent` (no HTML injection); PKCE avoids storing a client secret in the browser.
- Internal errors are logged but never returned to the client.

## Prerequisites
Python 3.12, [AWS CLI](https://aws.amazon.com/cli/) and [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html); run `aws configure` once with an IAM user's credentials.

## Deploy
```bash
sam build
sam deploy --guided            # stack name: expense-tracker, pick your region, accept the defaults
pip install boto3
python scripts/publish_frontend.py expense-tracker
```
The last command prints the live URL. Open it, choose **Sign in / Sign up**, and register with your email.

## Run the tests (no AWS account needed)
```bash
pip install -r requirements-dev.txt
python -m pytest tests          # Lambda logic tested against a mocked DynamoDB (moto)
cfn-lint template.yaml          # validates the CloudFormation template
```

## Cost
Everything is pay-per-use and a personal demo normally stays within the AWS free tier, but check current
pricing and create a **budget alert** (Billing -> Budgets) before deploying.

## Clean up
```bash
aws s3 rm s3://<SiteBucketName> --recursive     # bucket name is printed in the stack outputs
sam delete
```

## Ideas to extend
- Custom domain with Route 53 + ACM certificate
- CI/CD with GitHub Actions (`sam build && sam deploy` on push)
- CloudWatch alarm on Lambda errors with SNS email notification
- Monthly budgets and export-to-CSV via a new Lambda route
