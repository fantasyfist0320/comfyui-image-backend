import os
import boto3
from typing import Tuple
from urllib.parse import urlparse
import httpx

class S3Uploader:
    def __init__(self) -> None:
        self.bucket = os.environ["S3_BUCKET"]
        self.prefix = os.getenv("S3_PREFIX", "generated/")
        self.s3 = boto3.client("s3", region_name=os.getenv("S3_REGION"))

    async def upload_from_url(self, url: str) -> str:
        parsed = urlparse(url)
        filename = os.path.basename(parsed.path) or "output.png"
        key = f"{self.prefix}{filename}"

        async with httpx.AsyncClient(timeout=120) as client:
            r = await client.get(url)
            r.raise_for_status()
            data = r.content

        self.s3.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType="image/png")
        # return s3 key or sth upto our choice. It will be change after I got the aws access
        return f"s3://{self.bucket}/{key}"
