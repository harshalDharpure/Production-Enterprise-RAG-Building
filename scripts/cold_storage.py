"""Copy immutable archive into/from an S3-compatible cold-storage bucket.

Uses operator AWS credentials and the bucket's configured retention/encryption.
Archive filenames are SHA-256 addressed; downloads are verified before use.
"""
import argparse,hashlib,os,re
from pathlib import Path
from urllib.parse import urlparse

def sha(path):
    with Path(path).open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("command",choices=["upload","download"])
    p.add_argument("--bucket",required=True);p.add_argument("--prefix",default="ragscale/vector-archives")
    p.add_argument("--file",required=True,type=Path);p.add_argument("--sha256")
    p.add_argument("--endpoint",default=os.getenv("S3_ENDPOINT_URL"))
    a=p.parse_args()
    if a.endpoint and urlparse(a.endpoint).scheme!="https":raise ValueError("cold endpoint must use HTTPS")
    import boto3
    s3=boto3.client("s3",endpoint_url=a.endpoint)
    if a.command=="upload":
        digest=sha(a.file)
        if a.sha256 and a.sha256!=digest:raise ValueError("archive checksum mismatch")
        key=a.prefix.strip("/")+"/"+digest+".jsonl.gz"
        # bucket policy should enforce encryption, Object Lock and versioning.
        s3.upload_file(str(a.file),a.bucket,key,ExtraArgs={"ServerSideEncryption":"AES256","Metadata":{"sha256":digest}})
        print(f"s3://{a.bucket}/{key}")
        print("sha256:",digest)
    else:
        if not a.sha256 or not re.fullmatch("[a-f0-9]{64}",a.sha256):raise ValueError("required expected SHA-256")
        if a.file.exists():raise FileExistsError(a.file)
        partial=a.file.with_suffix(a.file.suffix+".part")
        if partial.exists():raise FileExistsError(partial)
        a.file.parent.mkdir(parents=True,exist_ok=True)
        try:
            key=a.prefix.strip("/")+"/"+a.sha256+".jsonl.gz"
            s3.download_file(a.bucket,key,str(partial))
            if sha(partial)!=a.sha256:raise ValueError("download checksum mismatch")
            partial.link(a.file)
        finally:partial.unlink(missing_ok=True)
        print("Verified download:",a.file)
if __name__=="__main__":main()
