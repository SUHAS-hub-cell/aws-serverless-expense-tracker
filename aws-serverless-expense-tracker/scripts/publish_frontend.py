"""Reads the CloudFormation outputs, writes frontend/config.js, uploads the site to S3
and invalidates CloudFront.   Usage: python scripts/publish_frontend.py [stack-name]"""
import json
import mimetypes
import sys
import time
from pathlib import Path

import boto3

stack_name = sys.argv[1] if len(sys.argv) > 1 else "expense-tracker"
site_dir = Path(__file__).resolve().parent.parent / "frontend"

cfn = boto3.client("cloudformation")
outputs = {o["OutputKey"]: o["OutputValue"]
           for o in cfn.describe_stacks(StackName=stack_name)["Stacks"][0]["Outputs"]}

config = {
    "apiUrl": outputs["ApiUrl"],
    "cognitoDomain": outputs["CognitoDomain"],
    "clientId": outputs["UserPoolClientId"],
    "redirectUri": outputs["SiteUrl"] + "/",     # must match the Cognito callback URL exactly
}
(site_dir / "config.js").write_text(f"window.CONFIG = {json.dumps(config, indent=2)};\n")

s3 = boto3.client("s3")
bucket = outputs["SiteBucketName"]
for path in site_dir.iterdir():
    content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    s3.upload_file(str(path), bucket, path.name, ExtraArgs={"ContentType": content_type})
    print("uploaded", path.name)

boto3.client("cloudfront").create_invalidation(
    DistributionId=outputs["DistributionId"],
    InvalidationBatch={"Paths": {"Quantity": 1, "Items": ["/*"]}, "CallerReference": str(time.time())},
)
print("\nLive at:", outputs["SiteUrl"])
